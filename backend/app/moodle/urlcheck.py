"""Проверка и нормализация адреса Moodle (защита от SSRF)."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit, urlunsplit

from app.config import settings
from app.moodle.errors import NotAllowed


def normalize_base_url(raw: str) -> str:
    raw = (raw or "").strip()
    if not raw:
        raise NotAllowed("Укажите адрес Moodle")
    if "://" not in raw:
        raw = "https://" + raw
    parts = urlsplit(raw)
    if parts.scheme not in {"https", "http"} or not parts.hostname:
        raise NotAllowed("Некорректный адрес Moodle")
    if parts.scheme == "http" and not settings.dev_mode:
        raise NotAllowed("Нужен HTTPS-адрес Moodle")
    if parts.username or parts.password:
        raise NotAllowed("Адрес не должен содержать логин и пароль")
    path = parts.path.rstrip("/")
    for tail in ("/login/index.php", "/login", "/my", "/index.php"):
        if path.endswith(tail):
            path = path[: -len(tail)]
    return urlunsplit((parts.scheme, parts.netloc.lower(), path, "", ""))


def _is_private(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False  # недоступность покажет сам запрос
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return True
    return False


def check_allowed(url: str) -> str:
    """Возвращает нормализованный адрес или бросает NotAllowed."""
    base = normalize_base_url(url)
    host = (urlsplit(base).hostname or "").lower()
    allowed = settings.allowed_moodle_hosts
    if allowed:
        if host not in allowed:
            raise NotAllowed()
        return base  # владелец явно разрешил хост
    if settings.dev_mode:
        return base
    raise NotAllowed(
        "На этом экземпляре не задан ALLOWED_MOODLE_HOSTS — подключение к Moodle запрещено"
    )
