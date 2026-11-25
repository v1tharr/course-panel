"""Проверка подписанных данных Telegram Mini App (initData)."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass
from urllib.parse import parse_qsl

from fastapi import Header, HTTPException

from app.config import settings

MAX_AGE_S = 24 * 3600
DEV_USER_ID = 1


@dataclass(frozen=True)
class TgUser:
    id: int
    first_name: str = ""
    username: str = ""
    dev: bool = False


def validate_init_data(init_data: str, bot_token: str, max_age: int = MAX_AGE_S) -> TgUser:
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received = pairs.pop("hash", None)
    if not received:
        raise ValueError("нет hash")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, received):
        raise ValueError("подпись не совпадает")
    try:
        auth_date = int(pairs.get("auth_date", "0"))
    except ValueError as exc:
        raise ValueError("auth_date некорректен") from exc
    if time.time() - auth_date > max_age:
        raise ValueError("данные устарели, откройте приложение заново")
    user = json.loads(pairs.get("user") or "{}")
    if not user.get("id"):
        raise ValueError("нет user.id")
    return TgUser(
        id=int(user["id"]),
        first_name=str(user.get("first_name") or ""),
        username=str(user.get("username") or ""),
    )


async def current_user(
    x_telegram_init_data: str | None = Header(default=None),
) -> TgUser:
    if not x_telegram_init_data:
        if settings.dev_mode:
            return TgUser(id=DEV_USER_ID, first_name="Демо", username="demo", dev=True)
        raise HTTPException(status_code=401, detail="Откройте приложение из Telegram")
    if not settings.bot_token:
        if settings.dev_mode:
            return TgUser(id=DEV_USER_ID, first_name="Демо", username="demo", dev=True)
        raise HTTPException(status_code=500, detail="BOT_TOKEN не настроен")
    try:
        user = validate_init_data(x_telegram_init_data, settings.bot_token)
    except ValueError as exc:
        raise HTTPException(status_code=401, detail=f"Telegram: {exc}") from exc
    if settings.owner_telegram_id is None or user.id != settings.owner_telegram_id:
        # подпись валидна, но это не владелец экземпляра
        raise HTTPException(status_code=403, detail="Этот экземпляр приватный")
    return user
