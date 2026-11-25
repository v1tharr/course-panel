"""Конфигурация приложения. Читается из окружения один раз при старте."""

from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("app.config")


def _bool(raw: str | None, default: bool = False) -> bool:
    if raw is None or str(raw).strip() == "":
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on", "y"}


def _host_list(raw: str | None) -> tuple[str, ...]:
    out: list[str] = []
    for part in (raw or "").replace(";", ",").split(","):
        part = part.strip().lower()
        if not part:
            continue
        if "//" in part:
            part = part.split("//", 1)[1]
        part = part.split("/", 1)[0].split(":", 1)[0]
        if part:
            out.append(part)
    return tuple(out)


def _float(raw: str | None, default: float) -> float:
    try:
        return float(str(raw).strip())
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    dev_mode: bool
    bot_token: str
    mini_app_url: str
    encryption_key: str
    db_path: Path
    static_dir: Path
    owner_telegram_id: int | None
    allowed_moodle_hosts: tuple[str, ...]
    telegram_proxy: str | None
    worker_interval_s: float
    moodle_timeout_s: float
    verify_tls: bool
    log_level: str
    warnings: tuple[str, ...] = field(default_factory=tuple)

    @property
    def bot_enabled(self) -> bool:
        return bool(self.bot_token)

    @classmethod
    def load(cls) -> "Settings":
        warn: list[str] = []

        dev_mode = _bool(os.getenv("DEV_MODE"), default=False)
        bot_token = (os.getenv("BOT_TOKEN") or "").strip()
        mini_app_url = (os.getenv("MINI_APP_URL") or "").strip()

        enc = (os.getenv("ENCRYPTION_KEY") or "").strip()
        if not enc:
            if dev_mode:
                enc = secrets.token_urlsafe(32)
                warn.append(
                    "ENCRYPTION_KEY не задан: сгенерирован временный ключ, "
                    "сохранённые токены не переживут перезапуск."
                )
            else:
                raise RuntimeError(
                    "ENCRYPTION_KEY обязателен в продакшене. "
                    "Сгенерируйте: python -c \"import secrets;print(secrets.token_urlsafe(32))\""
                )

        if dev_mode and not bot_token:
            warn.append(
                "BOT_TOKEN не задан: бот выключен, Mini App работает в браузере "
                "от имени тестового пользователя."
            )
        if not dev_mode and not bot_token:
            raise RuntimeError("BOT_TOKEN обязателен вне DEV_MODE")
        if not dev_mode and not mini_app_url:
            raise RuntimeError("MINI_APP_URL обязателен вне DEV_MODE (https-адрес Mini App)")

        owner_raw = (os.getenv("OWNER_TELEGRAM_ID") or "").strip()
        if owner_raw and not owner_raw.lstrip("-").isdigit():
            raise RuntimeError("OWNER_TELEGRAM_ID должен быть числом (ваш Telegram ID)")
        owner = int(owner_raw) if owner_raw else None
        if owner is None and not dev_mode:
            raise RuntimeError(
                "OWNER_TELEGRAM_ID обязателен: одна установка обслуживает один Telegram ID. "
                "Свой ID можно узнать у @userinfobot."
            )
        if not _host_list(os.getenv("ALLOWED_MOODLE_HOSTS")) and not dev_mode:
            warn.append("ALLOWED_MOODLE_HOSTS пуст: подключение к Moodle будет запрещено.")

        proxy = (os.getenv("TELEGRAM_PROXY") or "").strip() or None

        return cls(
            dev_mode=dev_mode,
            bot_token=bot_token,
            mini_app_url=mini_app_url,
            encryption_key=enc,
            db_path=Path(os.getenv("DB_PATH") or "./data/app.db"),
            static_dir=Path(os.getenv("STATIC_DIR") or "./static"),
            owner_telegram_id=owner,
            allowed_moodle_hosts=_host_list(os.getenv("ALLOWED_MOODLE_HOSTS")),
            telegram_proxy=proxy,
            worker_interval_s=_float(os.getenv("WORKER_INTERVAL_S"), 5.0),
            moodle_timeout_s=_float(os.getenv("MOODLE_TIMEOUT_S"), 20.0),
            verify_tls=_bool(os.getenv("MOODLE_VERIFY_TLS"), default=True),
            log_level=(os.getenv("LOG_LEVEL") or "INFO").upper(),
            warnings=tuple(warn),
        )


settings = Settings.load()
