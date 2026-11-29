"""Нейтральные уведомления о новых сообщениях.

Опрос списка диалогов раз в несколько минут. Состояние хранит только числа
(id последнего сообщения по диалогу), ни имён, ни текста в базу не попадает.
В Telegram уходит одна фраза без отправителя и текста.
"""

from __future__ import annotations

import asyncio
import json
import logging

from app import db
from app.config import settings
from app.moodle.errors import AuthExpired, MoodleError
from app.service import client_for

log = logging.getLogger("app.notifier")

_send = None  # async callable(telegram_id: int, text: str) -> None


def set_sender(fn) -> None:
    global _send
    _send = fn


def fresh_ids(prev: dict[str, int] | None, current: dict[str, int], mine_last: set[str]) -> list[str]:
    """Диалоги, где с прошлого опроса появилось новое входящее."""
    if prev is None:
        return []
    return [cid for cid, last_id in current.items() if last_id > prev.get(cid, 0) and cid not in mine_last]


def decide(prev: dict[str, int] | None, current: dict[str, int], mine_last: set[str]) -> tuple[int, dict[str, int]]:
    """Сколько диалогов получили новое входящее сообщение с прошлого опроса.

    prev=None — первый опрос: только запоминаем точку отсчёта, ничего не шлём.
    mine_last — диалоги, где последнее сообщение отправили мы сами.
    """
    return len(fresh_ids(prev, current, mine_last)), current


def _short_subject(subject: str, limit: int = 100) -> str:
    clean = " ".join((subject or "").split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


async def _check(conn: dict) -> None:
    client = None
    try:
        client = client_for(conn)
        if conn.get("notify_new"):
            items, _ = await client.list_conversations(offset=0, limit=50)
            current = {str(c.id): c.last_message_id for c in items if c.last_message_id}
            # без непрочитанных = уже прочитано или последнее написали мы: уведомлять не о чем
            mine_last = {str(c.id) for c in items if c.unread == 0}
            prev = json.loads(conn["notify_state"]) if conn.get("notify_state") else None
            ids = fresh_ids(prev, current, mine_last)
            state = current
            await db.set_notify_state(conn["id"], json.dumps(state))
            if ids and _send is not None:
                # имя берём из свежего списка диалогов и только для текста в Telegram
                names = {str(c.id): c.name for c in items}
                if len(ids) == 1:
                    who = names.get(ids[0]) or "собеседник"
                    text = f"💬 Новое сообщение от {who}."
                else:
                    who = ", ".join(names.get(i, "собеседник") for i in ids[:3])
                    text = f"💬 Новые сообщения: {who}."
                await _send(conn["telegram_id"], text)

        if conn.get("notify_moodle"):
            notifs = await client.list_notifications(limit=30, offset=0)
            hidden = await db.hidden_notification_ids(conn["id"])
            visible = [n for n in notifs if n.id not in hidden]
            max_id = max((n.id for n in visible), default=0)
            prev_id = conn.get("notify_moodle_last_id")
            if prev_id is None:
                # первый опрос: только запоминаем точку отсчёта, старые не шлём
                await db.set_notify_moodle_last_id(conn["id"], max_id)
            else:
                fresh = [n for n in visible if n.id > prev_id and not n.read]
                if max_id > prev_id:
                    await db.set_notify_moodle_last_id(conn["id"], max_id)
                if fresh and _send is not None:
                    if len(fresh) == 1:
                        subj = _short_subject(fresh[0].subject)
                        text = f"🔔 Новое уведомление: {subj}" if subj else "🔔 Новое уведомление в Moodle."
                    else:
                        text = f"🔔 Новых уведомлений в Moodle: {len(fresh)}."
                    await _send(conn["telegram_id"], text)
    except AuthExpired:
        await db.set_connection_status(conn["id"], "expired")
    except MoodleError as exc:
        log.info("опрос уведомлений: %s", exc.code)
    except Exception as exc:  # noqa: BLE001
        log.warning("опрос уведомлений: %s", type(exc).__name__)
    finally:
        if client is not None:
            await client.aclose()


async def run_forever(stop: asyncio.Event) -> None:
    log.info("опрос новых сообщений, интервал %.0fс", settings.notify_poll_interval_s)
    while not stop.is_set():
        try:
            for conn in await db.list_notify_connections():
                await _check(conn)
        except Exception as exc:  # noqa: BLE001
            log.warning("цикл уведомлений: %s", type(exc).__name__)
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.notify_poll_interval_s)
        except asyncio.TimeoutError:
            pass
