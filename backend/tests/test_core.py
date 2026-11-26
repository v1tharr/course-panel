import asyncio
import hashlib
import hmac
import json
import time
from pathlib import Path
from urllib.parse import urlencode

import pytest
import pytest_asyncio

from app import db, worker
from app.auth import validate_init_data
from app.crypto import TokenBox
from app.moodle.errors import AuthExpired, UnknownResult
from app.moodle.rest import _flatten
from app.moodle.urlcheck import normalize_base_url


def make_init_data(token: str, user_id: int = 42, age: int = 0) -> str:
    fields = {"auth_date": str(int(time.time()) - age), "user": json.dumps({"id": user_id, "first_name": "T"})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(fields)


def test_init_data_valid_and_tampered():
    ok = make_init_data("123:abc")
    assert validate_init_data(ok, "123:abc").id == 42
    with pytest.raises(ValueError):
        validate_init_data(ok, "other:token")
    with pytest.raises(ValueError):
        validate_init_data(ok.replace("%22id%22%3A+42", "%22id%22%3A+43"), "123:abc")
    with pytest.raises(ValueError):
        validate_init_data(make_init_data("123:abc", age=999999), "123:abc")


def test_crypto_roundtrip_and_wrong_key():
    a, b = TokenBox("one"), TokenBox("two")
    blob = a.encrypt("secret-token")
    assert "secret" not in blob
    assert a.decrypt(blob) == "secret-token"
    with pytest.raises(ValueError):
        b.decrypt(blob)


def test_flatten_moodle_form_encoding():
    out: list = []
    _flatten("messages", [{"text": "hi", "textformat": 1}], out)
    assert ("messages[0][text]", "hi") in out and ("messages[0][textformat]", "1") in out


def test_normalize_url():
    assert normalize_base_url("Moodle.Example.edu/login/index.php") == "https://moodle.example.edu"
    assert normalize_base_url("https://x.ru/moodle/") == "https://x.ru/moodle"


@pytest_asyncio.fixture
async def database(tmp_path: Path):
    await db.init(tmp_path / "q.db")
    yield
    await db.close()


async def _conn() -> int:
    c = await db.upsert_connection(7, "mock://demo", "x", 1, "u", "U", "S", "UTC")
    return c["id"]


@pytest.mark.asyncio
async def test_claim_is_atomic(database):
    cid = await _conn()
    await db.add_scheduled(cid, 1, "a", db.now() - 5)
    results = await asyncio.gather(*[db.claim_due(1) for _ in range(8)])
    claimed = [r for batch in results for r in batch]
    assert len(claimed) == 1
    assert claimed[0]["status"] == "sending"


@pytest.mark.asyncio
async def test_future_not_claimed_and_edit_cancel(database):
    cid = await _conn()
    row = await db.add_scheduled(cid, 1, "later", db.now() + 3600)
    assert await db.claim_due(5) == []
    assert await db.update_pending(row["id"], "edited", None)
    assert (await db.get_scheduled(row["id"]))["text"] == "edited"
    assert await db.cancel_pending(row["id"])
    assert not await db.update_pending(row["id"], "x", None)


@pytest.mark.asyncio
async def test_restart_keeps_pending_and_flags_sending(database, tmp_path):
    cid = await _conn()
    pend = await db.add_scheduled(cid, 1, "p", db.now() + 3600)
    due = await db.add_scheduled(cid, 1, "d", db.now() - 1)
    await db.claim_due(1)  # → sending, процесс «упал»
    await db.close()
    await db.init(tmp_path / "q.db")
    assert await db.recover_stuck_sending() == 1
    assert (await db.get_scheduled(pend["id"]))["status"] == "pending"
    after = await db.get_scheduled(due["id"])
    assert after["status"] == "unknown_result"
    assert await db.claim_due(5) == []  # дубль не отправляется автоматически


@pytest.mark.asyncio
async def test_worker_sends_via_mock(database):
    from app.moodle.mock import MockMoodleClient

    cid = await _conn()
    row = await db.add_scheduled(cid, 1, "scheduled hello", db.now() - 1)
    job = (await db.claim_due(1))[0]
    await worker._process(job)
    assert (await db.get_scheduled(row["id"]))["status"] == "sent"
    msgs, _ = await MockMoodleClient(key="tg7").get_messages(1, limit=50)
    assert msgs[-1].text == "scheduled hello"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "exc,status,conn_status",
    [(AuthExpired(), "failed_auth", "expired"), (UnknownResult(), "unknown_result", "active")],
)
async def test_worker_failure_states(database, monkeypatch, exc, status, conn_status):
    class Boom:
        async def send_message(self, *_):
            raise exc

        async def aclose(self):
            pass

    monkeypatch.setattr(worker, "client_for", lambda _c: Boom())
    cid = await _conn()
    row = await db.add_scheduled(cid, 1, "keep me", db.now() - 1)
    await worker._process((await db.claim_due(1))[0])
    got = await db.get_scheduled(row["id"])
    assert got["status"] == status and got["text"] == "keep me"
    assert (await db.get_connection_by_id(cid))["status"] == conn_status
    assert await db.claim_due(5) == []  # автоповтора нет
    assert await db.retry(row["id"], db.now() - 1)  # только явный повтор
    assert len(await db.claim_due(5)) == 1


def test_api_flow_demo():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        assert c.get("/api/session").json()["connected"] is False
        r = c.post("/api/moodle/connect", json={"demo": True, "timezone": "Asia/Tomsk"})
        assert r.status_code == 200 and r.json()["connection"]["demo"] is True
        convs = c.get("/api/conversations").json()
        assert convs["items"] and convs["unread_total"] >= 1
        cid = convs["items"][0]["id"]
        page = c.get(f"/api/conversations/{cid}/messages?limit=2").json()
        assert len(page["items"]) <= 2
        assert c.post(f"/api/conversations/{cid}/send", json={"text": "привет"}).json()["ok"]
        s = c.post("/api/scheduled", json={"conversation_id": cid, "text": "позже", "send_at": int(time.time()) + 3600})
        sid = s.json()["item"]["id"]
        assert c.post("/api/scheduled", json={"conversation_id": cid, "text": "x", "send_at": 1}).status_code == 422
        assert c.patch(f"/api/scheduled/{sid}", json={"text": "новый"}).json()["item"]["text"] == "новый"
        assert c.delete(f"/api/scheduled/{sid}").json()["ok"]
        assert c.get("/api/scheduled").json()["items"] == []
        assert c.post("/api/moodle/disconnect").json()["ok"]


def test_only_owner_passes_backend_check(monkeypatch):
    """Подпись настоящая, но Telegram ID чужой → 403. Владелец → 200."""
    import dataclasses

    from fastapi.testclient import TestClient

    import app.auth as auth
    from app.main import app

    cfg = dataclasses.replace(auth.settings, bot_token="123:abc", allowed_telegram_ids=frozenset({42}))
    monkeypatch.setattr(auth, "settings", cfg)
    with TestClient(app) as c:
        h = lambda uid: {"X-Telegram-Init-Data": make_init_data("123:abc", user_id=uid)}
        assert c.get("/api/session", headers=h(42)).status_code == 200
        assert c.get("/api/session", headers=h(43)).status_code == 403
        assert c.get("/api/session").status_code == 401 or cfg.dev_mode  # без подписи
        bad = make_init_data("other:token", user_id=42)
        assert c.get("/api/session", headers={"X-Telegram-Init-Data": bad}).status_code == 401


def test_dev_mode_header_bypass_closed_when_bot_token_set(monkeypatch):
    """Если задан BOT_TOKEN, подпись обязательна даже в DEV_MODE при наличии заголовка."""
    import dataclasses

    from fastapi.testclient import TestClient

    import app.auth as auth
    from app.main import app

    cfg = dataclasses.replace(auth.settings, bot_token="123:abc", allowed_telegram_ids=frozenset({42}))
    monkeypatch.setattr(auth, "settings", cfg)
    with TestClient(app) as c:
        r = c.get("/api/session", headers={"X-Telegram-Init-Data": "hash=deadbeef&auth_date=1"})
        assert r.status_code == 401
