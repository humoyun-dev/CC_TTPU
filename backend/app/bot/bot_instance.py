"""Aiogram 3.x bot kirish nuqtasi.

Ishga tushirish: ``python -m app.bot.bot_instance``
Vazifasi: OTP bog'lash, vakansiya/ariza/hujjat amallari, hujjat yuklash,
24/7 AI karyera maslahati, til tanlash. Push-bildirishnomalar backend
`core/notifications` orqali (Bot API'ga to'g'ridan).
"""
from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode

from app.bot.handlers import actions, auth
from app.core.config import settings

logging.basicConfig(level=logging.INFO)


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher()
    dp.include_router(auth.router)
    dp.include_router(actions.router)
    return dp


async def main() -> None:
    # parse_mode SHART: handlerlar <b>…</b> yuboradi, aiogram 3.7+ da standart
    # parse_mode YO'Q — teglar foydalanuvchiga xom matn bo'lib ko'rinardi.
    bot = Bot(
        token=settings.TELEGRAM_BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = build_dispatcher()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
