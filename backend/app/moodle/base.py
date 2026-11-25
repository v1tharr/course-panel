"""Интерфейс клиента Moodle.

Интерфейс Mini App и планировщик работают только через эти методы, поэтому
mock-реализация подменяется без правок в остальном коде.
"""

from __future__ import annotations

import re
from typing import Protocol, runtime_checkable

from app.moodle.models import Conversation, Message, SiteInfo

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

    async def aclose(self) -> None: ...
