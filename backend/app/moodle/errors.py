"""Ошибки клиента Moodle, приведённые к понятным состояниям интерфейса."""

from __future__ import annotations


class MoodleError(Exception):
    code = "moodle_error"
    message = "Ошибка Moodle"

    def __init__(self, message: str | None = None, *, code: str | None = None) -> None:
        self.message = message or self.message
        if code:
            self.code = code
        super().__init__(self.message)

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


class InvalidCredentials(MoodleError):
    code = "invalid_credentials"
    message = "Неверный логин или пароль"


class AuthExpired(MoodleError):
    code = "auth_expired"
    message = "Доступ к Moodle истёк, нужно войти заново"


class MobileApiDisabled(MoodleError):
    code = "mobile_api_disabled"
    message = "Мобильный API Moodle отключён администратором вуза"


class ServerUnreachable(MoodleError):
    code = "server_unreachable"
    message = "Сервер Moodle недоступен"


class NotAllowed(MoodleError):
    code = "not_allowed"
    message = "Этот адрес Moodle не разрешён на этом экземпляре"


class PermissionDenied(MoodleError):
    code = "permission_denied"
    message = "Студенческой роли запрещён этот вызов в Moodle"


class UnknownResult(MoodleError):
    """Тайм-аут или обрыв: неизвестно, дошло ли сообщение."""

    code = "unknown_result"
    message = "Не удалось подтвердить отправку. Проверьте диалог."
