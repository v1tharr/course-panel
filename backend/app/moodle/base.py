"""Интерфейс клиента Moodle.

Интерфейс Mini App и планировщик работают только через эти методы, поэтому
mock-реализация подменяется без правок в остальном коде.
"""

from __future__ import annotations

import re
from typing import Protocol, runtime_checkable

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

_TAG_RE = re.compile(r"<[^>]+>")
_BR_RE = re.compile(r"<\s*br\s*/?\s*>", re.IGNORECASE)


def plain_text(raw: str | None) -> str:
    """Moodle отдаёт text уже с HTML-разметкой. В Mini App показываем текст."""
    if not raw:
        return ""
    import html as _html

    out = _BR_RE.sub("\n", raw)
    out = _TAG_RE.sub("", out)
    return _html.unescape(out).strip()


@runtime_checkable
class MoodleClient(Protocol):
    async def site_info(self) -> SiteInfo: ...

    async def list_conversations(self, offset: int = 0, limit: int = 30) -> tuple[list[Conversation], bool]:
        """Возвращает страницу диалогов и признак «есть ещё»."""
        ...

    async def get_messages(
        self, conversation_id: int, limit: int = 30, offset: int = 0
    ) -> tuple[list[Message], bool]:
        """Сообщения от старых к новым. offset считается от самых новых.

        Возвращает страницу и признак «есть более старые».
        """
        ...

    async def send_message(self, conversation_id: int, text: str) -> int: ...

    async def mark_conversation_read(self, conversation_id: int) -> None:
        """Сообщить Moodle, что диалог прочитан. Не критично для работы."""
        ...

    async def member_info(self, conversation_id: int) -> Member | None:
        """Собеседник: онлайн, показывать ли статус, время последнего входа."""
        ...

    async def search_contacts(self, query: str, limit: int = 20) -> list[Member]:
        """Поиск новых собеседников по ФИО или логину."""
        ...

    async def send_to_user(self, user_id: int, text: str) -> int:
        """Первое сообщение новому собеседнику: диалог в Moodle создаётся сам."""
        ...

    async def list_notifications(self, limit: int = 30, offset: int = 0) -> list[Notification]:
        """Уведомления пользователя, свежие сверху."""
        ...

    async def mark_notification_read(self, notification_id: int) -> None:
        """Отметить одно уведомление прочитанным в Moodle. Не критично."""
        ...

    async def mark_all_notifications_read(self) -> None:
        """Отметить все уведомления прочитанными в Moodle."""
        ...

    async def list_courses(self) -> list[Course]:
        """Курсы, на которые записан пользователь."""
        ...

    async def set_course_hidden(self, course_id: int, hidden: bool) -> None:
        """Синхронизирует скрытие курса с Moodle, если сервер разрешает."""
        ...

    async def search_courses(self, query: str, limit: int = 20) -> list[Course]:
        """Поиск курсов по каталогу Moodle."""
        ...

    async def enrol_course(self, course_id: int, password: str = "") -> None:
        """Самозапись на курс (опционально с кодовым словом)."""
        ...

    async def unenrol_course(self, course_id: int) -> None:
        """Отписка от курса, если сервер Moodle разрешает это через API."""
        ...

    async def list_grades(self) -> list[CourseGrade]:
        """Сводка итоговых оценок по курсам."""
        ...

    async def course_grade_items(self, course_id: int) -> list[GradeItem]:
        """Оцениваемые элементы внутри курса со ссылками на задания/тесты."""
        ...

    async def course_contents(self, course_id: int) -> list[CourseModule]:
        """Разделы и модули курса (только названия, типы и ссылки)."""
        ...

    async def aclose(self) -> None: ...
