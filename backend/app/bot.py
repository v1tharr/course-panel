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
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)

from app.config import settings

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
    await message.answer("Course Panel. Нажмите кнопку, чтобы открыть.", reply_markup=markup)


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
