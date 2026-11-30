"""HTTP API Mini App."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import db
from app.auth import TgUser, current_user
from app.config import settings
from app.moodle.errors import AuthExpired, MoodleError, UnknownResult
from app.moodle.rest import MoodleRestClient
from app.moodle.urlcheck import check_allowed
from app.service import MOCK_PREFIX, box, client_for, is_mock

log = logging.getLogger("app.api")
router = APIRouter(prefix="/api")

MAX_TEXT = 4000
MAX_PER_USER = 200
CONTENTS_CACHE_TTL_S = 15 * 60
CONTENTS_CACHE_MAX = 500

# Per-user кэш модулей курса: ключ (connection_id, course_id) -> (expires_at, items_dicts).
# Общий между пользователями кэш намеренно не используется, чтобы не смешивать права групп.
_contents_cache: dict[tuple[int, int], tuple[float, list[dict[str, Any]]]] = {}


def _evict_user_cache(connection_id: int) -> None:
    for key in [k for k in _contents_cache if k[0] == connection_id]:
        _contents_cache.pop(key, None)


# --- схемы ------------------------------------------------------------------


class ConnectIn(BaseModel):
    base_url: str = Field(default="", max_length=300)
    username: str = Field(default="", max_length=200)
    password: str = Field(default="", max_length=500)
    timezone: str | None = Field(default=None, max_length=64)
    demo: bool = False


class CheckIn(BaseModel):
    base_url: str = Field(max_length=300)


class SendIn(BaseModel):
    text: str = Field(min_length=1, max_length=MAX_TEXT)


class ScheduleIn(BaseModel):
    conversation_id: int
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    send_at: int  # UTC epoch seconds


class ScheduleEditIn(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=MAX_TEXT)
    send_at: int | None = None


class RetryIn(BaseModel):
    send_at: int | None = None


class SettingsIn(BaseModel):
    notify_new: bool | None = None
    notify_failures: bool | None = None
    notify_moodle: bool | None = None


class TzIn(BaseModel):
    timezone: str = Field(max_length=64)


class EnrolIn(BaseModel):
    password: str = Field(default="", max_length=200)


# --- вспомогательное --------------------------------------------------------


def _fail(exc: MoodleError) -> HTTPException:
    status = {
        "auth_expired": 401,
        "invalid_credentials": 401,
        "not_allowed": 403,
        "permission_denied": 403,
        "enrol_key_required": 400,
        "enrol_failed": 400,
        "unenrol_failed": 400,
        "unenrol_not_supported": 501,
        "mobile_api_disabled": 502,
        "server_unreachable": 502,
        "unknown_result": 504,
    }.get(exc.code, 502)
    return HTTPException(status_code=status, detail=exc.to_dict())


def _valid_tz(name: str | None) -> str | None:
    if not name:
        return None
    try:
        ZoneInfo(name)
        return name
    except (ZoneInfoNotFoundError, ValueError):
        return None


def _public_conn(conn: dict[str, Any]) -> dict[str, Any]:
    return {
        "base_url": "" if is_mock(conn["base_url"]) else conn["base_url"],
        "demo": is_mock(conn["base_url"]),
        "site_name": conn["site_name"],
        "fullname": conn["fullname"],
        "username": conn["username"],
        "status": conn["status"],
        "timezone": conn["timezone"],
        "notify_new": bool(conn.get("notify_new")),
        "notify_failures": bool(conn.get("notify_failures", 1)),
        "notify_moodle": bool(conn.get("notify_moodle")),
    }


def _public_sched(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "conversation_id": row["conversation_id"],
        "text": row["text"],
        "send_at": row["send_at"],
        "status": row["status"],
        "error_code": row["error_code"],
        "error_message": row["error_message"],
    }


async def _need_conn(user: TgUser) -> dict[str, Any]:
    conn = await db.get_connection(user.id)
    if conn is None:
        raise HTTPException(status_code=404, detail={"code": "not_connected", "message": "Аккаунт Moodle не подключён"})
    return conn


async def _with_client(user: TgUser):
    conn = await _need_conn(user)
    if conn["status"] != "active":
        raise HTTPException(status_code=401, detail=AuthExpired().to_dict())
    return conn, client_for(conn)


async def _guard(conn: dict[str, Any], exc: MoodleError) -> HTTPException:
    if isinstance(exc, AuthExpired):
        await db.set_connection_status(conn["id"], "expired")
    return _fail(exc)


def _require_module(name: str) -> None:
    if name in settings.disabled_modules:
        raise HTTPException(
            status_code=403,
            detail={"code": "module_disabled", "message": "Этот раздел отключён в настройках сервера"},
        )


# --- служебное --------------------------------------------------------------


@router.get("/config")
async def config(user: TgUser = Depends(current_user)) -> dict[str, Any]:
    return {
        "dev_mode": settings.dev_mode,
        "demo_available": settings.dev_mode,
        "allowed_hosts": list(settings.allowed_moodle_hosts),
        "disabled_modules": sorted(settings.disabled_modules),
        "user": {"id": user.id, "name": user.first_name, "dev": user.dev},
    }


@router.get("/session")
async def session(user: TgUser = Depends(current_user)) -> dict[str, Any]:
    conn = await db.get_connection(user.id)
    return {"connected": conn is not None, "connection": _public_conn(conn) if conn else None}


# --- подключение ------------------------------------------------------------


@router.post("/moodle/check")
async def moodle_check(body: CheckIn, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    """Проверяет адрес и мобильный сервис без логина."""
    import httpx

    try:
        base = check_allowed(body.base_url)
    except MoodleError as exc:
        raise _fail(exc) from exc

    url = f"{base}/lib/ajax/service-nologin.php?info=tool_mobile_get_public_config"
    payload = [{"index": 0, "methodname": "tool_mobile_get_public_config", "args": {}}]
    try:
        async with httpx.AsyncClient(timeout=settings.moodle_timeout_s, verify=settings.verify_tls or settings.dev_mode) as c:
            resp = await c.post(url, json=payload)
        data = resp.json()[0]
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(
            status_code=502,
            detail={"code": "server_unreachable", "message": "Не удалось связаться с Moodle по этому адресу"},
        ) from exc
    if data.get("error"):
        raise HTTPException(status_code=502, detail={"code": "server_unreachable", "message": "Moodle не отдал публичную конфигурацию"})
    cfg = data.get("data") or {}
    if not cfg.get("enablewebservices") or not cfg.get("enablemobilewebservice"):
        raise _fail_mobile_disabled()
    login_type = int(cfg.get("typeoflogin") or 1)
    return {
        "base_url": base,
        "site_name": cfg.get("sitename") or "",
        "logo_url": cfg.get("logourl") or cfg.get("compactlogourl") or "",
        "login_type": login_type,  # 1 app, 2 browser, 3 embedded
        "password_login_supported": True,
        "maintenance": bool(cfg.get("maintenanceenabled")),
    }


def _fail_mobile_disabled() -> HTTPException:
    from app.moodle.errors import MobileApiDisabled

    return _fail(MobileApiDisabled())


@router.post("/moodle/connect")
async def moodle_connect(body: ConnectIn, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    tz = _valid_tz(body.timezone)

    if body.demo:
        if not settings.dev_mode:
            raise HTTPException(status_code=403, detail={"code": "not_allowed", "message": "Демо доступно только в DEV_MODE"})
        conn = await db.upsert_connection(
            user.id, f"{MOCK_PREFIX}demo", box.encrypt("demo"), 1, "demo", "Демо Студент", "Демо-университет", tz
        )
        return {"connection": _public_conn(conn)}

    if not body.username or not body.password:
        raise HTTPException(status_code=422, detail={"code": "invalid_credentials", "message": "Введите логин и пароль"})
    try:
        base = check_allowed(body.base_url)
        token = await MoodleRestClient.fetch_token(base, body.username.strip(), body.password)
        # пароль после этого вызова нигде не используется и не сохраняется
        client = MoodleRestClient(base, token)
        try:
            info = await client.site_info()
        finally:
            await client.aclose()
    except MoodleError as exc:
        raise _fail(exc) from exc

    required = {
        "core_message_get_conversations",
        "core_message_send_messages_to_conversation",
    }
    missing = sorted(required - set(info.functions))
    conn = await db.upsert_connection(
        user.id, base, box.encrypt(token), info.user_id, info.username, info.fullname, info.site_name, tz
    )
    out: dict[str, Any] = {"connection": _public_conn(conn)}
    if missing:
        out["warning"] = "Для вашей роли в Moodle недоступны вызовы: " + ", ".join(missing)
    return out


@router.post("/moodle/disconnect")
async def moodle_disconnect(user: TgUser = Depends(current_user)) -> dict[str, bool]:
    conn = await db.get_connection(user.id)
    if conn:
        _evict_user_cache(conn["id"])
    await db.delete_connection(user.id)
    return {"ok": True}


@router.post("/profile/settings")
async def set_profile_settings(body: SettingsIn, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    conn = await _need_conn(user)
    await db.set_settings(conn["id"], body.notify_new, body.notify_failures, body.notify_moodle)
    fresh = await db.get_connection_by_id(conn["id"])
    assert fresh is not None
    return {"connection": _public_conn(fresh)}


@router.post("/profile/timezone")
async def set_tz(body: TzIn, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    tz = _valid_tz(body.timezone)
    if not tz:
        raise HTTPException(status_code=422, detail="Неизвестный часовой пояс")
    conn = await _need_conn(user)
    await db.set_timezone(conn["id"], tz)
    return {"timezone": tz}


# --- сообщения --------------------------------------------------------------


@router.get("/conversations")
async def conversations(offset: int = 0, limit: int = 30, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    conn, client = await _with_client(user)
    try:
        items, has_more = await client.list_conversations(offset=max(0, offset), limit=min(max(1, limit), 50))
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    pending = {r["conversation_id"] for r in await db.list_scheduled(conn["id"]) if r["status"] in {"pending", "sending"}}
    out = []
    for c in items:
        d = c.to_dict()
        d["has_scheduled"] = c.id in pending
        out.append(d)
    return {"items": out, "has_more": has_more, "unread_total": sum(c.unread for c in items)}


@router.get("/conversations/{conversation_id}/member")
async def conversation_member(conversation_id: int, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    """Карточка собеседника: онлайн и, если разрешено, последний вход."""
    conn, client = await _with_client(user)
    try:
        member = await client.member_info(conversation_id)
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    return {"member": member.to_dict() if member else None}


@router.get("/contacts/search")
async def contacts_search(q: str = "", limit: int = 20, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    """Поиск новых собеседников по ФИО или логину.

    Меньше двух символов не ищем: Moodle на короткий запрос отдаёт весь сайт.
    """
    query = (q or "").strip()
    if len(query) < 2:
        return {"items": []}
    conn, client = await _with_client(user)
    try:
        items = await client.search_contacts(query, limit=min(max(1, limit), 30))
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    trace = list(getattr(client, "last_search_trace", []) or [])
    return {"items": [m.to_dict() for m in items], "trace": trace}


@router.post("/contacts/{user_id}/send")
async def contact_send(user_id: int, body: SendIn, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    """Первое сообщение новому собеседнику: диалог в Moodle создаётся сам."""
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail={"code": "empty_text", "message": "Введите текст сообщения"})
    conn, client = await _with_client(user)
    try:
        message_id = await client.send_to_user(user_id, text)
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    return {"ok": True, "message_id": message_id}


@router.get("/conversations/{conversation_id}/messages")
async def messages(conversation_id: int, offset: int = 0, limit: int = 30, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    conn, client = await _with_client(user)
    try:
        items, has_more = await client.get_messages(conversation_id, limit=min(max(1, limit), 50), offset=max(0, offset))
        if offset == 0 and any(m.unread for m in []):
            pass
        if offset == 0:
            # открыли диалог — сообщаем Moodle, иначе счётчик и уведомление висят
            try:
                await client.mark_conversation_read(conversation_id)
            except MoodleError as exc:
                log.info("не удалось отметить диалог прочитанным: %s", exc.code)
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    scheduled = [_public_sched(r) for r in await db.list_scheduled(conn["id"], conversation_id)]
    return {"items": [m.to_dict() for m in items], "has_more": has_more, "scheduled": scheduled}


@router.post("/conversations/{conversation_id}/send")
async def send(conversation_id: int, body: SendIn, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    conn, client = await _with_client(user)
    try:
        msg_id = await client.send_message(conversation_id, body.text.strip())
    except UnknownResult as exc:
        raise _fail(exc) from exc
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    return {"ok": True, "message_id": msg_id}


# --- уведомления -------------------------------------------------------------


@router.get("/notifications")
async def notifications(
    limit: int = 30, offset: int = 0, user: TgUser = Depends(current_user)
) -> dict[str, Any]:
    """Уведомления Moodle без скрытых в Mini App."""
    _require_module("notifications")
    conn, client = await _with_client(user)
    try:
        items = await client.list_notifications(
            limit=min(max(1, limit), 50), offset=max(0, offset)
        )
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    hidden = await db.hidden_notification_ids(conn["id"])
    visible = [n for n in items if n.id not in hidden]
    return {
        "items": [n.to_dict() for n in visible],
        "unread": sum(1 for n in visible if not n.read),
    }


@router.post("/notifications/read-all")
async def notifications_read_all(user: TgUser = Depends(current_user)) -> dict[str, bool]:
    """Отметить все уведомления прочитанными — и здесь, и в Moodle."""
    conn, client = await _with_client(user)
    try:
        await client.mark_all_notifications_read()
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    return {"ok": True}


@router.post("/notifications/{notification_id}/read")
async def notification_read(
    notification_id: int, user: TgUser = Depends(current_user)
) -> dict[str, bool]:
    conn, client = await _with_client(user)
    try:
        await client.mark_notification_read(notification_id)
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    return {"ok": True}


@router.delete("/notifications/{notification_id}")
async def notification_hide(
    notification_id: int, user: TgUser = Depends(current_user)
) -> dict[str, bool]:
    """Скрывает уведомление только в Mini App: в Moodle ничего не удаляется."""
    conn = await _need_conn(user)
    await db.hide_notification(conn["id"], notification_id)
    return {"ok": True}


# --- курсы и оценки ---------------------------------------------------------


@router.get("/courses")
async def courses_list(user: TgUser = Depends(current_user)) -> dict[str, Any]:
    """Мои курсы Moodle (закреплённые сверху)."""
    _require_module("courses")
    conn, client = await _with_client(user)
    try:
        items = await client.list_courses()
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    pinned = await db.pinned_course_ids(conn["id"])
    hidden = await db.hidden_course_ids(conn["id"])
    out = []
    for c in items:
        d = c.to_dict()
        d["pinned"] = c.id in pinned
        d["hidden"] = bool(c.hidden or c.id in hidden)
        out.append(d)
    out.sort(key=lambda d: (d["hidden"], not d["pinned"]))
    return {"items": out}


@router.post("/courses/{course_id}/pin")
async def course_pin(course_id: int, user: TgUser = Depends(current_user)) -> dict[str, bool]:
    """Закрепляет курс сверху в списке (только в Mini App)."""
    _require_module("courses")
    conn = await _need_conn(user)
    await db.pin_course(conn["id"], course_id)
    return {"ok": True}


@router.delete("/courses/{course_id}/pin")
async def course_unpin(course_id: int, user: TgUser = Depends(current_user)) -> dict[str, bool]:
    """Открепляет курс."""
    _require_module("courses")
    conn = await _need_conn(user)
    await db.unpin_course(conn["id"], course_id)
    return {"ok": True}


@router.post("/courses/{course_id}/hide")
async def course_hide(course_id: int, user: TgUser = Depends(current_user)) -> dict[str, bool]:
    """Скрывает курс из основного списка (в Mini App и по возможности в Moodle)."""
    _require_module("courses")
    conn, client = await _with_client(user)
    try:
        await client.set_course_hidden(course_id, True)
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    await db.unpin_course(conn["id"], course_id)
    await db.hide_course(conn["id"], course_id)
    return {"ok": True}


@router.delete("/courses/{course_id}/hide")
async def course_unhide(course_id: int, user: TgUser = Depends(current_user)) -> dict[str, bool]:
    """Возвращает скрытый курс в основной список."""
    _require_module("courses")
    conn, client = await _with_client(user)
    try:
        await client.set_course_hidden(course_id, False)
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    await db.unhide_course(conn["id"], course_id)
    return {"ok": True}


@router.get("/courses/search")
async def courses_search(
    q: str = "", limit: int = 20, user: TgUser = Depends(current_user)
) -> dict[str, Any]:
    """Поиск курсов по каталогу Moodle."""
    _require_module("courses")
    query = (q or "").strip()
    if len(query) < 2:
        return {"items": []}
    conn, client = await _with_client(user)
    try:
        items = await client.search_courses(query, limit=min(max(1, limit), 30))
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    return {"items": [c.to_dict() for c in items]}


@router.post("/courses/{course_id}/enrol")
async def course_enrol(
    course_id: int, body: EnrolIn | None = None, user: TgUser = Depends(current_user)
) -> dict[str, bool]:
    """Самозапись на курс (опционально с кодовым словом)."""
    conn, client = await _with_client(user)
    password = (body.password if body else "").strip()
    try:
        await client.enrol_course(course_id, password=password)
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    return {"ok": True}


@router.post("/courses/{course_id}/unenrol")
async def course_unenrol(
    course_id: int, user: TgUser = Depends(current_user)
) -> dict[str, bool]:
    """Отписка от курса, если разрешено сервером Moodle."""
    conn, client = await _with_client(user)
    try:
        await client.unenrol_course(course_id)
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    return {"ok": True}


@router.get("/grades")
async def grades_list(user: TgUser = Depends(current_user)) -> dict[str, Any]:
    """Сводная таблица оценок по курсам."""
    _require_module("grades")
    conn, client = await _with_client(user)
    try:
        items = await client.list_grades()
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    return {"items": [g.to_dict() for g in items]}


@router.get("/courses/{course_id}/grades")
async def course_grades(course_id: int, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    """Детализация оценок по элементам конкретного курса."""
    _require_module("grades")
    conn, client = await _with_client(user)
    try:
        items = await client.course_grade_items(course_id)
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()
    return {"items": [g.to_dict() for g in items]}


@router.get("/courses/{course_id}/contents")
async def course_contents(
    course_id: int, refresh: bool = False, user: TgUser = Depends(current_user)
) -> dict[str, Any]:
    """Задания, тесты и материалы курса (только названия и ссылки, кэш per-user 15 мин)."""
    _require_module("courses")
    conn, client = await _with_client(user)
    key = (conn["id"], course_id)
    now_ts = time.monotonic()
    if not refresh:
        cached = _contents_cache.get(key)
        if cached and cached[0] > now_ts:
            await client.aclose()
            return {"items": cached[1], "cached": True}

    try:
        items = await client.course_contents(course_id)
    except MoodleError as exc:
        raise await _guard(conn, exc) from exc
    finally:
        await client.aclose()

    serialized = [m.to_dict() for m in items]
    if len(_contents_cache) >= CONTENTS_CACHE_MAX:
        for k in [k for k, v in _contents_cache.items() if v[0] <= now_ts]:
            _contents_cache.pop(k, None)
        if len(_contents_cache) >= CONTENTS_CACHE_MAX:
            _contents_cache.pop(next(iter(_contents_cache)))
    _contents_cache[key] = (now_ts + CONTENTS_CACHE_TTL_S, serialized)
    return {"items": serialized, "cached": False}


# --- отложенные -------------------------------------------------------------


def _check_future(send_at: int) -> None:
    if send_at < db.now() + 20:
        raise HTTPException(status_code=422, detail="Время отправки должно быть в будущем")
    if send_at > db.now() + 366 * 86400:
        raise HTTPException(status_code=422, detail="Слишком далёкая дата (максимум год)")


@router.post("/scheduled")
async def schedule(body: ScheduleIn, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    conn = await _need_conn(user)
    _check_future(body.send_at)
    active = [r for r in await db.list_scheduled(conn["id"]) if r["status"] in {"pending", "sending"}]
    if len(active) >= MAX_PER_USER:
        raise HTTPException(status_code=429, detail="Слишком много запланированных сообщений")
    row = await db.add_scheduled(conn["id"], body.conversation_id, body.text.strip(), body.send_at)
    return {"item": _public_sched(row)}


@router.get("/scheduled")
async def scheduled_list(user: TgUser = Depends(current_user)) -> dict[str, Any]:
    conn = await _need_conn(user)
    return {"items": [_public_sched(r) for r in await db.list_scheduled(conn["id"])]}


async def _own_sched(user: TgUser, sched_id: int) -> tuple[dict[str, Any], dict[str, Any]]:
    conn = await _need_conn(user)
    row = await db.get_scheduled(sched_id)
    if row is None or row["connection_id"] != conn["id"]:
        raise HTTPException(status_code=404, detail="Задание не найдено")
    return conn, row


@router.patch("/scheduled/{sched_id}")
async def schedule_edit(sched_id: int, body: ScheduleEditIn, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    await _own_sched(user, sched_id)
    if body.send_at is not None:
        _check_future(body.send_at)
    ok = await db.update_pending(sched_id, body.text.strip() if body.text else None, body.send_at)
    if not ok:
        raise HTTPException(status_code=409, detail="Сообщение уже отправляется или отправлено")
    row = await db.get_scheduled(sched_id)
    assert row is not None
    return {"item": _public_sched(row)}


@router.delete("/scheduled/{sched_id}")
async def schedule_cancel(sched_id: int, user: TgUser = Depends(current_user)) -> dict[str, bool]:
    await _own_sched(user, sched_id)
    if not await db.cancel_pending(sched_id):
        raise HTTPException(status_code=409, detail="Сообщение уже отправляется или отправлено")
    return {"ok": True}


@router.post("/scheduled/{sched_id}/retry")
async def schedule_retry(sched_id: int, body: RetryIn, user: TgUser = Depends(current_user)) -> dict[str, Any]:
    """Повторная отправка — только по явному решению пользователя."""
    conn, row = await _own_sched(user, sched_id)
    if conn["status"] != "active":
        raise HTTPException(status_code=401, detail=AuthExpired().to_dict())
    when = body.send_at or db.now() + 1
    if not await db.retry(sched_id, when):
        raise HTTPException(status_code=409, detail="Для этого сообщения повтор недоступен")
    row = await db.get_scheduled(sched_id)
    assert row is not None
    return {"item": _public_sched(row)}


@router.post("/scheduled/{sched_id}/resolve")
async def schedule_resolve(sched_id: int, user: TgUser = Depends(current_user)) -> dict[str, bool]:
    """«Я проверил диалог, сообщение дошло»."""
    await _own_sched(user, sched_id)
    if not await db.mark_resolved(sched_id):
        raise HTTPException(status_code=409, detail="Действие недоступно")
    return {"ok": True}


@router.get("/health")
async def health() -> dict[str, Any]:
    return {"ok": True, "time": datetime.now(timezone.utc).isoformat()}
