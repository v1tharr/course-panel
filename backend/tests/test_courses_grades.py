"""Тесты HTTP-ручек курсов и оценок (/api/courses*, /api/grades)."""

from __future__ import annotations

import dataclasses

from fastapi.testclient import TestClient

import app.auth as auth
from app.main import app
from tests.test_core import make_init_data


def test_courses_search_enrol_unenrol_and_grades(monkeypatch):
    cfg = dataclasses.replace(
        auth.settings,
        bot_token="123:abc",
        allowed_telegram_ids=frozenset({601}),
    )
    monkeypatch.setattr(auth, "settings", cfg)
    headers = {"X-Telegram-Init-Data": make_init_data("123:abc", user_id=601)}

    with TestClient(app) as c:
        # без подключения Moodle — 404
        assert c.get("/api/courses", headers=headers).status_code == 404
        assert c.get("/api/grades", headers=headers).status_code == 404

        assert c.post("/api/moodle/connect", json={"demo": True}, headers=headers).status_code == 200

        # 1. GET /api/courses
        r = c.get("/api/courses", headers=headers)
        assert r.status_code == 200
        courses = r.json()["items"]
        assert len(courses) == 3
        assert all(course["enrolled"] is True for course in courses)
        assert all(course["url"].startswith("https://") for course in courses)

        # 2. GET /api/courses/search (короткий запрос пустой, нормальный находит незаписанный курс)
        assert c.get("/api/courses/search?q=a", headers=headers).json()["items"] == []
        r_search = c.get("/api/courses/search?q=TypeScript", headers=headers)
        assert r_search.status_code == 200
        found = r_search.json()["items"]
        assert len(found) == 1
        assert found[0]["id"] == 104
        assert found[0]["enrolled"] is False

        # 3. POST /api/courses/{id}/enrol — открытый курс
        r_enrol = c.post("/api/courses/104/enrol", json={}, headers=headers)
        assert r_enrol.status_code == 200
        assert r_enrol.json() == {"ok": True}
        assert any(item["id"] == 104 for item in c.get("/api/courses", headers=headers).json()["items"])

        # 4. POST /api/courses/{id}/enrol — курс с кодовым словом
        r_need_key = c.post("/api/courses/105/enrol", json={}, headers=headers)
        assert r_need_key.status_code == 400
        assert r_need_key.json()["detail"]["code"] == "enrol_key_required"

        r_ok_key = c.post("/api/courses/105/enrol", json={"password": "2026"}, headers=headers)
        assert r_ok_key.status_code == 200
        assert any(item["id"] == 105 for item in c.get("/api/courses", headers=headers).json()["items"])

        # 5. POST /api/courses/{id}/unenrol
        r_leave = c.post("/api/courses/104/unenrol", headers=headers)
        assert r_leave.status_code == 200
        assert r_leave.json() == {"ok": True}
        assert all(item["id"] != 104 for item in c.get("/api/courses", headers=headers).json()["items"])

        # 6. GET /api/grades
        r_grades = c.get("/api/grades", headers=headers)
        assert r_grades.status_code == 200
        grades = r_grades.json()["items"]
        assert len(grades) >= 3
        first = next(g for g in grades if g["course_id"] == 101)
        assert first["course_name"] == "Базы данных и SQL"
        assert first["grade"] == "85,00"
        assert first["course_url"].endswith("/course/view.php?id=101")
        assert first["grade_url"].endswith("/grade/report/user/index.php?id=101")

        # 7. GET /api/courses/{id}/grades — детализация оценок по элементам курса
        r_det = c.get("/api/courses/101/grades", headers=headers)
        assert r_det.status_code == 200
        det_items = r_det.json()["items"]
        assert len(det_items) == 4
        assert det_items[0]["url"].endswith("/mod/assign/view.php?id=5001")
        assert det_items[-1]["item_type"] == "course"

        # 8. GET /api/courses/{id}/contents — ленивое содержимое + per-user кэш
        r_mod1 = c.get("/api/courses/101/contents", headers=headers)
        assert r_mod1.status_code == 200
        d1 = r_mod1.json()
        assert d1["cached"] is False
        assert len(d1["items"]) == 4
        assert d1["items"][0]["modname"] == "assign"
        assert d1["items"][0]["url"].startswith("https://")

        # повторный запрос отдаёт из кэша
        r_mod2 = c.get("/api/courses/101/contents", headers=headers)
        assert r_mod2.status_code == 200
        assert r_mod2.json()["cached"] is True

        # ?refresh=true обходит кэш
        r_mod3 = c.get("/api/courses/101/contents?refresh=true", headers=headers)
        assert r_mod3.status_code == 200
        assert r_mod3.json()["cached"] is False

        # 9. POST / DELETE /api/courses/{id}/pin — закреплённые сверху
        r_pin = c.post("/api/courses/103/pin", headers=headers)
        assert r_pin.status_code == 200
        after_pin = c.get("/api/courses", headers=headers).json()["items"]
        assert after_pin[0]["id"] == 103
        assert after_pin[0]["pinned"] is True

        r_unpin = c.delete("/api/courses/103/pin", headers=headers)
        assert r_unpin.status_code == 200
        after_unpin = c.get("/api/courses", headers=headers).json()["items"]
        assert all(item["pinned"] is False for item in after_unpin)

        # 10. POST / DELETE /api/courses/{id}/hide — скрытие курсов
        r_hide = c.post("/api/courses/102/hide", headers=headers)
        assert r_hide.status_code == 200
        after_hide = c.get("/api/courses", headers=headers).json()["items"]
        assert next(item for item in after_hide if item["id"] == 102)["hidden"] is True
        assert after_hide[-1]["id"] == 102

        r_unhide = c.delete("/api/courses/102/hide", headers=headers)
        assert r_unhide.status_code == 200
        after_unhide = c.get("/api/courses", headers=headers).json()["items"]
        assert all(item["hidden"] is False for item in after_unhide)

        c.post("/api/moodle/disconnect", headers=headers)


def test_disabled_modules_config_and_guard(monkeypatch):
    import app.api as api_mod
    from app.config import _module_set

    mods, unknown = _module_set("grades, COURSES; bogus")
    assert mods == frozenset({"grades", "courses"})
    assert unknown == ["bogus"]

    cfg_auth = dataclasses.replace(
        auth.settings,
        bot_token="123:abc",
        allowed_telegram_ids=frozenset({602}),
    )
    cfg_api = dataclasses.replace(
        api_mod.settings,
        disabled_modules=frozenset({"grades", "notifications"}),
    )
    monkeypatch.setattr(auth, "settings", cfg_auth)
    monkeypatch.setattr(api_mod, "settings", cfg_api)
    headers = {"X-Telegram-Init-Data": make_init_data("123:abc", user_id=602)}

    with TestClient(app) as c:
        cfg_resp = c.get("/api/config", headers=headers)
        assert cfg_resp.status_code == 200
        assert cfg_resp.json()["disabled_modules"] == ["grades", "notifications"]

        assert c.post("/api/moodle/connect", json={"demo": True}, headers=headers).status_code == 200
        assert c.get("/api/courses", headers=headers).status_code == 200

        r_grades = c.get("/api/grades", headers=headers)
        assert r_grades.status_code == 403
        assert r_grades.json()["detail"]["code"] == "module_disabled"

        r_notifs = c.get("/api/notifications", headers=headers)
        assert r_notifs.status_code == 403
        assert r_notifs.json()["detail"]["code"] == "module_disabled"

        c.post("/api/moodle/disconnect", headers=headers)


def test_bot_quick_commands_unread_and_grades(monkeypatch):
    import asyncio

    import app.bot as bot_mod
    from app import db

    async def _run():
        await db.upsert_connection(603, "mock://demo", "x", 1, "u", "U", "S", "UTC")
        try:
            u_text = await bot_mod.format_unread_reply(603)
            assert "Непрочитанных сообщений" in u_text
            assert "Непрочитанных уведомлений" in u_text

            g_text = await bot_mod.format_grades_reply(603)
            assert "Базы данных и SQL — 85,00" in g_text

            cfg_disabled = dataclasses.replace(bot_mod.settings, disabled_modules=frozenset({"grades"}))
            monkeypatch.setattr(bot_mod, "settings", cfg_disabled)
            assert "отключён" in await bot_mod.format_grades_reply(603)
        finally:
            await db.delete_connection(603)

    with TestClient(app):
        asyncio.run(_run())
