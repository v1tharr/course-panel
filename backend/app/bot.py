"""Telegram-бот (aiogram 3): кнопка Mini App и уведомления о сбоях."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)

from app import db
from app.config import settings
from app.moodle.errors import AuthExpired, MoodleError
from app.service import client_for

log = logging.getLogger("app.bot")

_bot: Bot | None = None


def _open_markup() -> InlineKeyboardMarkup | None:
    if not settings.mini_app_url:
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="Открыть Course Panel", web_app=WebAppInfo(url=settings.mini_app_url))]
        ]
    )


def build_bot() -> Bot:
    session = AiohttpSession(proxy=settings.telegram_proxy) if settings.telegram_proxy else AiohttpSession()
    return Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=None),
    )


def _allowed(user_id: int) -> bool:
    return user_id in settings.allowed_telegram_ids


dp = Dispatcher()


def _help_text() -> str:
    lines = [
        "Course Panel — компактная панель для Moodle прямо в Telegram.",
        "",
        "Что умеет приложение:",
        "• личные сообщения и отложенная отправка;",
        "• лента уведомлений и пуши в чат бота;",
        "• курсы (закрепление, задания, поиск, запись) и оценки.",
        "",
        "Быстрые команды в боте:",
        "/unread — счётчик непрочитанных сообщений и уведомлений",
    ]
    if "grades" not in settings.disabled_modules:
        lines.append("/grades — итоговые оценки по курсам")
    lines.extend([
        "/id — узнать свой Telegram ID",
        "/help — эта справка",
    ])
    return "\n".join(lines)


@dp.message(Command("id"))
async def on_id(message: Message) -> None:
    """Доступно всем: человек может узнать свой ID и передать его владельцу."""
    if message.from_user:
        await message.answer(f"Ваш Telegram ID: {message.from_user.id}")


@dp.message(CommandStart())
async def on_start(message: Message) -> None:
    if not message.from_user or not _allowed(message.from_user.id):
        await message.answer("Этот бот приватный.")
        return
    markup = _open_markup()
    if markup is None:
        await message.answer("MINI_APP_URL не настроен.")
        return
    await message.answer(_help_text(), reply_markup=markup)


@dp.message(Command("help"))
async def on_help(message: Message) -> None:
    if not message.from_user or not _allowed(message.from_user.id):
        await message.answer("Этот бот приватный.")
        return
    await message.answer(_help_text(), reply_markup=_open_markup())


async def format_unread_reply(telegram_id: int) -> str:
    """Краткая сводка непрочитанных без имён и текстов переписки."""
    conn = await db.get_connection(telegram_id)
    if conn is None:
        return "Аккаунт Moodle не подключён. Откройте приложение, чтобы войти."
    if conn["status"] != "active":
        return "Доступ к Moodle истёк. Откройте приложение и войдите заново."
    client = client_for(conn)
    try:
        convs, _ = await client.list_conversations(offset=0, limit=50)
        msg_unread = sum(c.unread for c in convs)
        lines = [
            f"💬 Непрочитанных сообщений: {msg_unread}"
            if msg_unread
            else "💬 Все сообщения прочитаны."
        ]
        if "notifications" not in settings.disabled_modules:
            notifs = await client.list_notifications(limit=30, offset=0)
            hidden = await db.hidden_notification_ids(conn["id"])
            notif_unread = sum(1 for n in notifs if n.id not in hidden and not n.read)
            lines.append(
                f"🔔 Непрочитанных уведомлений: {notif_unread}"
                if notif_unread
                else "🔔 Новых уведомлений нет."
            )
        return "\n".join(lines)
    except AuthExpired:
        await db.set_connection_status(conn["id"], "expired")
        return "Доступ к Moodle истёк. Откройте приложение и войдите заново."
    except MoodleError as exc:
        return f"Не удалось получить данные из Moodle: {exc.message}"
    finally:
        await client.aclose()


async def format_grades_reply(telegram_id: int) -> str:
    """Краткий текстовый список итоговых оценок по курсам."""
    if "grades" in settings.disabled_modules:
        return "Раздел «Оценки» отключён в настройках сервера."
    conn = await db.get_connection(telegram_id)
    if conn is None:
        return "Аккаунт Moodle не подключён. Откройте приложение, чтобы войти."
    if conn["status"] != "active":
        return "Доступ к Moodle истёк. Откройте приложение и войдите заново."
    client = client_for(conn)
    try:
        items = await client.list_grades()
        if not items:
            return "🎓 Оценок пока нет."
        lines = ["🎓 Оценки:"]
        for g in items:
            val = g.grade if g.grade and g.grade != "-" else "—"
            line = f"• {g.course_name} — {val}"
            if sum(len(x) + 1 for x in lines) + len(line) > 3800:
                lines.append("…")
                break
            lines.append(line)
        return "\n".join(lines)
    except AuthExpired:
        await db.set_connection_status(conn["id"], "expired")
        return "Доступ к Moodle истёк. Откройте приложение и войдите заново."
    except MoodleError as exc:
        return f"Не удалось загрузить оценки: {exc.message}"
    finally:
        await client.aclose()


@dp.message(Command("unread"))
async def on_unread(message: Message) -> None:
    if not message.from_user or not _allowed(message.from_user.id):
        await message.answer("Этот бот приватный.")
        return
    text = await format_unread_reply(message.from_user.id)
    await message.answer(text, reply_markup=_open_markup())


@dp.message(Command("grades"))
async def on_grades(message: Message) -> None:
    if not message.from_user or not _allowed(message.from_user.id):
        await message.answer("Этот бот приватный.")
        return
    text = await format_grades_reply(message.from_user.id)
    await message.answer(text, reply_markup=_open_markup())


@dp.message(F.text)
async def on_text(message: Message) -> None:
    if message.from_user and _allowed(message.from_user.id):
        markup = _open_markup()
        await message.answer("Сообщения читаются и пишутся в приложении.", reply_markup=markup)


async def notify_failure(telegram_id: int, sched: dict[str, Any]) -> None:
    """В чат бота уходит только нейтральный факт: без имени собеседника и текста."""
    if _bot is None:
        return
    reasons = {
        "failed_auth": "Доступ к Moodle истёк. Войдите заново и подтвердите отправку.",
        "unknown_result": "Не удалось подтвердить отправку. Проверьте диалог, прежде чем повторять.",
        "failed": "Отправка не удалась.",
    }
    text = "⚠️ Course Panel: отложенная отправка не выполнена.\n" + reasons.get(sched["status"], "Отправка не удалась.")
    await _bot.send_message(telegram_id, text, reply_markup=_open_markup())


async def send_neutral(telegram_id: int, text: str) -> None:
    if _bot is not None:
        await _bot.send_message(telegram_id, text, reply_markup=_open_markup())


async def run(stop: asyncio.Event) -> None:
    global _bot
    _bot = build_bot()
    try:
        try:
            cmds = [
                BotCommand(command="start", description="Открыть Course Panel"),
                BotCommand(command="unread", description="Непрочитанные сообщения и уведомления"),
            ]
            if "grades" not in settings.disabled_modules:
                cmds.append(BotCommand(command="grades", description="Итоговые оценки по курсам"))
            cmds.append(BotCommand(command="help", description="Справка и список команд"))
            cmds.append(BotCommand(command="id", description="Узнать свой Telegram ID"))
            await _bot.set_my_commands(cmds)
        except Exception as exc:  # noqa: BLE001
            log.warning("не удалось задать список команд: %s", type(exc).__name__)
        if settings.mini_app_url:
            try:
                await _bot.set_chat_menu_button(
                    menu_button=MenuButtonWebApp(text="Course Panel", web_app=WebAppInfo(url=settings.mini_app_url))
                )
            except Exception as exc:  # noqa: BLE001
                log.warning("не удалось задать кнопку меню: %s", type(exc).__name__)
        polling = asyncio.create_task(dp.start_polling(_bot, handle_signals=False, close_bot_session=False))
        waiter = asyncio.create_task(stop.wait())
        await asyncio.wait({polling, waiter}, return_when=asyncio.FIRST_COMPLETED)
        if not polling.done():
            await dp.stop_polling()
            await polling
        elif polling.exception():
            log.error("polling завершился с ошибкой: %s", type(polling.exception()).__name__)
        waiter.cancel()
    finally:
        await _bot.session.close()
        _bot = None
