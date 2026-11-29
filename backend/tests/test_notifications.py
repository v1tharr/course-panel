"""Тесты HTTP-ручек уведомлений (/api/notifications*)."""

from __future__ import annotations

import dataclasses

from fastapi.testclient import TestClient

import app.auth as auth
from app.main import app
from tests.test_core import make_init_data


def test_notifications_list_read_hide_and_isolation(monkeypatch):
    cfg = dataclasses.replace(
        auth.settings,
        bot_token="123:abc",
        allowed_telegram_ids=frozenset({501, 502}),
    )
    monkeypatch.setattr(auth, "settings", cfg)
    h = lambda uid: {"X-Telegram-Init-Data": make_init_data("123:abc", user_id=uid)}

    with TestClient(app) as c:
        # без подключения Moodle — 404
        assert c.get("/api/notifications", headers=h(501)).status_code == 404

        assert c.post("/api/moodle/connect", json={"demo": True}, headers=h(501)).status_code == 200
        assert c.post("/api/moodle/connect", json={"demo": True}, headers=h(502)).status_code == 200

        # 1. GET /api/notifications
        r = c.get("/api/notifications", headers=h(501))
        assert r.status_code == 200
        data = r.json()
        items = data["items"]
        assert len(items) >= 2
        assert data["unread"] == sum(1 for n in items if not n["read"])
        assert data["unread"] > 0

        required_keys = {
            "id",
            "subject",
            "message",
            "time_created",
            "read",
            "context_url",
            "context_name",
            "component",
        }
        assert required_keys.issubset(items[0].keys())

        unread_items = [n for n in items if not n["read"]]
        first_unread_id = unread_items[0]["id"]
        initial_unread = data["unread"]

        # 2. POST /api/notifications/{id}/read
        r_read = c.post(f"/api/notifications/{first_unread_id}/read", headers=h(501))
        assert r_read.status_code == 200
        assert r_read.json() == {"ok": True}

        after_read = c.get("/api/notifications", headers=h(501)).json()
        assert after_read["unread"] == initial_unread - 1
        assert next(n for n in after_read["items"] if n["id"] == first_unread_id)["read"] is True

        # 3. DELETE /api/notifications/{id} — скрытие только у этого пользователя
        hide_id = items[0]["id"]
        r_hide = c.delete(f"/api/notifications/{hide_id}", headers=h(501))
        assert r_hide.status_code == 200
        assert r_hide.json() == {"ok": True}

        after_hide = c.get("/api/notifications", headers=h(501)).json()
        assert all(n["id"] != hide_id for n in after_hide["items"])
        assert len(after_hide["items"]) == len(items) - 1

        # у другого пользователя уведомление не скрыто
        other_items = c.get("/api/notifications", headers=h(502)).json()["items"]
        assert any(n["id"] == hide_id for n in other_items)

        # 4. POST /api/notifications/read-all
        r_all = c.post("/api/notifications/read-all", headers=h(501))
        assert r_all.status_code == 200
        assert r_all.json() == {"ok": True}

        after_all = c.get("/api/notifications", headers=h(501)).json()
        assert after_all["unread"] == 0
        assert all(n["read"] is True for n in after_all["items"])

        c.post("/api/moodle/disconnect", headers=h(501))
        c.post("/api/moodle/disconnect", headers=h(502))


def test_clean_notif_text_strips_digest_footer_and_styles():
    from app.moodle.rest import _clean_notif_text

    raw = (
        "<style>.foo { color: red; }</style>"
        "<p>Опубликована новая лекция по модулю 3.</p>"
        "<br>---------------------------------------------------------------------<br>"
        "Это копия сообщения, отправленного на сайт.<br>"
        "Изменить настройки дайджеста форума: https://moodle.example.edu/mod/forum/index.php"
    )
    assert _clean_notif_text(raw) == "Опубликована новая лекция по модулю 3."

    raw_inline = "Преподаватель ответил в теме. Изменить настройки дайджеста форума"
    assert _clean_notif_text(raw_inline) == "Преподаватель ответил в теме."

    raw_due = (
        "Здравствуйте Студент.\n\n"
        "Скоро наступит срок сдачи задания ЛАБОРАТОРНАЯ\n"
        "РАБОТА №3 ПО БАЗАМ ДАННЫХ\n"
        "по курсу Базы данных.\n\n"
        "СРОК СДАЧИ: ВТОРНИК, 1 ДЕКАБРЯ 2026, 14:00\n\n"
        "Перейти к заданию [1]\n\n"
        "Links:\n------\n[1] https://moodle.example.edu/mod/assign/view.php?id=123"
    )
    cleaned = _clean_notif_text(raw_due)
    assert "Links:" not in cleaned
    assert "Перейти к заданию" not in cleaned
    assert "[1]" not in cleaned
    assert "ЛАБОРАТОРНАЯ РАБОТА №3 ПО БАЗАМ ДАННЫХ по курсу Базы данных." in cleaned
