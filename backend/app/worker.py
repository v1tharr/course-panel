"""Воркер отложенной отправки. Работает независимо от открытого Telegram."""

from __future__ import annotations

import asyncio
import logging

from app import db
from app.config import settings
from app.moodle.errors import AuthExpired, MoodleError, UnknownResult
from app.service import client_for

log = logging.getLogger("app.worker")

_notifier = None  # async callable(telegram_id: int, sched: dict) -> None


def set_notifier(fn) -> None:
    global _notifier
    _notifier = fn


async def _process(job: dict) -> None:
    conn = await db.get_connection_by_id(job["connection_id"])
    if conn is None:
        await db.mark_failed(job["id"], "failed", "no_connection", "Подключение удалено")
        return
    if conn["status"] != "active":
        await db.mark_failed(
            job["id"], "failed_auth", AuthExpired.code, "Доступ к Moodle истёк — войдите заново"
        )
        return

    client = None
    try:
        client = client_for(conn)
        message_id = await client.send_message(job["conversation_id"], job["text"])
        await db.mark_sent(job["id"], message_id)
        log.info("scheduled #%s отправлено", job["id"])
    except AuthExpired as exc:
        await db.set_connection_status(conn["id"], "expired")
        await db.mark_failed(job["id"], "failed_auth", exc.code, exc.message)
    except UnknownResult as exc:
        await db.mark_failed(job["id"], "unknown_result", exc.code, exc.message)
    except MoodleError as exc:
        await db.mark_failed(job["id"], "failed", exc.code, exc.message)
    except Exception as exc:  # noqa: BLE001
        # Тип ошибки без содержимого: в тексте могут быть данные переписки.
        log.error("scheduled #%s: непредвиденная ошибка %s", job["id"], type(exc).__name__)
        await db.mark_failed(job["id"], "unknown_result", "internal", "Внутренняя ошибка. Проверьте диалог.")
    finally:
        if client is not None:
            await client.aclose()


async def _notify_failures() -> None:
    if _notifier is None:
        return
    for item in await db.to_notify():
        try:
            if item.get("notify_failures", 1):
                await _notifier(item["telegram_id"], item)
            await db.mark_notified(item["id"])
        except Exception as exc:  # noqa: BLE001
            log.warning("не удалось уведомить: %s", type(exc).__name__)
            # не помечаем notified — попробуем на следующем тике


async def run_forever(stop: asyncio.Event) -> None:
    recovered = await db.recover_stuck_sending()
    if recovered:
        log.warning("после рестарта %s заданий в статусе unknown_result", recovered)
    log.info("воркер запущен, интервал %.1fс", settings.worker_interval_s)
    while not stop.is_set():
        try:
            while True:
                jobs = await db.claim_due(limit=1)
                if not jobs:
                    break
                await _process(jobs[0])
            await _notify_failures()
        except Exception as exc:  # noqa: BLE001
            log.error("ошибка цикла воркера: %s", type(exc).__name__)
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.worker_interval_s)
        except asyncio.TimeoutError:
            pass
