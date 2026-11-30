"""SQLite: подключения Moodle и очередь отложенных сообщений."""

from __future__ import annotations

import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS connections (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id     INTEGER NOT NULL UNIQUE,
    base_url        TEXT    NOT NULL,
    token_enc       TEXT    NOT NULL,
    moodle_user_id  INTEGER NOT NULL DEFAULT 0,
    username        TEXT    NOT NULL DEFAULT '',
    fullname        TEXT    NOT NULL DEFAULT '',
    site_name       TEXT    NOT NULL DEFAULT '',
    status          TEXT    NOT NULL DEFAULT 'active',  -- active | expired
    timezone        TEXT    NOT NULL DEFAULT 'UTC',
    notify_new      INTEGER NOT NULL DEFAULT 0,
    notify_failures INTEGER NOT NULL DEFAULT 1,
    notify_state    TEXT,
    notify_moodle   INTEGER NOT NULL DEFAULT 0,
    notify_moodle_last_id INTEGER,
    created_at      INTEGER NOT NULL,
    updated_at      INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS scheduled_messages (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    connection_id     INTEGER NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    conversation_id   INTEGER NOT NULL,
    text              TEXT    NOT NULL,
    send_at           INTEGER NOT NULL,                -- UTC epoch seconds
    status            TEXT    NOT NULL DEFAULT 'pending',
    -- pending | sending | sent | failed_auth | failed | unknown_result | cancelled
    error_code        TEXT,
    error_message     TEXT,
    attempts          INTEGER NOT NULL DEFAULT 0,
    moodle_message_id INTEGER,
    notified          INTEGER NOT NULL DEFAULT 0,
    created_at        INTEGER NOT NULL,
    updated_at        INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS hidden_notifications (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    connection_id   INTEGER NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    notification_id INTEGER NOT NULL,
    created_at      INTEGER NOT NULL,
    UNIQUE(connection_id, notification_id)
);

CREATE TABLE IF NOT EXISTS pinned_courses (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    connection_id INTEGER NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    course_id     INTEGER NOT NULL,
    created_at    INTEGER NOT NULL,
    UNIQUE(connection_id, course_id)
);

CREATE TABLE IF NOT EXISTS hidden_courses (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    connection_id INTEGER NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    course_id     INTEGER NOT NULL,
    created_at    INTEGER NOT NULL,
    UNIQUE(connection_id, course_id)
);

CREATE INDEX IF NOT EXISTS idx_hidden_conn ON hidden_notifications(connection_id);
CREATE INDEX IF NOT EXISTS idx_pinned_conn ON pinned_courses(connection_id);
CREATE INDEX IF NOT EXISTS idx_hidden_course_conn ON hidden_courses(connection_id);
CREATE INDEX IF NOT EXISTS idx_sched_due ON scheduled_messages(status, send_at);
CREATE INDEX IF NOT EXISTS idx_sched_conv ON scheduled_messages(connection_id, conversation_id);
"""

_db: aiosqlite.Connection | None = None


async def init(path: Path) -> None:
    global _db
    path.parent.mkdir(parents=True, exist_ok=True)
    _db = await aiosqlite.connect(path)
    _db.row_factory = aiosqlite.Row
    await _db.execute("PRAGMA journal_mode=WAL")
    await _db.execute("PRAGMA foreign_keys=ON")
    await _db.execute("PRAGMA busy_timeout=5000")
    await _db.executescript(SCHEMA)
    await _migrate()
    await _db.commit()


# Колонки, добавленные после первого релиза: для уже созданных баз.
_ADDED_COLUMNS = [
    ("connections", "notify_new", "INTEGER NOT NULL DEFAULT 0"),
    ("connections", "notify_failures", "INTEGER NOT NULL DEFAULT 1"),
    ("connections", "notify_state", "TEXT"),
    ("connections", "notify_moodle", "INTEGER NOT NULL DEFAULT 0"),
    ("connections", "notify_moodle_last_id", "INTEGER"),
]


async def _migrate() -> None:
    assert _db is not None
    for table, column, ddl in _ADDED_COLUMNS:
        cur = await _db.execute(f"PRAGMA table_info({table})")
        have = {row[1] for row in await cur.fetchall()}
        await cur.close()
        if column not in have:
            await _db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


async def close() -> None:
    global _db
    if _db is not None:
        await _db.close()
        _db = None


def conn() -> aiosqlite.Connection:
    if _db is None:
        raise RuntimeError("БД не инициализирована")
    return _db


def now() -> int:
    return int(time.time())


async def one(sql: str, params: tuple | list = ()) -> dict[str, Any] | None:
    cur = await conn().execute(sql, params)
    row = await cur.fetchone()
    await cur.close()
    return dict(row) if row else None


async def many(sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
    cur = await conn().execute(sql, params)
    rows = await cur.fetchall()
    await cur.close()
    return [dict(r) for r in rows]


async def run(sql: str, params: tuple | list = ()) -> int:
    cur = await conn().execute(sql, params)
    await conn().commit()
    n = cur.rowcount
    await cur.close()
    return n


# --- подключения -------------------------------------------------------------


async def get_connection(telegram_id: int) -> dict[str, Any] | None:
    return await one("SELECT * FROM connections WHERE telegram_id=?", (telegram_id,))


async def get_connection_by_id(connection_id: int) -> dict[str, Any] | None:
    return await one("SELECT * FROM connections WHERE id=?", (connection_id,))


async def upsert_connection(
    telegram_id: int,
    base_url: str,
    token_enc: str,
    moodle_user_id: int,
    username: str,
    fullname: str,
    site_name: str,
    timezone: str | None = None,
) -> dict[str, Any]:
    ts = now()
    existing = await get_connection(telegram_id)
    if existing:
        await run(
            """UPDATE connections SET base_url=?, token_enc=?, moodle_user_id=?, username=?,
               fullname=?, site_name=?, status='active', updated_at=?, notify_state=NULL,
               notify_moodle_last_id=NULL,
               timezone=COALESCE(?, timezone) WHERE id=?""",
            (base_url, token_enc, moodle_user_id, username, fullname, site_name, ts, timezone, existing["id"]),
        )
    else:
        await run(
            """INSERT INTO connections(telegram_id, base_url, token_enc, moodle_user_id, username,
               fullname, site_name, status, timezone, created_at, updated_at)
               VALUES(?,?,?,?,?,?,?, 'active', ?, ?, ?)""",
            (telegram_id, base_url, token_enc, moodle_user_id, username, fullname, site_name, timezone or "UTC", ts, ts),
        )
    row = await get_connection(telegram_id)
    assert row is not None
    return row


async def set_connection_status(connection_id: int, status: str) -> None:
    await run("UPDATE connections SET status=?, updated_at=? WHERE id=?", (status, now(), connection_id))


async def set_timezone(connection_id: int, tz: str) -> None:
    await run("UPDATE connections SET timezone=?, updated_at=? WHERE id=?", (tz, now(), connection_id))


async def set_settings(
    connection_id: int,
    notify_new: bool | None = None,
    notify_failures: bool | None = None,
    notify_moodle: bool | None = None,
) -> None:
    sets, params = ["updated_at=?"], [now()]
    if notify_new is not None:
        sets.append("notify_new=?")
        params.append(1 if notify_new else 0)
        sets.append("notify_state=NULL")  # при включении начинаем с чистой «точки отсчёта»
    if notify_failures is not None:
        sets.append("notify_failures=?")
        params.append(1 if notify_failures else 0)
    if notify_moodle is not None:
        sets.append("notify_moodle=?")
        params.append(1 if notify_moodle else 0)
        sets.append("notify_moodle_last_id=NULL")  # при включении начинаем с чистой «точки отсчёта»
    params.append(connection_id)
    await run(f"UPDATE connections SET {', '.join(sets)} WHERE id=?", params)


async def list_notify_connections() -> list[dict[str, Any]]:
    return await many("SELECT * FROM connections WHERE status='active' AND (notify_new=1 OR notify_moodle=1)")


async def set_notify_state(connection_id: int, state: str | None) -> None:
    await run("UPDATE connections SET notify_state=? WHERE id=?", (state, connection_id))


async def set_notify_moodle_last_id(connection_id: int, last_id: int | None) -> None:
    await run("UPDATE connections SET notify_moodle_last_id=? WHERE id=?", (last_id, connection_id))


async def delete_connection(telegram_id: int) -> None:
    await run("DELETE FROM connections WHERE telegram_id=?", (telegram_id,))


# --- очередь -----------------------------------------------------------------


async def add_scheduled(connection_id: int, conversation_id: int, text: str, send_at: int) -> dict[str, Any]:
    ts = now()
    cur = await conn().execute(
        """INSERT INTO scheduled_messages(connection_id, conversation_id, text, send_at, status, created_at, updated_at)
           VALUES(?,?,?,?, 'pending', ?, ?)""",
        (connection_id, conversation_id, text, send_at, ts, ts),
    )
    await conn().commit()
    new_id = cur.lastrowid
    await cur.close()
    row = await get_scheduled(new_id)
    assert row is not None
    return row


async def get_scheduled(sched_id: int) -> dict[str, Any] | None:
    return await one("SELECT * FROM scheduled_messages WHERE id=?", (sched_id,))


async def list_scheduled(connection_id: int, conversation_id: int | None = None) -> list[dict[str, Any]]:
    if conversation_id is None:
        return await many(
            """SELECT * FROM scheduled_messages WHERE connection_id=? AND status!='cancelled'
               ORDER BY send_at ASC""",
            (connection_id,),
        )
    return await many(
        """SELECT * FROM scheduled_messages WHERE connection_id=? AND conversation_id=?
           AND status!='cancelled' ORDER BY send_at ASC""",
        (connection_id, conversation_id),
    )


async def claim_due(limit: int = 1) -> list[dict[str, Any]]:
    """Атомарно забирает готовые задания: pending → sending."""
    ts = now()
    cur = await conn().execute(
        """UPDATE scheduled_messages
           SET status='sending', attempts=attempts+1, updated_at=?
           WHERE id IN (
               SELECT id FROM scheduled_messages
               WHERE status='pending' AND send_at<=?
               ORDER BY send_at ASC LIMIT ?
           ) AND status='pending'
           RETURNING *""",
        (ts, ts, limit),
    )
    rows = await cur.fetchall()
    await cur.close()
    await conn().commit()
    return [dict(r) for r in rows]


async def recover_stuck_sending() -> int:
    """После падения процесса задания в 'sending' имеют неизвестный результат.

    Автоматически не повторяем: возможен дубль в Moodle.
    """
    return await run(
        """UPDATE scheduled_messages
           SET status='unknown_result', error_code='unknown_result',
               error_message='Сервис был перезапущен во время отправки. Проверьте диалог.',
               updated_at=?
           WHERE status='sending'""",
        (now(),),
    )


async def mark_sent(sched_id: int, moodle_message_id: int) -> None:
    await run(
        """UPDATE scheduled_messages SET status='sent', moodle_message_id=?, error_code=NULL,
           error_message=NULL, updated_at=? WHERE id=?""",
        (moodle_message_id, now(), sched_id),
    )


async def mark_failed(sched_id: int, status: str, code: str, message: str) -> None:
    await run(
        """UPDATE scheduled_messages SET status=?, error_code=?, error_message=?, notified=0,
           updated_at=? WHERE id=?""",
        (status, code, message[:500], now(), sched_id),
    )


async def update_pending(sched_id: int, text: str | None, send_at: int | None) -> bool:
    """Редактирование разрешено только пока задание не взято воркером."""
    sets, params = ["updated_at=?"], [now()]
    if text is not None:
        sets.append("text=?")
        params.append(text)
    if send_at is not None:
        sets.append("send_at=?")
        params.append(send_at)
    params.extend([sched_id])
    n = await run(
        f"UPDATE scheduled_messages SET {', '.join(sets)} "
        "WHERE id=? AND status IN ('pending','failed_auth','failed')",
        params,
    )
    return n > 0


async def cancel_pending(sched_id: int) -> bool:
    n = await run(
        """UPDATE scheduled_messages SET status='cancelled', updated_at=?
           WHERE id=? AND status IN ('pending','failed_auth','failed','unknown_result')""",
        (now(), sched_id),
    )
    return n > 0


async def retry(sched_id: int, send_at: int) -> bool:
    """Подтверждённая пользователем повторная отправка."""
    n = await run(
        """UPDATE scheduled_messages SET status='pending', send_at=?, error_code=NULL,
           error_message=NULL, notified=0, updated_at=?
           WHERE id=? AND status IN ('failed_auth','failed','unknown_result')""",
        (send_at, now(), sched_id),
    )
    return n > 0


async def mark_resolved(sched_id: int) -> bool:
    """Пользователь проверил диалог вручную и считает сообщение доставленным."""
    n = await run(
        """UPDATE scheduled_messages SET status='sent', updated_at=?
           WHERE id=? AND status='unknown_result'""",
        (now(), sched_id),
    )
    return n > 0


async def to_notify() -> list[dict[str, Any]]:
    return await many(
        """SELECT s.*, c.telegram_id AS telegram_id, c.notify_failures AS notify_failures FROM scheduled_messages s
           JOIN connections c ON c.id = s.connection_id
           WHERE s.status IN ('failed_auth','failed','unknown_result') AND s.notified=0"""
    )


async def mark_notified(sched_id: int) -> None:
    await run("UPDATE scheduled_messages SET notified=1 WHERE id=?", (sched_id,))


# --- скрытые уведомления (только внутри Mini App) ----------------------------


async def hide_notification(connection_id: int, notification_id: int) -> None:
    """Прячет уведомление в интерфейсе. В Moodle ничего не удаляется."""
    await run(
        """INSERT OR IGNORE INTO hidden_notifications(connection_id, notification_id, created_at)
           VALUES(?,?,?)""",
        (connection_id, notification_id, now()),
    )


async def hidden_notification_ids(connection_id: int) -> set[int]:
    rows = await many(
        "SELECT notification_id FROM hidden_notifications WHERE connection_id=?",
        (connection_id,),
    )
    return {int(r["notification_id"]) for r in rows}


async def unhide_all(connection_id: int) -> None:
    await run("DELETE FROM hidden_notifications WHERE connection_id=?", (connection_id,))


# --- закреплённые курсы (только внутри Mini App) -----------------------------


async def pin_course(connection_id: int, course_id: int) -> None:
    await run(
        """INSERT OR IGNORE INTO pinned_courses(connection_id, course_id, created_at)
           VALUES(?,?,?)""",
        (connection_id, course_id, now()),
    )


async def unpin_course(connection_id: int, course_id: int) -> None:
    await run(
        "DELETE FROM pinned_courses WHERE connection_id=? AND course_id=?",
        (connection_id, course_id),
    )


async def pinned_course_ids(connection_id: int) -> set[int]:
    rows = await many(
        "SELECT course_id FROM pinned_courses WHERE connection_id=?",
        (connection_id,),
    )
    return {int(r["course_id"]) for r in rows}


async def hide_course(connection_id: int, course_id: int) -> None:
    await run(
        """INSERT OR IGNORE INTO hidden_courses(connection_id, course_id, created_at)
           VALUES(?,?,?)""",
        (connection_id, course_id, now()),
    )


async def unhide_course(connection_id: int, course_id: int) -> None:
    await run(
        "DELETE FROM hidden_courses WHERE connection_id=? AND course_id=?",
        (connection_id, course_id),
    )


async def hidden_course_ids(connection_id: int) -> set[int]:
    rows = await many(
        "SELECT course_id FROM hidden_courses WHERE connection_id=?",
        (connection_id,),
    )
    return {int(r["course_id"]) for r in rows}


@asynccontextmanager
async def lifespan(path: Path) -> AsyncIterator[None]:
    await init(path)
    try:
        yield
    finally:
        await close()
