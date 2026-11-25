"""Шифрование токенов Moodle. Пароли не хранятся никогда."""

from __future__ import annotations

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


def _normalize_key(raw: str) -> bytes:
    """Принимает готовый Fernet-ключ либо произвольную строку.

    Произвольная строка растягивается sha256 до валидного ключа, чтобы
    в .env можно было положить обычный random-секрет.
    """
    raw = raw.strip()
    try:
        if len(base64.urlsafe_b64decode(raw.encode())) == 32:
            Fernet(raw.encode())
            return raw.encode()
    except Exception:  # noqa: BLE001 - любой сбой означает "не Fernet-ключ"
        pass
    digest = hashlib.sha256(raw.encode()).digest()
    return base64.urlsafe_b64encode(digest)


class TokenBox:
    def __init__(self, key: str) -> None:
        self._fernet = Fernet(_normalize_key(key))

    def encrypt(self, value: str) -> str:
        return self._fernet.encrypt(value.encode()).decode()

    def decrypt(self, blob: str) -> str:
        try:
            return self._fernet.decrypt(blob.encode()).decode()
        except InvalidToken as exc:
            raise ValueError("Не удалось расшифровать токен: неверный ENCRYPTION_KEY") from exc
