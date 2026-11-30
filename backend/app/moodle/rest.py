"""Клиент мобильных веб-сервисов Moodle (REST)."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

import httpx

from app.config import settings
from app.moodle.base import MoodleClient, plain_text
from app.moodle.errors import (
    AuthExpired,
    InvalidCredentials,
    MobileApiDisabled,
    MoodleError,
    PermissionDenied,
    ServerUnreachable,
    UnknownResult,
)
from app.moodle.models import (
    Conversation,
    Course,
    CourseGrade,
    CourseModule,
    GradeItem,
    Member,
    Message,
    Notification,
    SiteInfo,
)

log = logging.getLogger("app.moodle.rest")

_AUTH_CODES = {"invalidtoken", "accessexception", "invalidsession", "sitepolicynotagreed", "servicerequireslogin"}
_DISABLED_CODES = {
    "enablewsdescription",
    "webservicesnotenabled",
    "mobileservicesdisabled",
    "servicenotavailable",
    "invalidparameter_exception?",
    "nofunctionsavailable",
}
_PERMISSION_CODES = {"accessexception_permission", "nopermissions", "requiredcapability"}

_STYLE_SCRIPT_RE = re.compile(r"<\s*(style|script)\b[^>]*>.*?<\s*/\s*\1\s*>", re.IGNORECASE | re.DOTALL)
_NOTIF_FOOTER_RE = re.compile(
    r"(?:\n\s*Links:\s*(?:\n|$)|"
    r"\n\s*-{5,}\s*(?:\n|$)|"
    r"(?:\n|\s*[-–—|·]\s*|\s*)\s*(?:Вы можете изменить настройки дайджеста|Измените настройки дайджеста|"
    r"Изменить настройки дайджеста|Настройки дайджеста|Отписаться от этого форума|"
    r"Отписаться от этой темы|Посмотреть сообщение в контексте|Перейти к сообщению в контексте|"
    r"Это копия сообщения|Change your forum digest|Unsubscribe from this forum|"
    r"Unsubscribe from this discussion|See this post in context|This is a copy of a message)"
    r").*",
    re.IGNORECASE | re.DOTALL,
)
_NOTIF_LINK_LINE_RE = re.compile(
    r"^\s*(?:Перейти к заданию|Перейти к элементу|Перейти к тесту|Перейти к форуму|"
    r"Просмотреть уведомление полностью|Go to activity|View full notification)\s*(?:\[\d+\])?\s*$",
    re.IGNORECASE | re.MULTILINE,
)
_REF_NUM_RE = re.compile(r"\s*\[\d+\]")
_MULTI_NL_RE = re.compile(r"\n{3,}")


def _clean_notif_text(raw: str | None) -> str:
    """Чистит HTML/стили, email-переносы и хвосты Moodle (Links:, дайджест, [1])."""
    if not raw:
        return ""
    stripped = _STYLE_SCRIPT_RE.sub("", str(raw))
    text = plain_text(stripped).replace("\r\n", "\n").replace("\r", "\n")
    text = _NOTIF_FOOTER_RE.sub("", text)
    text = _NOTIF_LINK_LINE_RE.sub("", text)
    text = _REF_NUM_RE.sub("", text)
    # Склеиваем искусственные переносы строк внутри одного абзаца (email hard-wrap в Moodle),
    # сохраняя разделение между абзацами (\n\n).
    paragraphs: list[str] = []
    for block in re.split(r"\n\s*\n", text):
        joined = " ".join(line.strip() for line in block.splitlines() if line.strip())
        if joined:
            paragraphs.append(joined)
    return _MULTI_NL_RE.sub("\n\n", "\n\n".join(paragraphs)).strip()

LOGIN_SERVICE = "moodle_mobile_app"


def _flatten(prefix: str, value: Any, out: list[tuple[str, str]]) -> None:
    """Moodle ждёт form-encoded вложенность вида messages[0][text]."""
    if isinstance(value, dict):
        for k, v in value.items():
            _flatten(f"{prefix}[{k}]", v, out)
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            _flatten(f"{prefix}[{i}]", v, out)
    elif isinstance(value, bool):
        out.append((prefix, "1" if value else "0"))
    elif value is None:
        out.append((prefix, ""))
    else:
        out.append((prefix, str(value)))


def _as_bool(value: Any) -> bool:
    """Moodle отдаёт булевы поля по-разному: bool, 0/1, "1"/"true"."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return False


def _map_error(code: str, message: str) -> MoodleError:
    code_l = (code or "").lower()
    if code_l in _AUTH_CODES or "invalidtoken" in code_l or "accessexception" in code_l:
        return AuthExpired(message or None)
    if code_l in _DISABLED_CODES or "webservice" in code_l or "mobileservice" in code_l:
        return MobileApiDisabled(message or None)
    if code_l in _PERMISSION_CODES or "nopermission" in code_l or "capability" in code_l:
        return PermissionDenied(message or None)
    return MoodleError(message or None, code=code or "moodle_error")


class MoodleRestClient(MoodleClient):
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float | None = None,
        user_id: int = 0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.user_id = user_id
        self.last_search_trace: list[str] = []
        self._timeout = timeout or settings.moodle_timeout_s
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout),
            verify=settings.verify_tls or settings.dev_mode,
            headers={"User-Agent": "CoursePanel/0.1 (self-hosted client)"},
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    # --- транспорт -------------------------------------------------------

    async def _call(self, function: str, *, ambiguous: bool = False, **args: Any) -> Any:
        payload: list[tuple[str, str]] = [
            ("wstoken", self.token),
            ("moodlewsrestformat", "json"),
            ("wsfunction", function),
        ]
        for key, value in args.items():
            _flatten(key, value, payload)

        url = f"{self.base_url}/webservice/rest/server.php"
        try:
            resp = await self._client.post(url, data=dict(payload))
        except httpx.TimeoutException as exc:
            if ambiguous:
                raise UnknownResult() from exc
            raise ServerUnreachable("Moodle не ответил вовремя") from exc
        except httpx.HTTPError as exc:
            if ambiguous:
                raise UnknownResult() from exc
            raise ServerUnreachable(str(exc)[:200]) from exc

        if resp.status_code >= 500:
            if ambiguous:
                raise UnknownResult(f"Moodle ответил HTTP {resp.status_code}")
            raise ServerUnreachable(f"Moodle ответил HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise ServerUnreachable(f"Moodle ответил HTTP {resp.status_code}")

        try:
            data = resp.json()
        except ValueError as exc:
            # HTML вместо JSON обычно означает страницу входа или WAF.
            raise MobileApiDisabled("Ответ Moodle не является JSON — вероятно, отключён мобильный сервис") from exc

        if isinstance(data, dict) and data.get("exception"):
            raise _map_error(str(data.get("errorcode") or ""), str(data.get("message") or ""))
        if isinstance(data, dict) and data.get("error"):
            raise _map_error(str(data.get("errorcode") or ""), str(data.get("error") or ""))
        return data

    # --- авторизация -----------------------------------------------------

    @staticmethod
    async def fetch_token(base_url: str, username: str, password: str) -> str:
        base = base_url.rstrip("/")
        url = f"{base}/login/token.php"
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(settings.moodle_timeout_s),
                verify=settings.verify_tls or settings.dev_mode,
            ) as client:
                resp = await client.post(
                    url,
                    data={
                        "username": username,
                        "password": password,
                        "service": LOGIN_SERVICE,
                    },
                )
        except httpx.HTTPError as exc:
            raise ServerUnreachable(str(exc)[:200]) from exc

        if resp.status_code >= 500:
            raise ServerUnreachable(f"Moodle ответил HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise MobileApiDisabled(
                "Moodle вернул не JSON на /login/token.php — мобильный сервис отключён"
            ) from exc

        token = data.get("token")
        if token:
            return str(token)

        code = str(data.get("errorcode") or "")
        message = str(data.get("error") or "")
        if code == "invalidlogin":
            raise InvalidCredentials()
        if "disable" in code.lower() or "wsdescription" in code.lower():
            raise MobileApiDisabled(message or None)
        raise _map_error(code, message)

    # --- данные ----------------------------------------------------------

    async def site_info(self) -> SiteInfo:
        data = await self._call("core_webservice_get_site_info")
        functions = [str(f.get("name")) for f in (data.get("functions") or []) if f.get("name")]
        self.user_id = int(data.get("userid") or 0)
        return SiteInfo(
            site_name=str(data.get("sitename") or ""),
            user_id=self.user_id,
            username=str(data.get("username") or ""),
            fullname=str(data.get("fullname") or ""),
            functions=functions,
        )

    async def list_conversations(
        self, offset: int = 0, limit: int = 30
    ) -> tuple[list[Conversation], bool]:
        if not self.user_id:
            await self.site_info()
        data = await self._call(
            "core_message_get_conversations",
            userid=self.user_id,
            limitfrom=offset,
            limitnum=limit + 1,
            type=1,  # MESSAGE_CONVERSATION_TYPE_INDIVIDUAL
        )
        raw = data.get("conversations") or []
        has_more = len(raw) > limit
        raw = raw[:limit]

        out: list[Conversation] = []
        for item in raw:
            messages = item.get("messages") or []
            # порядок messages не гарантируем: берём самое свежее сами
            last = max(messages, key=lambda m: (int(m.get("timecreated") or 0), int(m.get("id") or 0))) if messages else {}
            members = item.get("members") or []
            others = [
                str(m.get("fullname") or "").strip()
                for m in members
                if int(m.get("id") or 0) != self.user_id and (m.get("fullname") or "").strip()
            ]
            is_group = int(item.get("type") or 1) == 2 or int(item.get("membercount") or 0) > 2
            # у личных диалогов name пустой: берём ФИО собеседника
            name = str(item.get("name") or "").strip() or ", ".join(others[:3]) or "Диалог"
            out.append(
                Conversation(
                    id=int(item.get("id") or 0),
                    name=name,
                    last_message=plain_text(last.get("text")) or "",
                    last_time=int(last.get("timecreated") or 0),
                    last_message_id=int(last.get("id") or 0),
                    unread=int(item.get("unreadcount") or 0),
                    member_ids=[int(m.get("id") or 0) for m in members if m.get("id")],
                    is_group=is_group,
                )
            )
        return out, has_more

    async def get_messages(
        self, conversation_id: int, limit: int = 30, offset: int = 0
    ) -> tuple[list[Message], bool]:
        if not self.user_id:
            await self.site_info()
        data = await self._call(
            "core_message_get_conversation_messages",
            currentuserid=self.user_id,
            convid=conversation_id,
            limitfrom=offset,
            limitnum=limit + 1,
            newest=True,
        )
        names = {
            int(m.get("id") or 0): str(m.get("fullname") or "")
            for m in (data.get("members") or [])
        }
        raw = data.get("messages") or []
        has_more = len(raw) > limit
        # сортируем по времени сами: порядок ответа не считаем гарантированным
        raw = sorted(raw, key=lambda m: (int(m.get("timecreated") or 0), int(m.get("id") or 0)), reverse=True)[:limit]
        out: list[Message] = []
        for item in raw:
            sender = int(item.get("useridfrom") or 0)
            out.append(
                Message(
                    id=int(item.get("id") or 0),
                    conversation_id=conversation_id,
                    sender_id=sender,
                    sender_name="Вы" if sender == self.user_id else (names.get(sender) or "Собеседник"),
                    text=plain_text(item.get("text")),
                    time=int(item.get("timecreated") or 0),
                    mine=sender == self.user_id,
                )
            )
        out.reverse()  # от старых к новым
        return out, has_more

    async def send_message(self, conversation_id: int, text: str) -> int:
        try:
            data = await self._call(
                "core_message_send_messages_to_conversation",
                ambiguous=True,
                conversationid=conversation_id,
                messages=[{"text": text, "textformat": 1}],
            )
            ids = data.get("messages") if isinstance(data, dict) else data
            if isinstance(ids, list) and ids:
                first = ids[0]
                return int(first.get("id") if isinstance(first, dict) else first) or 0
            return 0
        except (PermissionDenied, MoodleError) as exc:
            if isinstance(exc, AuthExpired | MobileApiDisabled | UnknownResult):
                raise
            if not isinstance(exc, PermissionDenied):
                raise
            # Старые сборки: отправка через core_message_send_instant_messages
            other = await self._other_member(conversation_id)
            data = await self._call(
                "core_message_send_instant_messages",
                ambiguous=True,
                messages=[{"touserid": other, "text": text, "textformat": 1}],
            )
            if isinstance(data, list) and data:
                return int(data[0].get("msgid") or 0)
            return 0

    async def mark_conversation_read(self, conversation_id: int) -> None:
        """Отмечает весь диалог прочитанным, чтобы счётчик и уведомления не висели."""
        if not self.user_id:
            await self.site_info()
        try:
            await self._call(
                "core_message_mark_all_conversation_messages_as_read",
                userid=self.user_id,
                conversationid=conversation_id,
            )
        except PermissionDenied as exc:
            # старые сборки Moodle: функции нет или роль не позволяет — не ломаем диалог
            log.info("отметка о прочтении недоступна: %s", exc.code)

    async def member_info(self, conversation_id: int) -> Member | None:
        """Данные второго участника личного диалога.

        Онлайн и настройку «показывать статус» Moodle отдаёт в списке участников.
        Время последнего входа — отдельный вызов; у студенческой роли он может
        быть запрещён, тогда поле остаётся нулём, а карточка показывает статус.
        """
        if not self.user_id:
            await self.site_info()
        data = await self._call(
            "core_message_get_conversation_members", userid=self.user_id, conversationid=conversation_id
        )
        members = data.get("members") if isinstance(data, dict) else data
        for item in members or []:
            if not isinstance(item, dict):
                continue
            mid = int(item.get("id") or 0)
            if not mid or mid == self.user_id:
                continue
            member = Member(
                id=mid,
                fullname=str(item.get("fullname") or "").strip(),
                is_online=_as_bool(item.get("isonline")),
                show_online_status=_as_bool(item.get("showonlinestatus")),
            )
            member.last_access = await self._last_access(mid, item)
            return member
        return None

    async def _last_access(self, user_id: int, member_raw: dict[str, Any] | None = None) -> int:
        """Время последнего входа. Перебираем источники, пока какой-нибудь не ответит.

        Порядок: поле из списка участников диалога, `core_user_get_users_by_field`
        (нужен capability `moodle/user:viewalldetails`, у студенческой роли обычно
        закрыт), затем `core_message_get_member_info`, который в части сборок
        отдаёт `lastonline`. Если все источники закрыты — возвращаем 0, и карточка
        честно пишет, что время входа скрыто настройками Moodle.
        """
        if member_raw:
            direct = int(member_raw.get("lastaccess") or 0)
            if direct:
                return direct

        try:
            data = await self._call("core_user_get_users_by_field", field="id", values=[user_id])
        except MoodleError as exc:
            log.info("последний вход через users_by_field недоступен: %s", exc.code)
        else:
            users = data.get("users") if isinstance(data, dict) else data
            if isinstance(users, list) and users and isinstance(users[0], dict):
                found = int(users[0].get("lastaccess") or 0)
                if found:
                    return found

        try:
            data = await self._call(
                "core_message_get_member_info", userid=user_id, useridto=self.user_id
            )
        except MoodleError as exc:
            log.info("последний вход через member_info недоступен: %s", exc.code)
        else:
            items = data if isinstance(data, list) else [data]
            for item in items:
                if not isinstance(item, dict):
                    continue
                for key in ("lastaccess", "lastonline"):
                    raw = item.get(key)
                    if isinstance(raw, bool):
                        continue
                    if isinstance(raw, int) and raw > 0:
                        return raw
                    if isinstance(raw, str) and raw.strip().isdigit() and int(raw) > 0:
                        return int(raw)
        return 0

    async def search_contacts(self, query: str, limit: int = 20) -> list[Member]:
        """Поиск новых собеседников по ФИО или логину.

        Порядок: три поисковых веб-сервиса сообщений, затем core_user_get_users
        (фамилия, имя, логин, почта), затем обход участников своих курсов.
        Первый непустой ответ выигрывает. Ход попыток складываем в
        `last_search_trace`: интерфейс показывает его, когда ответ пустой,
        чтобы причина была видна без чтения логов.
        """
        q = (query or "").strip()
        trace: list[str] = []
        self.last_search_trace = trace
        if len(q) < 2:
            return []
        if not self.user_id:
            await self.site_info()

        attempts: tuple[tuple[str, dict[str, Any]], ...] = (
            (
                "core_message_message_search_users",
                {"userid": self.user_id, "search": q, "limitnum": limit},
            ),
            ("core_message_search_contacts", {"search": q, "limitnum": limit}),
            ("core_user_search_identity", {"query": q}),
        )
        for function, params in attempts:
            try:
                data = await self._call(function, **params)
            except MoodleError as exc:
                trace.append(f"{function}: {exc.code}")
                log.warning("contact search: %s -> %s", function, exc.code)
                continue
            found = self._parse_contacts(data)
            trace.append(f"{function}: {len(found)}")
            log.info("contact search: %s -> %d", function, len(found))
            if found:
                return await self._enrich_members(found[:limit])

        found = await self._search_users_by_field(q, limit, trace)
        if found:
            return await self._enrich_members(found[:limit])

        return await self._enrich_members(await self._search_enrolled(q, limit, trace))

    async def _search_users_by_field(self, needle: str, limit: int, trace: list[str]) -> list[Member]:
        """core_user_get_users: частичное совпадение по фамилии, имени, логину.

        Критерии пробуем по одному: одна запрещённая роль не должна обнулять
        весь поиск.
        """
        found: list[Member] = []
        seen: set[int] = set()
        for key in ("lastname", "firstname", "username", "email"):
            try:
                data = await self._call(
                    "core_user_get_users",
                    criteria=[{"key": key, "value": needle}],
                )
            except MoodleError as exc:
                trace.append(f"core_user_get_users({key}): {exc.code}")
                log.warning("contact search: core_user_get_users(%s) -> %s", key, exc.code)
                continue
            parsed = self._parse_contacts(data)
            trace.append(f"core_user_get_users({key}): {len(parsed)}")
            for member in parsed:
                if member.id in seen:
                    continue
                seen.add(member.id)
                found.append(member)
                if len(found) >= limit:
                    return found
        return found

    async def _search_enrolled(self, needle: str, limit: int, trace: list[str]) -> list[Member]:
        """Резервный поиск: участники курсов текущего пользователя.

        `core_enrol_get_users_courses` и `core_enrol_get_enrolled_users` входят
        в мобильный сервис и не требуют права смотреть всех пользователей сайта.
        """
        try:
            courses = await self._call("core_enrol_get_users_courses", userid=self.user_id)
        except MoodleError as exc:
            trace.append(f"core_enrol_get_users_courses: {exc.code}")
            log.warning("contact search: core_enrol_get_users_courses -> %s", exc.code)
            return []

        course_ids = [
            int(c.get("id") or 0)
            for c in (courses if isinstance(courses, list) else [])
            if isinstance(c, dict) and int(c.get("id") or 0)
        ]
        trace.append(f"courses: {len(course_ids)}")

        low = needle.lower()
        found: list[Member] = []
        seen: set[int] = set()
        denied = 0
        for cid in course_ids:
            try:
                users = await self._call("core_enrol_get_enrolled_users", courseid=cid)
            except MoodleError as exc:
                denied += 1
                log.warning("contact search: enrolled %s -> %s", cid, exc.code)
                continue
            for item in users if isinstance(users, list) else []:
                if not isinstance(item, dict):
                    continue
                mid = int(item.get("id") or 0)
                if not mid or mid == self.user_id or mid in seen:
                    continue
                fullname = plain_text(
                    str(
                        item.get("fullname")
                        or " ".join(
                            part for part in (item.get("firstname"), item.get("lastname")) if part
                        )
                    )
                )
                if not fullname or low not in fullname.lower():
                    continue
                seen.add(mid)
                found.append(Member(id=mid, fullname=fullname))
                if len(found) >= limit:
                    return found
        trace.append(f"enrolled: {len(found)} (denied {denied})")
        log.info("contact search: enrolled fallback -> %d", len(found))
        return found

    async def _enrich_members(self, members: list[Member]) -> list[Member]:
        """Дозаполняет карточки поиска: онлайн и время последнего входа.

        `core_user_get_users_by_field` отдаёт `lastaccess` одним пакетным
        запросом. Поля `isonline` у него нет, поэтому онлайн считаем по
        свежести входа и только если человек не скрыл статус.
        """
        if not members:
            return members
        rows: dict[int, dict[str, Any]] = {}
        try:
            data = await self._call(
                "core_user_get_users_by_field", field="id", values=[m.id for m in members]
            )
        except MoodleError as exc:
            log.info("contact search: статус недоступен: %s", exc.code)
        else:
            users = data.get("users") if isinstance(data, dict) else data
            for item in users if isinstance(users, list) else []:
                if isinstance(item, dict) and int(item.get("id") or 0):
                    rows[int(item["id"])] = item
        now = int(time.time())
        for member in members:
            row = rows.get(member.id) or {}
            last = int(row.get("lastaccess") or 0)
            member.last_access = last
            hidden = row.get("showonlinestatus")
            member.show_online_status = True if hidden is None else _as_bool(hidden)
            member.is_online = bool(member.show_online_status and last and now - last < 300)
        return members

    def _parse_contacts(self, data: Any) -> list[Member]:
        """Ответы веб-сервисов разной формы приводим к одному списку.

        `core_message_message_search_users` отдаёт два списка: `contacts` и
        `noncontacts`. Второй обязателен: человек, которого ещё нет в контактах,
        попадает именно туда, и без него поиск по людям вне своих контактов
        возвращал пусто на живом Moodle.
        """
        rows: list[dict[str, Any]] = []
        if isinstance(data, dict):
            for key in ("users", "contacts", "noncontacts", "list", "identity"):
                value = data.get(key)
                if isinstance(value, list):
                    rows.extend(item for item in value if isinstance(item, dict))
            if not rows and data.get("id"):
                rows.append(data)
        elif isinstance(data, list):
            rows.extend(item for item in data if isinstance(item, dict))

        members: list[Member] = []
        seen: set[int] = set()
        for row in rows:
            mid = int(row.get("id") or 0)
            if not mid or mid == self.user_id or mid in seen:
                continue
            seen.add(mid)
            raw_name = row.get("fullname") or " ".join(
                part for part in (row.get("firstname"), row.get("lastname")) if part
            )
            fullname = plain_text(str(raw_name)) or str(row.get("email") or "") or f"Пользователь {mid}"
            members.append(Member(id=mid, fullname=fullname))
        return members

    async def list_notifications(self, limit: int = 30, offset: int = 0) -> list[Notification]:
        """Всплывающие уведомления пользователя, свежие сверху.

        `message_popup_get_popup_notifications` входит в мобильный сервис и
        отдаёт оценки, сообщения курсов и системные события. Если роль или
        сборка Moodle метод не разрешает — возвращаем пустой список, экран
        показывает «Уведомлений нет» вместо ошибки.
        """
        if not self.user_id:
            await self.site_info()
        try:
            data = await self._call(
                "message_popup_get_popup_notifications",
                useridto=self.user_id,
                limit=min(max(1, limit), 50),
                offset=max(0, offset),
            )
        except MoodleError as exc:
            log.info("уведомления недоступны: %s", exc.code)
            return []
        rows = data.get("notifications") if isinstance(data, dict) else data
        out: list[Notification] = []
        for item in rows if isinstance(rows, list) else []:
            if not isinstance(item, dict):
                continue
            nid = int(item.get("id") or 0)
            if not nid:
                continue
            cleaned_msg = (
                _clean_notif_text(item.get("fullmessage"))
                or _clean_notif_text(item.get("fullmessagehtml"))
                or _clean_notif_text(item.get("smallmessage"))
            )
            out.append(
                Notification(
                    id=nid,
                    subject=_clean_notif_text(item.get("subject")),
                    message=cleaned_msg,
                    time_created=int(item.get("timecreated") or 0),
                    read=bool(int(item.get("timeread") or 0)),
                    context_url=str(item.get("contexturl") or ""),
                    context_name=plain_text(str(item.get("contexturlname") or "")),
                    component=str(item.get("component") or ""),
                )
            )
        return out

    async def mark_notification_read(self, notification_id: int) -> None:
        """Отметить одно уведомление прочитанным. Права роли могут запрещать."""
        try:
            await self._call(
                "core_message_mark_notification_read", notificationid=notification_id
            )
        except MoodleError as exc:
            log.info("отметка уведомления недоступна: %s", exc.code)

    async def mark_all_notifications_read(self) -> None:
        """Отметить все уведомления прочитанными в Moodle."""
        if not self.user_id:
            await self.site_info()
        try:
            await self._call(
                "core_message_mark_all_notifications_as_read", useridto=self.user_id
            )
        except MoodleError as exc:
            log.info("отметка всех уведомлений недоступна: %s", exc.code)

    async def list_courses(self) -> list[Course]:
        """Курсы, на которые записан текущий пользователь."""
        if not self.user_id:
            await self.site_info()
        data = await self._call("core_enrol_get_users_courses", userid=self.user_id)
        rows = data if isinstance(data, list) else (data.get("courses") if isinstance(data, dict) else [])

        moodle_hidden: set[int] = set()
        try:
            hdata = await self._call(
                "core_course_get_enrolled_courses_by_timeline_classification",
                classification="hidden",
                limit=0,
                offset=0,
            )
            hrows = hdata.get("courses") if isinstance(hdata, dict) else hdata
            for h in hrows if isinstance(hrows, list) else []:
                if isinstance(h, dict) and h.get("id"):
                    moodle_hidden.add(int(h["id"]))
        except AuthExpired:
            raise
        except MoodleError as exc:
            log.info("скрытые курсы Moodle недоступны: %s", exc.code)

        out: list[Course] = []
        for item in rows if isinstance(rows, list) else []:
            if not isinstance(item, dict):
                continue
            cid = int(item.get("id") or 0)
            if not cid:
                continue
            raw_prog = item.get("progress")
            progress = float(raw_prog) if isinstance(raw_prog, (int, float)) else None
            out.append(
                Course(
                    id=cid,
                    fullname=plain_text(str(item.get("fullname") or item.get("displayname") or f"Курс #{cid}")),
                    shortname=plain_text(str(item.get("shortname") or "")),
                    category=plain_text(str(item.get("categoryname") or "")),
                    summary=plain_text(str(item.get("summary") or "")),
                    progress=progress,
                    enrolled=True,
                    url=f"{self.base_url}/course/view.php?id={cid}",
                    hidden=cid in moodle_hidden,
                )
            )
        return out

    async def set_course_hidden(self, course_id: int, hidden: bool) -> None:
        """Пытается сохранить скрытие курса в настройках Moodle (тихий фолбэк при запрете)."""
        if not self.user_id:
            await self.site_info()
        try:
            await self._call(
                "core_user_update_user_preferences",
                userid=self.user_id,
                preferences=[
                    {
                        "type": f"block_myoverview_hidden_course_{course_id}",
                        "value": "1" if hidden else "",
                    }
                ],
            )
        except AuthExpired:
            raise
        except MoodleError as exc:
            log.info("запись скрытия курса в Moodle недоступна: %s", exc.code)

    async def search_courses(self, query: str, limit: int = 20) -> list[Course]:
        """Поиск курсов по каталогу Moodle."""
        q = (query or "").strip()
        if len(q) < 2:
            return []
        if not self.user_id:
            await self.site_info()
        try:
            enrolled_ids = {c.id for c in await self.list_courses()}
        except MoodleError:
            enrolled_ids = set()
        data = await self._call(
            "core_course_search_courses",
            criterianame="search",
            criteriavalue=q,
            page=0,
            perpage=min(max(1, limit), 30),
        )
        rows = data.get("courses") if isinstance(data, dict) else data
        out: list[Course] = []
        for item in rows if isinstance(rows, list) else []:
            if not isinstance(item, dict):
                continue
            cid = int(item.get("id") or 0)
            if not cid:
                continue
            out.append(
                Course(
                    id=cid,
                    fullname=plain_text(str(item.get("fullname") or item.get("displayname") or f"Курс #{cid}")),
                    shortname=plain_text(str(item.get("shortname") or "")),
                    category=plain_text(str(item.get("categoryname") or "")),
                    summary=plain_text(str(item.get("summary") or "")),
                    progress=None,
                    enrolled=cid in enrolled_ids,
                    url=f"{self.base_url}/course/view.php?id={cid}",
                )
            )
        return out

    async def enrol_course(self, course_id: int, password: str = "") -> None:
        """Самозапись на курс через enrol_self_enrol_user."""
        args: dict[str, Any] = {"courseid": course_id}
        if password:
            args["password"] = password
        data = await self._call("enrol_self_enrol_user", **args)
        if isinstance(data, dict) and data.get("status"):
            return
        warnings = data.get("warnings") if isinstance(data, dict) else []
        msg = ""
        needs_key = False
        for w in warnings if isinstance(warnings, list) else []:
            if not isinstance(w, dict):
                continue
            wcode = str(w.get("warningcode") or "").lower()
            wmsg = plain_text(str(w.get("message") or ""))
            if wmsg and not msg:
                msg = wmsg
            if wcode in {"2", "3", "4"} or "password" in wcode or "key" in wcode or "кодов" in wmsg.lower() or "password" in wmsg.lower():
                needs_key = True
        if needs_key:
            raise MoodleError(msg or "Для записи на курс требуется кодовое слово", code="enrol_key_required")
        raise MoodleError(msg or "Самостоятельная запись на этот курс недоступна", code="enrol_failed")

    async def unenrol_course(self, course_id: int) -> None:
        """Отписка от курса, если сервер Moodle разрешает это через веб-сервис."""
        if not self.user_id:
            await self.site_info()
        try:
            data = await self._call("enrol_self_unenrol_user", courseid=course_id)
            if isinstance(data, dict) and data.get("status", True):
                return
        except AuthExpired:
            raise
        except MoodleError as exc:
            log.info("enrol_self_unenrol_user недоступен: %s", exc.code)

        try:
            await self._call(
                "enrol_manual_unenrol_users",
                enrolments=[{"userid": self.user_id, "courseid": course_id}],
            )
            return
        except AuthExpired:
            raise
        except MoodleError as exc:
            log.info("enrol_manual_unenrol_users недоступен: %s", exc.code)
            raise MoodleError(
                "Самоотписка через API недоступна на этом сервере Moodle — отпишитесь на странице курса в браузере",
                code="unenrol_not_supported",
            ) from exc

    async def list_grades(self) -> list[CourseGrade]:
        """Итоговые оценки по курсам (gradereport_overview_get_course_grades)."""
        if not self.user_id:
            await self.site_info()
        try:
            courses = await self.list_courses()
        except AuthExpired:
            raise
        except MoodleError:
            courses = []
        course_map = {c.id: c for c in courses}

        data = await self._call("gradereport_overview_get_course_grades", userid=self.user_id)
        rows = data.get("grades") if isinstance(data, dict) else data
        out: list[CourseGrade] = []
        for item in rows if isinstance(rows, list) else []:
            if not isinstance(item, dict):
                continue
            cid = int(item.get("courseid") or 0)
            if not cid:
                continue
            course = course_map.get(cid)
            raw_grade = "" if item.get("rawgrade") is None else str(item.get("rawgrade"))
            grade_str = plain_text(str(item.get("grade") or "")) or "-"
            rank_val = item.get("rank")
            rank = int(rank_val) if isinstance(rank_val, int) else None
            out.append(
                CourseGrade(
                    course_id=cid,
                    course_name=course.fullname if course else f"Курс #{cid}",
                    grade=grade_str,
                    raw_grade=raw_grade,
                    rank=rank,
                    course_url=f"{self.base_url}/course/view.php?id={cid}",
                    grade_url=f"{self.base_url}/grade/report/user/index.php?id={cid}",
                )
            )
        return out

    async def course_grade_items(self, course_id: int) -> list[GradeItem]:
        """Оцениваемые элементы внутри курса (gradereport_user_get_grade_items)."""
        if not self.user_id:
            await self.site_info()
        data = await self._call(
            "gradereport_user_get_grade_items",
            courseid=course_id,
            userid=self.user_id,
        )
        usergrades = data.get("usergrades") if isinstance(data, dict) else []
        raw_items: list[dict[str, Any]] = []
        if isinstance(usergrades, list):
            for entry in usergrades:
                if isinstance(entry, dict) and isinstance(entry.get("gradeitems"), list):
                    raw_items.extend(i for i in entry["gradeitems"] if isinstance(i, dict))

        out: list[GradeItem] = []
        for idx, item in enumerate(raw_items, start=1):
            item_type = str(item.get("itemtype") or "")
            name = plain_text(str(item.get("itemname") or ""))
            if not name:
                if item_type == "course":
                    name = "Итого по курсу"
                else:
                    continue
            module = str(item.get("itemmodule") or "").strip()
            cmid = int(item.get("cmid") or 0)
            url = f"{self.base_url}/mod/{module}/view.php?id={cmid}" if module and cmid > 0 else ""

            grade_str = plain_text(str(item.get("gradeformatted") or "")) or "-"
            raw_max = item.get("grademax")
            if isinstance(raw_max, (int, float)):
                grade_max = str(int(raw_max)) if float(raw_max).is_integer() else f"{raw_max:.2f}".rstrip("0").rstrip(".")
            else:
                grade_max = ""
            pct = plain_text(str(item.get("percentageformatted") or ""))
            if pct == "-":
                pct = ""
            feedback = plain_text(str(item.get("feedback") or ""))
            out.append(
                GradeItem(
                    id=int(item.get("id") or idx),
                    name=name,
                    item_type=item_type,
                    module=module,
                    grade=grade_str,
                    grade_max=grade_max,
                    percentage=pct,
                    feedback=feedback,
                    url=url,
                )
            )
        return out

    async def course_contents(self, course_id: int) -> list[CourseModule]:
        """Разделы и модули курса (core_course_get_contents), только названия и ссылки."""
        data = await self._call("core_course_get_contents", courseid=course_id)
        sections = data if isinstance(data, list) else []
        out: list[CourseModule] = []
        for sec in sections:
            if not isinstance(sec, dict):
                continue
            sec_name = plain_text(str(sec.get("name") or ""))
            modules = sec.get("modules")
            if not isinstance(modules, list):
                continue
            for mod in modules:
                if not isinstance(mod, dict):
                    continue
                modname = str(mod.get("modname") or "").strip().lower()
                if not modname or modname == "label":
                    continue
                if mod.get("uservisible") is False:
                    continue
                mid = int(mod.get("id") or 0)
                name = plain_text(str(mod.get("name") or ""))
                if not mid or not name:
                    continue
                url = str(mod.get("url") or "").strip()
                if not url:
                    url = f"{self.base_url}/mod/{modname}/view.php?id={mid}"
                out.append(
                    CourseModule(
                        id=mid,
                        name=name,
                        modname=modname,
                        section=sec_name,
                        url=url,
                    )
                )
        return out

    async def send_to_user(self, user_id: int, text: str) -> int:
        """Первое сообщение новому собеседнику: диалог создаёт сам Moodle.

        `core_message_send_instant_messages` работает и когда личного диалога
        ещё нет — Moodle заводит его на лету. Возвращаем id сообщения или 0.
        """
        if not self.user_id:
            await self.site_info()
        data = await self._call(
            "core_message_send_instant_messages",
            ambiguous=True,
            messages=[{"touserid": user_id, "text": text, "textformat": 1}],
        )
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and item.get("msgid"):
                return int(item.get("msgid") or 0)
        return 0

    async def _other_member(self, conversation_id: int) -> int:
        if not self.user_id:
            await self.site_info()
        data = await self._call(
            "core_message_get_conversation_members", userid=self.user_id, conversationid=conversation_id
        )
        for member in data.get("members") or []:
            mid = int(member.get("id") or 0)
            if mid and mid != self.user_id:
                return mid
        raise MoodleError("Не удалось определить получателя")
