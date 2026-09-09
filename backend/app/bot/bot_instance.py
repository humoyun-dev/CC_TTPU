"""Aiogram 3.x bot kirish nuqtasi.

Ishga tushirish: ``python -m app.bot.bot_instance``
Vazifasi: OTP bog'lash, push-xabarnomalar, TWA tugmasi, 24/7 AI chat.
TODO: handlerlar (handlers/) va middleware (middlewares/) to'ldiriladi.
"""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher

from app.core.config import settings

logging.basicConfig(level=logging.INFO)
dp = Dispatcher()


async def main() -> None:
    bot = Bot(token=settings.TELEGRAM_BOT_TOKEN)
    # dp.include_router(...)  # TODO: handlers
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
