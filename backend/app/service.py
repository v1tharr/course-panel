"""Фабрика клиента Moodle для подключения. Единая точка для API и воркера."""

from __future__ import annotations

from typing import Any

from app import db
from app.config import settings
from app.crypto import TokenBox
from app.moodle.base import MoodleClient
from app.moodle.mock import MockMoodleClient
from app.moodle.rest import MoodleRestClient

box = TokenBox(settings.encryption_key)

MOCK_PREFIX = "mock://"


def is_mock(base_url: str) -> bool:
    return base_url.startswith(MOCK_PREFIX)


def client_for(conn: dict[str, Any]) -> MoodleClient:
    if is_mock(conn["base_url"]):
        if not settings.dev_mode:
            raise RuntimeError("Демо-подключение запрещено вне DEV_MODE")
        return MockMoodleClient(key=f"tg{conn['telegram_id']}")
    token = box.decrypt(conn["token_enc"])
    return MoodleRestClient(conn["base_url"], token, user_id=conn["moodle_user_id"])


async def connection_or_none(telegram_id: int) -> dict[str, Any] | None:
    return await db.get_connection(telegram_id)
