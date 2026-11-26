"""Точка входа: API, бот и воркер в одном процессе."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import bot, db, notifier, worker
from app.api import router
from app.config import settings

logging.basicConfig(
    level=getattr(logging, settings.log_level, logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
# httpx на INFO печатает полные URL запросов — в них нет токена (он в теле), но не рискуем.
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    for w in settings.warnings:
        log.warning(w)
    if settings.dev_mode:
        log.warning("DEV_MODE включён: подписи Telegram не обязательны. Не используйте в продакшене.")

    await db.init(settings.db_path)
    stop = asyncio.Event()
    tasks: list[asyncio.Task] = [asyncio.create_task(worker.run_forever(stop), name="worker")]
    if settings.bot_enabled:
        worker.set_notifier(bot.notify_failure)
        notifier.set_sender(bot.send_neutral)
        tasks.append(asyncio.create_task(notifier.run_forever(stop), name="notifier"))
        tasks.append(asyncio.create_task(bot.run(stop), name="bot"))
    else:
        log.warning("Бот отключён (нет BOT_TOKEN)")
    try:
        yield
    finally:
        stop.set()
        for t in tasks:
            try:
                await asyncio.wait_for(t, timeout=10)
            except Exception:  # noqa: BLE001
                t.cancel()
        await db.close()


app = FastAPI(title="Course Panel", version="0.1.0", lifespan=lifespan, docs_url="/api/docs" if settings.dev_mode else None, redoc_url=None)
app.include_router(router)

_static = Path(settings.static_dir)
if _static.is_dir() and (_static / "index.html").exists():
    if (_static / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=_static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not found"}, status_code=404)
        candidate = (_static / path).resolve()
        if path and candidate.is_file() and _static.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(_static / "index.html")
else:

    @app.get("/", include_in_schema=False)
    async def no_front():
        return JSONResponse({"detail": "Фронтенд не собран. Запустите `npm run dev` в frontend/ или соберите образ."})
