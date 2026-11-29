import dataclasses
import json
import time

import pytest
import pytest_asyncio

from app import db, notifier
from app.config import _id_set
from tests.test_core import make_init_data


def test_id_set_parsing_and_typo_is_loud():
    assert _id_set("1, 2;3,,", "X") == frozenset({1, 2, 3})
    assert _id_set("", "X") == frozenset()
    with pytest.raises(RuntimeError):
        _id_set("123, abc", "X")
    with pytest.raises(RuntimeError):
        _id_set("-5", "X")


def test_allowlist_multiple_users_and_isolation(monkeypatch):
    from fastapi.testclient import TestClient

    import app.auth as auth
    from app.main import app

    cfg = dataclasses.replace(auth.settings, bot_token="123:abc", allowed_telegram_ids=frozenset({42, 77}))
    monkeypatch.setattr(auth, "settings", cfg)
    h = lambda uid: {"X-Telegram-Init-Data": make_init_data("123:abc", user_id=uid)}
    with TestClient(app) as c:
        assert c.get("/api/session", headers=h(42)).status_code == 200
        assert c.get("/api/session", headers=h(77)).status_code == 200
        assert c.get("/api/session", headers=h(99)).status_code == 403
        # одно и то же Moodle-подключение у двух Telegram ID независимо
        r1 = c.post("/api/moodle/connect", json={"demo": True}, headers=h(42))
        assert r1.status_code == 200
        assert c.get("/api/session", headers=h(77)).json()["connected"] is False  # у 77 своего подключения нет
        assert c.get("/api/conversations", headers=h(77)).status_code == 404
        # настройки уведомлений меняются только у себя
        r = c.post("/api/profile/settings", json={"notify_new": True}, headers=h(42))
        assert r.json()["connection"]["notify_new"] is True
        c.post("/api/moodle/disconnect", headers=h(42))


def test_decide_logic():
    # первый опрос: только точка отсчёта
    n, st = notifier.decide(None, {"1": 10, "2": 20}, set())
    assert n == 0 and st == {"1": 10, "2": 20}
    # новое входящее в диалоге 1
    n, _ = notifier.decide(st, {"1": 11, "2": 20}, set())
    assert n == 1
    # в диалоге 2 новое, но это мы написали (unread=0)
    n, _ = notifier.decide(st, {"1": 10, "2": 21}, {"2"})
    assert n == 0
    # новый диалог
    n, _ = notifier.decide(st, {"1": 10, "2": 20, "3": 5}, set())
    assert n == 1
    # два диалога сразу
    n, _ = notifier.decide(st, {"1": 12, "2": 22}, set())
    assert n == 2
    # ничего не изменилось
    n, _ = notifier.decide(st, dict(st), set())
    assert n == 0


@pytest_asyncio.fixture
async def database(tmp_path):
    await db.init(tmp_path / "n.db")
    yield
    await db.close()


@pytest.mark.asyncio
async def test_notifier_neutral_message_and_baseline(database, monkeypatch):
    from app.moodle.mock import MockMoodleClient

    sent: list[tuple[int, str]] = []

    async def fake_send(tg, text):
        sent.append((tg, text))

    notifier.set_sender(fake_send)
    conn = await db.upsert_connection(555, "mock://demo", "x", 1, "u", "U", "S", "UTC")
    await db.set_settings(conn["id"], True, None)

    async def tick():
        c = await db.get_connection_by_id(conn["id"])
        await notifier._check(c)

    await tick()  # первый опрос: точка отсчёта
    assert sent == []

    # приходит новое входящее: имитируем его в демо-клиенте
    mock = MockMoodleClient(key="tg555")
    from app.moodle.models import Message

    msgs = mock.chat[1]
    new_id = msgs[-1].id + 100
    msgs.append(Message(id=new_id, conversation_id=1, sender_id=1001, sender_name="Анна Петрова",
                        text="СЕКРЕТНЫЙ ТЕКСТ", time=int(time.time()), mine=False))
    mock.conv[1].last_message = "СЕКРЕТНЫЙ ТЕКСТ"
    mock.conv[1].last_message_id = new_id
    mock.conv[1].unread = 1
    mock._persist()

    await tick()
    assert len(sent) == 1 and sent[0][0] == 555
    assert "Новое сообщение" in sent[0][1] and "Анна Петрова" in sent[0][1]
    # имя отправителя ждём, текста сообщения — нет
    assert "СЕКРЕТНЫЙ" not in sent[0][1]

    await tick()  # повторный опрос без изменений — тишина
    assert len(sent) == 1

    # состояние в базе — только числа
    state = json.loads((await db.get_connection_by_id(conn["id"]))["notify_state"])
    assert all(isinstance(v, int) for v in state.values())


@pytest.mark.asyncio
async def test_failure_notifications_can_be_switched_off(database):
    from app import worker

    calls: list[int] = []

    async def fake(tg, sched):
        calls.append(tg)

    worker.set_notifier(fake)
    conn = await db.upsert_connection(1, "mock://demo", "x", 1, "u", "U", "S", "UTC")
    row = await db.add_scheduled(conn["id"], 1, "t", db.now() - 1)
    await db.mark_failed(row["id"], "failed", "x", "m")
    await db.set_settings(conn["id"], None, False)
    await worker._notify_failures()
    assert calls == []                                       # выключено — молчим
    assert (await db.get_scheduled(row["id"]))["notified"] == 1   # но повторять не будем

    row2 = await db.add_scheduled(conn["id"], 1, "t2", db.now() - 1)
    await db.mark_failed(row2["id"], "failed", "x", "m")
    await db.set_settings(conn["id"], None, True)
    await worker._notify_failures()
    assert calls == [1]


@pytest.mark.asyncio
async def test_migration_adds_columns_to_old_database(tmp_path):
    import aiosqlite

    path = tmp_path / "old.db"
    async with aiosqlite.connect(path) as old:
        await old.executescript(
            """CREATE TABLE connections (id INTEGER PRIMARY KEY AUTOINCREMENT, telegram_id INTEGER NOT NULL UNIQUE,
            base_url TEXT NOT NULL, token_enc TEXT NOT NULL, moodle_user_id INTEGER NOT NULL DEFAULT 0,
            username TEXT NOT NULL DEFAULT '', fullname TEXT NOT NULL DEFAULT '', site_name TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'active', timezone TEXT NOT NULL DEFAULT 'UTC',
            created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL);
            INSERT INTO connections(telegram_id, base_url, token_enc, created_at, updated_at) VALUES (9,'https://x','t',1,1);"""
        )
        await old.commit()
    await db.init(path)
    try:
        c = await db.get_connection(9)
        assert (
            c["notify_new"] == 0
            and c["notify_failures"] == 1
            and c["notify_state"] is None
            and c["notify_moodle"] == 0
            and c["notify_moodle_last_id"] is None
        )
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_notifier_moodle_notifications_baseline_and_push(database):
    from app.moodle.mock import MockMoodleClient
    from app.moodle.models import Notification

    sent: list[tuple[int, str]] = []

    async def fake_send(tg, text):
        sent.append((tg, text))

    notifier.set_sender(fake_send)
    conn = await db.upsert_connection(777, "mock://demo", "x", 1, "u", "U", "S", "UTC")
    await db.set_settings(conn["id"], notify_moodle=True)

    async def tick():
        c = await db.get_connection_by_id(conn["id"])
        await notifier._check(c)

    # первый опрос — точка отсчёта, старые не шлём
    await tick()
    assert sent == []

    # приходит новое непрочитанное уведомление
    mock = MockMoodleClient(key="tg777")
    next_id = max(n.id for n in mock.notifs) + 1
    mock.notifs.append(
        Notification(
            id=next_id,
            subject="Срок сдачи Задание 3: воскресенье, 29 ноября",
            message="Длинный текст уведомления, который не должен попасть в чат бота",
            time_created=int(time.time()),
            read=False,
        )
    )
    mock._persist()

    await tick()
    assert len(sent) == 1 and sent[0][0] == 777
    assert "Срок сдачи Задание 3" in sent[0][1]
    assert "Длинный текст" not in sent[0][1]

    # повторный опрос без новых уведомлений — тишина
    await tick()
    assert len(sent) == 1
