"""Модели, общие для REST- и mock-клиентов Moodle."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class SiteInfo:
    site_name: str
    user_id: int
    username: str
    fullname: str
    functions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Conversation:
    id: int
    name: str
    last_message: str = ""
    last_time: int = 0
    last_message_id: int = 0
    unread: int = 0
    member_ids: list[int] = field(default_factory=list)
    is_group: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Member:
    """Собеседник в личном диалоге: онлайн и последний вход, если Moodle отдаёт."""

    id: int
    fullname: str = ""
    is_online: bool = False
    show_online_status: bool = False
    last_access: int = 0

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Notification:
    """Уведомление Moodle: оценка, сообщение в курсе, системное событие."""

    id: int
    subject: str = ""
    message: str = ""
    time_created: int = 0
    read: bool = False
    context_url: str = ""
    context_name: str = ""
    component: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

@dataclass
class Message:
    id: int
    conversation_id: int
    sender_id: int
    sender_name: str
    text: str
    time: int
    mine: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Course:
    """Курс Moodle: свой или найденный через поиск."""

    id: int
    fullname: str
    shortname: str = ""
    category: str = ""
    summary: str = ""
    progress: float | None = None
    enrolled: bool = True
    url: str = ""
    hidden: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CourseGrade:
    """Итоговая оценка по курсу."""

    course_id: int
    course_name: str
    grade: str = "-"
    raw_grade: str = ""
    rank: int | None = None
    course_url: str = ""
    grade_url: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class GradeItem:
    """Отдельный оцениваемый элемент внутри курса (задание, тест, итог)."""

    id: int
    name: str
    item_type: str = ""
    module: str = ""
    grade: str = "-"
    grade_max: str = ""
    percentage: str = ""
    feedback: str = ""
    url: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CourseModule:
    """Элемент курса для быстрой навигации по ссылке в Moodle."""

    id: int
    name: str
    modname: str
    section: str = ""
    url: str = ""

    def to_dict(self) -> dict:
        return asdict(self)
