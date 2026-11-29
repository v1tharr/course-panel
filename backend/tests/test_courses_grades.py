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

        c.post("/api/moodle/disconnect", headers=headers)
