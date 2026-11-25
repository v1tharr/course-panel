"""Клиент мобильных веб-сервисов Moodle (REST)."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.config import settings
from app.moodle.base import MoodleClient, plain_text
from app.moodle.errors import (
    AuthExpired,
    InvalidCredentials,
    MobileApiDisabled,
    MoodleError,
    PermissionDenied,
    ServerUnreachable,
    UnknownResult,
)
from app.moodle.models import Conversation, Message, SiteInfo

log = logging.getLogger("app.moodle.rest")

_AUTH_CODES = {"invalidtoken", "accessexception", "invalidsession", "sitepolicynotagreed", "servicerequireslogin"}
_DISABLED_CODES = {
    "enablewsdescription",
    "webservicesnotenabled",
    "mobileservicesdisabled",
    "servicenotavailable",
    "invalidparameter_exception?",
    "nofunctionsavailable",
}
_PERMISSION_CODES = {"accessexception_permission", "nopermissions", "requiredcapability"}

LOGIN_SERVICE = "moodle_mobile_app"


def _flatten(prefix: str, value: Any, out: list[tuple[str, str]]) -> None:
    """Moodle ждёт form-encoded вложенность вида messages[0][text]."""
    if isinstance(value, dict):
        for k, v in value.items():
            _flatten(f"{prefix}[{k}]", v, out)
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            _flatten(f"{prefix}[{i}]", v, out)
    elif isinstance(value, bool):
        out.append((prefix, "1" if value else "0"))
    elif value is None:
        out.append((prefix, ""))
    else:
        out.append((prefix, str(value)))


def _map_error(code: str, message: str) -> MoodleError:
    code_l = (code or "").lower()
    if code_l in _AUTH_CODES or "invalidtoken" in code_l or "accessexception" in code_l:
        return AuthExpired(message or None)
    if code_l in _DISABLED_CODES or "webservice" in code_l or "mobileservice" in code_l:
        return MobileApiDisabled(message or None)
    if code_l in _PERMISSION_CODES or "nopermission" in code_l or "capability" in code_l:
        return PermissionDenied(message or None)
    return MoodleError(message or None, code=code or "moodle_error")


class MoodleRestClient(MoodleClient):
    def __init__(
        self,
        base_url: str,
        token: str,
        *,
        timeout: float | None = None,
        user_id: int = 0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.user_id = user_id
        self._timeout = timeout or settings.moodle_timeout_s
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self._timeout),
            verify=settings.verify_tls or settings.dev_mode,
            headers={"User-Agent": "CoursePanel/0.1 (self-hosted client)"},
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    # --- транспорт -------------------------------------------------------

    async def _call(self, function: str, *, ambiguous: bool = False, **args: Any) -> Any:
        payload: list[tuple[str, str]] = [
            ("wstoken", self.token),
            ("moodlewsrestformat", "json"),
            ("wsfunction", function),
        ]
        for key, value in args.items():
            _flatten(key, value, payload)

        url = f"{self.base_url}/webservice/rest/server.php"
        try:
            resp = await self._client.post(url, data=dict(payload))
        except httpx.TimeoutException as exc:
            if ambiguous:
                raise UnknownResult() from exc
            raise ServerUnreachable("Moodle не ответил вовремя") from exc
        except httpx.HTTPError as exc:
            if ambiguous:
                raise UnknownResult() from exc
            raise ServerUnreachable(str(exc)[:200]) from exc

        if resp.status_code >= 500:
            if ambiguous:
                raise UnknownResult(f"Moodle ответил HTTP {resp.status_code}")
            raise ServerUnreachable(f"Moodle ответил HTTP {resp.status_code}")
        if resp.status_code >= 400:
            raise ServerUnreachable(f"Moodle ответил HTTP {resp.status_code}")

        try:
            data = resp.json()
        except ValueError as exc:
            # HTML вместо JSON обычно означает страницу входа или WAF.
            raise MobileApiDisabled("Ответ Moodle не является JSON — вероятно, отключён мобильный сервис") from exc

        if isinstance(data, dict) and data.get("exception"):
            raise _map_error(str(data.get("errorcode") or ""), str(data.get("message") or ""))
        if isinstance(data, dict) and data.get("error"):
            raise _map_error(str(data.get("errorcode") or ""), str(data.get("error") or ""))
        return data

    # --- авторизация -----------------------------------------------------

    @staticmethod
    async def fetch_token(base_url: str, username: str, password: str) -> str:
        base = base_url.rstrip("/")
        url = f"{base}/login/token.php"
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(settings.moodle_timeout_s),
                verify=settings.verify_tls or settings.dev_mode,
            ) as client:
                resp = await client.post(
                    url,
                    data={
                        "username": username,
                        "password": password,
                        "service": LOGIN_SERVICE,
                    },
                )
        except httpx.HTTPError as exc:
            raise ServerUnreachable(str(exc)[:200]) from exc

        if resp.status_code >= 500:
            raise ServerUnreachable(f"Moodle ответил HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError as exc:
            raise MobileApiDisabled(
                "Moodle вернул не JSON на /login/token.php — мобильный сервис отключён"
            ) from exc

        token = data.get("token")
        if token:
            return str(token)

        code = str(data.get("errorcode") or "")
        message = str(data.get("error") or "")
        if code == "invalidlogin":
            raise InvalidCredentials()
        if "disable" in code.lower() or "wsdescription" in code.lower():
            raise MobileApiDisabled(message or None)
        raise _map_error(code, message)

    # --- данные ----------------------------------------------------------

    async def site_info(self) -> SiteInfo:
        data = await self._call("core_webservice_get_site_info")
        functions = [str(f.get("name")) for f in (data.get("functions") or []) if f.get("name")]
        self.user_id = int(data.get("userid") or 0)
        return SiteInfo(
            site_name=str(data.get("sitename") or ""),
            user_id=self.user_id,
            username=str(data.get("username") or ""),
            fullname=str(data.get("fullname") or ""),
            functions=functions,
        )

    async def list_conversations(
        self, offset: int = 0, limit: int = 30
    ) -> tuple[list[Conversation], bool]:
        if not self.user_id:
            await self.site_info()
        data = await self._call(
            "core_message_get_conversations",
            userid=self.user_id,
            limitfrom=offset,
            limitnum=limit + 1,
            type="conversations",
        )
        raw = data.get("conversations") or []
        has_more = len(raw) > limit
        raw = raw[:limit]

        out: list[Conversation] = []
        for item in raw:
            messages = item.get("messages") or []
            last = messages[-1] if messages else {}
            members = [int(m.get("id") or 0) for m in (item.get("members") or [])]
            out.append(
                Conversation(
                    id=int(item.get("id") or 0),
                    name=str(item.get("name") or "Диалог"),
                    last_message=plain_text(last.get("text")) or "",
                    last_time=int(last.get("timecreated") or 0),
                    unread=int(item.get("unreadcount") or 0),
                    member_ids=[m for m in members if m],
                    is_group=bool(item.get("ismultiple") or int(item.get("membercount") or 0) > 2),
                )
            )
        return out, has_more

    async def _legacy_messages(self, conversation_id: int, limit: int, offset: int) -> dict:
        """Фолбэк для Moodle < 4.3: диалог как пара useridto/useridfrom."""
        if not self.user_id:
            await self.site_info()
        members: list[int] = []
        try:
            info = await self._call(
                "core_message_get_conversation_members", conversationid=conversation_id
            )
            members = [int(m.get("id") or 0) for m in (info.get("members") or [])]
        except MoodleError:
            members = []
        other = next((m for m in members if m and m != self.user_id), 0)
        if not other:
            raise MoodleError("Не удалось определить собеседника в диалоге")
        return await self._call(
            "core_message_get_messages",
            useridto=self.user_id,
            useridfrom=other,
            limitfrom=offset,
            limitnum=limit + 1,
            newestfirst=True,
        )

    async def get_messages(
        self, conversation_id: int, limit: int = 30, offset: int = 0
    ) -> tuple[list[Message], bool]:
        if not self.user_id:
            await self.site_info()
        try:
            data = await self._call(
                "core_message_get_conversation_messages",
                currentuserid=self.user_id,
                conversationid=conversation_id,
                limitfrom=offset,
                limitnum=limit + 1,
                newestfirst=True,
            )
        except (PermissionDenied, MoodleError) as exc:
            if isinstance(exc, AuthExpired | MobileApiDisabled):
                raise
            log.info("conversation_messages недоступен (%s), пробую legacy", exc)
            data = await self._legacy_messages(conversation_id, limit, offset)

        raw = data.get("messages") or []
        has_more = len(raw) > limit
        raw = raw[:limit]
        out: list[Message] = []
        for item in raw:
            sender = int(item.get("useridfrom") or 0)
            userfrom = item.get("userfrom") or {}
            out.append(
                Message(
                    id=int(item.get("id") or 0),
                    conversation_id=conversation_id,
                    sender_id=sender,
                    sender_name=str(
                        userfrom.get("fullname")
                        or ("Вы" if sender == self.user_id else "Собеседник")
                    ),
                    text=plain_text(item.get("text")),
                    time=int(item.get("timecreated") or 0),
                    mine=sender == self.user_id,
                )
            )
        out.reverse()  # newestfirst=True → к старым в начале
        return out, has_more

    async def send_message(self, conversation_id: int, text: str) -> int:
        try:
            data = await self._call(
                "core_message_send_messages_to_conversation",
                ambiguous=True,
                conversationid=conversation_id,
                messages=[{"text": text, "textformat": 1}],
            )
            ids = data.get("messages") if isinstance(data, dict) else data
            if isinstance(ids, list) and ids:
                first = ids[0]
                return int(first.get("id") if isinstance(first, dict) else first) or 0
            return 0
        except (PermissionDenied, MoodleError) as exc:
            if isinstance(exc, AuthExpired | MobileApiDisabled | UnknownResult):
                raise
            if not isinstance(exc, PermissionDenied):
                raise
            # Старые сборки: отправка через core_message_send_instant_messages
            other = await self._other_member(conversation_id)
            data = await self._call(
                "core_message_send_instant_messages",
                ambiguous=True,
                messages=[{"touserid": other, "text": text, "textformat": 1}],
            )
            if isinstance(data, list) and data:
                return int(data[0].get("msgid") or 0)
            return 0

    async def _other_member(self, conversation_id: int) -> int:
        if not self.user_id:
            await self.site_info()
        data = await self._call(
            "core_message_get_conversation_members", conversationid=conversation_id
        )
        for member in data.get("members") or []:
            mid = int(member.get("id") or 0)
            if mid and mid != self.user_id:
                return mid
        raise MoodleError("Не удалось определить получателя")
