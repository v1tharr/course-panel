"""Демо-клиент Moodle для браузера: реальный HTTP не используется."""

from __future__ import annotations

import asyncio
import itertools
import random
import time

from app.moodle.base import MoodleClient
from app.moodle.errors import AuthExpired, MoodleError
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

_SEED = [
    ("Анна Петрова", "Преподаватель", [
        "Добрый день! Курсовая работа загружена, посмотрите, пожалуйста, введение.",
        "Да, увидела. Вернусь с комментариями завтра до обеда.",
        "Спасибо!",
    ]),
    ("Куратор группы", "Куратор", [
        "Напоминаю: пересдача по философии в четверг в 12:00, ауд. 305.",
        "Понял, спасибо!",
    ]),
    ("Дмитрий Соколов", "Одногруппник", [
        "Скинь, пожалуйста, конспект по базам данных за прошлую пару",
        "Сейчас поищу в тетради",
        "Выручил, спасибо 🙏",
    ]),
    ("Деканат факультета", "Деканат", [
        "Ваша справка готова, можно забрать на кафедре.",
    ]),
    ("Методист кафедры", "Методист", [
        "Тест по модулю 2 открыт до воскресенья.",
        "Поняла, спасибо за напоминание.",
    ]),
]

# Демо-справочник для поиска новых собеседников: имитирует ответ Moodle.
_DIRECTORY = [
    "Анна Петрова",
    "Куратор группы",
    "Дмитрий Соколов",
    "Деканат факультета",
    "Методист кафедры",
    "Иван Кузнецов",
    "Мария Лебедева",
    "Сергей Волков",
    "Ольга Никитина",
    "Павел Морозов",
    "Екатерина Смирнова",
    "Артём Фёдоров",
    "Юлия Соколова",
    "Никита Егоров",
    "Алина Киселёва",
]


class MockMoodleClient(MoodleClient):
    """Состояние живёт в процессе: переписка и отправка ведут себя реалистично."""

    _store: dict[str, "MockMoodleClient"] = {}

    def __init__(self, key: str = "demo") -> None:
        self.key = key
        if key not in self._store:
            self._seed()
            self._store[key] = self
        else:
            self.__dict__.update(self._store[key].__dict__)

    def _seed(self) -> None:
        self.chat: dict[int, list[Message]] = {}
        self.conv: dict[int, Conversation] = {}
        clock = int(time.time())
        msg_id = itertools.count(1)
        for conv_index, (name, _hint, lines) in enumerate(_SEED, start=1):
            self.conv[conv_index] = Conversation(
                id=conv_index,
                name=name,
                unread=2 if conv_index == 1 else (1 if conv_index == 3 else 0),
                member_ids=[1000 + conv_index],
            )
            messages: list[Message] = []
            for line_index, line in enumerate(lines):
                mine = line_index % 2 == 1
                messages.append(
                    Message(
                        id=next(msg_id),
                        conversation_id=conv_index,
                        sender_id=0 if mine else 1000 + conv_index,
                        sender_name="Вы" if mine else name,
                        text=line,
                        time=clock - (len(lines) - line_index) * 3600 - conv_index * 600,
                        mine=mine,
                    )
                )
            self.chat[conv_index] = messages
            last = messages[-1]
            self.conv[conv_index].last_message = last.text
            self.conv[conv_index].last_time = last.time
            self.conv[conv_index].last_message_id = last.id

        self.notifs: list[Notification] = [
            Notification(
                id=1,
                subject="Оценка за задание",
                message="Задание «Курсовая работа» оценено: 85 из 100.",
                time_created=clock - 1800,
                read=False,
                context_name="Базы данных",
                component="mod_assign",
            ),
            Notification(
                id=2,
                subject="Новое сообщение в курсе",
                message="Преподаватель ответил в форуме «Вопросы по лабораторным».",
                time_created=clock - 7200,
                read=False,
                context_name="Введение в Python",
                component="mod_forum",
            ),
            Notification(
                id=3,
                subject="Курс доступен",
                message="Открыта запись на курс «Генерирующие системы».",
                time_created=clock - 86400,
                read=True,
                context_name="Генерирующие системы",
                component="core_course",
            ),
            Notification(
                id=4,
                subject="Задание проверено",
                message="Комментарий к работе: «Хорошо, но не хватает выводов».",
                time_created=clock - 3 * 86400,
                read=True,
                context_name="Аппаратное терпение",
                component="mod_assign",
            ),
        ]

        demo_base = "https://moodle.example.edu"
        self.courses: dict[int, Course] = {
            101: Course(
                id=101,
                fullname="Базы данных и SQL",
                shortname="DB-2026",
                category="Информатика",
                summary="Реляционные базы данных, проектирование схем и оптимизация запросов.",
                progress=72.0,
                enrolled=True,
                url=f"{demo_base}/course/view.php?id=101",
            ),
            102: Course(
                id=102,
                fullname="Введение в Python",
                shortname="PY-101",
                category="Программирование",
                summary="Основы языка Python, структуры данных и работа с API.",
                progress=90.0,
                enrolled=True,
                url=f"{demo_base}/course/view.php?id=102",
            ),
            103: Course(
                id=103,
                fullname="Философия науки",
                shortname="PHIL-204",
                category="Гуманитарные дисциплины",
                summary="История и методология научного познания.",
                progress=45.0,
                enrolled=True,
                url=f"{demo_base}/course/view.php?id=103",
            ),
            104: Course(
                id=104,
                fullname="Веб-разработка на TypeScript",
                shortname="WEB-TS",
                category="Программирование",
                summary="Современный фронтенд на React и TypeScript.",
                progress=None,
                enrolled=False,
                url=f"{demo_base}/course/view.php?id=104",
            ),
            105: Course(
                id=105,
                fullname="Машинное обучение (закрытый)",
                shortname="ML-301",
                category="Информатика",
                summary="Курс с записью по кодовому слову (демо-ключ: 2026).",
                progress=None,
                enrolled=False,
                url=f"{demo_base}/course/view.php?id=105",
            ),
        }
        self._course_keys: dict[int, str] = {105: "2026"}
        self.grades: dict[int, tuple[str, str, int | None]] = {
            101: ("85,00", "85.0", 4),
            102: ("94,50", "94.5", 1),
            103: ("-", "", None),
        }

    def _persist(self) -> None:
        MockMoodleClient._store[self.key] = self

    async def aclose(self) -> None:  # noqa: D102
        self._persist()

    async def site_info(self) -> SiteInfo:  # noqa: D102
        await asyncio.sleep(0.05)
        return SiteInfo(
            site_name="Демо-университет",
            user_id=1,
            username="demo",
            fullname="Демо Студент",
            functions=[
                "core_message_get_conversations",
                "core_message_get_conversation_messages",
                "core_message_send_messages_to_conversation",
            ],
        )

    async def list_conversations(
        self, offset: int = 0, limit: int = 30
    ) -> tuple[list[Conversation], bool]:  # noqa: D102
        await asyncio.sleep(0.12)
        items = sorted(self.conv.values(), key=lambda c: c.last_time, reverse=True)
        page = items[offset : offset + limit]
        return [Conversation(**vars(c)) for c in page], offset + limit < len(items)

    async def get_messages(
        self, conversation_id: int, limit: int = 30, offset: int = 0
    ) -> tuple[list[Message], bool]:  # noqa: D102
        await asyncio.sleep(0.1)
        if conversation_id not in self.chat:
            raise AuthExpired("Диалог не найден")
        messages = self.chat[conversation_id]
        end = len(messages) - offset
        start = max(0, end - limit)
        page = messages[start:end] if end > 0 else []
        self.conv[conversation_id].unread = 0
        self._persist()
        return [Message(**vars(m)) for m in page], start > 0

    async def send_message(self, conversation_id: int, text: str) -> int:  # noqa: D102
        await asyncio.sleep(random.uniform(0.1, 0.35))
        messages = self.chat.setdefault(conversation_id, [])
        new_id = (messages[-1].id + 1) if messages else 1
        message = Message(
            id=new_id,
            conversation_id=conversation_id,
            sender_id=0,
            sender_name="Вы",
            text=text,
            time=int(time.time()),
            mine=True,
        )
        messages.append(message)
        conv = self.conv.get(conversation_id)
        if conv:
            conv.last_message = text
            conv.last_time = message.time
            conv.last_message_id = new_id
        self._persist()

        # Имитация ответа собеседника через минуту-две реального времени не нужна:
        # для проверки планировщика достаточно сохранённого сообщения.
        return new_id

    async def mark_conversation_read(self, conversation_id: int) -> None:  # noqa: D102
        conv = self.conv.get(conversation_id)
        if conv:
            conv.unread = 0
            self._persist()

    async def member_info(self, conversation_id: int) -> Member | None:  # noqa: D102
        await asyncio.sleep(0.05)
        conv = self.conv.get(conversation_id)
        if conv is None:
            return None
        member_id = conv.member_ids[0] if conv.member_ids else 0
        return Member(
            id=member_id,
            fullname=conv.name,
            is_online=conversation_id % 2 == 1,
            show_online_status=True,
            last_access=int(time.time()) - 5400,
        )

    async def search_contacts(self, query: str, limit: int = 20) -> list[Member]:  # noqa: D102
        await asyncio.sleep(0.1)
        needle = (query or "").strip().lower()
        if len(needle) < 2:
            return []
        clock = int(time.time())
        found: list[Member] = []
        for index, fullname in enumerate(_DIRECTORY, start=1):
            if needle not in fullname.lower():
                continue
            found.append(
                Member(
                    id=2000 + index,
                    fullname=fullname,
                    is_online=index % 3 == 0,
                    show_online_status=True,
                    last_access=clock - index * 1800,
                )
            )
            if len(found) >= limit:
                break
        return found

    async def list_notifications(self, limit: int = 30, offset: int = 0) -> list[Notification]:  # noqa: D102
        await asyncio.sleep(0.08)
        items = sorted(self.notifs, key=lambda n: n.time_created, reverse=True)
        return [Notification(**vars(n)) for n in items[offset : offset + limit]]

    async def mark_notification_read(self, notification_id: int) -> None:  # noqa: D102
        for item in self.notifs:
            if item.id == notification_id:
                item.read = True
        self._persist()

    async def mark_all_notifications_read(self) -> None:  # noqa: D102
        for item in self.notifs:
            item.read = True
        self._persist()

    async def list_courses(self) -> list[Course]:  # noqa: D102
        await asyncio.sleep(0.06)
        return [Course(**vars(c)) for c in self.courses.values() if c.enrolled]

    async def set_course_hidden(self, course_id: int, hidden: bool) -> None:  # noqa: D102
        course = self.courses.get(course_id)
        if course:
            course.hidden = hidden
            self._persist()

    async def search_courses(self, query: str, limit: int = 20) -> list[Course]:  # noqa: D102
        await asyncio.sleep(0.06)
        needle = (query or "").strip().lower()
        if len(needle) < 2:
            return []
        found = [
            Course(**vars(c))
            for c in self.courses.values()
            if needle in c.fullname.lower()
            or needle in c.shortname.lower()
            or needle in c.category.lower()
        ]
        return found[:limit]

    async def enrol_course(self, course_id: int, password: str = "") -> None:  # noqa: D102
        await asyncio.sleep(0.06)
        course = self.courses.get(course_id)
        if course is None:
            raise MoodleError("Курс не найден", code="enrol_failed")
        required_key = self._course_keys.get(course_id)
        if required_key and password.strip() != required_key:
            raise MoodleError("Для записи на курс требуется кодовое слово", code="enrol_key_required")
        course.enrolled = True
        if course.progress is None:
            course.progress = 0.0
        self.grades.setdefault(course_id, ("-", "", None))
        self._persist()

    async def unenrol_course(self, course_id: int) -> None:  # noqa: D102
        await asyncio.sleep(0.06)
        course = self.courses.get(course_id)
        if course is None or not course.enrolled:
            raise MoodleError("Вы не записаны на этот курс", code="unenrol_failed")
        course.enrolled = False
        self._persist()

    async def list_grades(self) -> list[CourseGrade]:  # noqa: D102
        await asyncio.sleep(0.06)
        out: list[CourseGrade] = []
        for cid, course in self.courses.items():
            if not course.enrolled:
                continue
            grade, raw, rank = self.grades.get(cid, ("-", "", None))
            grade_url = course.url.replace("/course/view.php", "/grade/report/user/index.php")
            out.append(
                CourseGrade(
                    course_id=cid,
                    course_name=course.fullname,
                    grade=grade,
                    raw_grade=raw,
                    rank=rank,
                    course_url=course.url,
                    grade_url=grade_url,
                )
            )
        return out

    async def course_grade_items(self, course_id: int) -> list[GradeItem]:  # noqa: D102
        await asyncio.sleep(0.05)
        demo_base = "https://moodle.example.edu"
        if course_id == 101:
            return [
                GradeItem(
                    id=1,
                    name="Лабораторная работа №1: ER-модель",
                    item_type="mod",
                    module="assign",
                    grade="18,00",
                    grade_max="20",
                    percentage="90,00 %",
                    feedback="Хорошая схема, аккуратные связи.",
                    url=f"{demo_base}/mod/assign/view.php?id=5001",
                ),
                GradeItem(
                    id=2,
                    name="Тест по нормализации БД",
                    item_type="mod",
                    module="quiz",
                    grade="27,00",
                    grade_max="30",
                    percentage="90,00 %",
                    url=f"{demo_base}/mod/quiz/view.php?id=5002",
                ),
                GradeItem(
                    id=3,
                    name="Курсовая работа",
                    item_type="mod",
                    module="assign",
                    grade="40,00",
                    grade_max="50",
                    percentage="80,00 %",
                    feedback="Не хватает выводов в заключении.",
                    url=f"{demo_base}/mod/assign/view.php?id=5003",
                ),
                GradeItem(
                    id=4,
                    name="Итого по курсу",
                    item_type="course",
                    grade="85,00",
                    grade_max="100",
                    percentage="85,00 %",
                ),
            ]
        return [
            GradeItem(
                id=10,
                name="Итоговый тест",
                item_type="mod",
                module="quiz",
                grade="-",
                grade_max="100",
                url=f"{demo_base}/mod/quiz/view.php?id={course_id * 10 + 1}",
            ),
            GradeItem(
                id=11,
                name="Итого по курсу",
                item_type="course",
                grade=self.grades.get(course_id, ("-", "", None))[0],
                grade_max="100",
            ),
        ]

    async def course_contents(self, course_id: int) -> list[CourseModule]:  # noqa: D102
        await asyncio.sleep(0.05)
        demo_base = "https://moodle.example.edu"
        return [
            CourseModule(
                id=course_id * 100 + 1,
                name="Лабораторная работа №1",
                modname="assign",
                section="Раздел 1. Введение",
                url=f"{demo_base}/mod/assign/view.php?id={course_id * 100 + 1}",
            ),
            CourseModule(
                id=course_id * 100 + 2,
                name="Конспект лекций (PDF)",
                modname="resource",
                section="Раздел 1. Введение",
                url=f"{demo_base}/mod/resource/view.php?id={course_id * 100 + 2}",
            ),
            CourseModule(
                id=course_id * 100 + 3,
                name="Тест по модулю 1",
                modname="quiz",
                section="Раздел 2. Практика",
                url=f"{demo_base}/mod/quiz/view.php?id={course_id * 100 + 3}",
            ),
            CourseModule(
                id=course_id * 100 + 4,
                name="Отчёт по проекту",
                modname="assign",
                section="Раздел 2. Практика",
                url=f"{demo_base}/mod/assign/view.php?id={course_id * 100 + 4}",
            ),
        ]

    async def send_to_user(self, user_id: int, text: str) -> int:  # noqa: D102
        await asyncio.sleep(random.uniform(0.1, 0.3))
        conv_id: int | None = None
        for conv in self.conv.values():
            if user_id in conv.member_ids and not conv.is_group:
                conv_id = conv.id
                break
        if conv_id is None:
            index = user_id - 2000
            name = _DIRECTORY[index] if 0 <= index < len(_DIRECTORY) else "Новый собеседник"
            conv_id = (max(self.conv) + 1) if self.conv else 1
            self.conv[conv_id] = Conversation(id=conv_id, name=name, member_ids=[user_id])
            self.chat[conv_id] = []
        message_id = await self.send_message(conv_id, text)
        self._persist()
        return message_id
