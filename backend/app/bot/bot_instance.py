"""Aiogram 3.x bot kirish nuqtasi.

Ishga tushirish: ``python -m app.bot.bot_instance``

Vazifasi: botda ro'yxatdan o'tish, hisobni bog'lash, parol o'rnatishni
tasdiqlash, vakansiya/ariza/hujjat amallari, 24/7 AI karyera maslahati, til.
Push-bildirishnomalar backend `core/notifications` orqali (Bot API'ga
to'g'ridan-to'g'ri), ya'ni bu jarayon ularni yuborishda ishtirok etmaydi.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.middlewares.base import BaseRequestMiddleware
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramNetworkError, TelegramRetryAfter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import MenuButtonWebApp, WebAppInfo

from app.bot.handlers import actions, auth, practice, registration
from app.bot.handlers import requests as bot_requests
from app.bot.middlewares.gate import VerifiedOnly
from app.bot.texts import close_buttons, tr
from app.core.config import settings

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ttpu.bot")

# FSM holati shuncha yashaydi. Ro'yxatdan o'tish va anketa bir necha kunga
# cho'zilishi mumkin (talaba yarim yo'lda tashlab ketadi va qaytadi).
_FSM_TTL = timedelta(days=7)


class RetryTransient(BaseRequestMiddleware):
    """Telegram API'ga so'rov o'tkinchi xatoda 2 marta qayta yuboriladi.

    - Tarmoq xatosi. Jonli sinovda: talaba «O'tkazib yuborish» ni bosdi, javob
      saqlandi, lekin keyingi savol `ServerDisconnectedError` bilan yo'qoldi.
      ponytail: `sendMessage` idempotent emas — javob yo'lda uzilsa xabar ikki
      marta kelishi mumkin; yo'qolgan savoldan ko'ra takror yaxshi.
    - 429 (flood limit, ~30 xabar/s bitta botga). Yuk testi: 1000 talaba bir
      vaqtda anketa to'ldirsa bot soniyasiga yuzlab javob yuboradi — Telegram
      `retry after N` deydi. Ushlanmasa talaba keyingi savolni OLMASDI (javob
      bazada, lekin chat jim). Telegram aytgan vaqtcha kutib qayta yuboriladi.
    """

    async def __call__(self, make_request, bot, method):
        for attempt in range(3):
            try:
                return await make_request(bot, method)
            except TelegramRetryAfter as exc:
                if attempt == 2:
                    raise
                await asyncio.sleep(exc.retry_after)
            except TelegramNetworkError:
                if attempt == 2:
                    raise
                await asyncio.sleep(0.5 * (attempt + 1))


# OXIRGI router: hech bir handler olmagan tugma — eski xabardagi (holat
# o'zgargan, `/start` bosilgan yoki bot yangilangan). Jonli sinovda kechagi
# «O'zbekcha» bosilsa soat aylanib turaverardi va tugma qolib ketardi.
stale = Router(name="stale_buttons")


@stale.callback_query()
async def stale_button(cb, state: FSMContext) -> None:
    lang = (await state.get_data()).get("language", "UZ")
    await cb.answer(tr("rf.stale_button", lang), show_alert=True)
    await close_buttons(cb, keep_label=False)


def build_storage():
    """FSM saqlagichi — Redis.

    Ilgari `Dispatcher()` standart `MemoryStorage` bilan ishlardi: bot qayta
    ishga tushsa YARIM TO'LDIRILGAN har bir oqim yo'qolardi. Bot asosiy kanal
    bo'lgandan keyin bunga chidab bo'lmaydi (reja §6).

    ALOHIDA Redis DB (`bot_fsm_redis_url`): `REDIS_URL` (DB 0) da Celery
    brokeri, natija backendi va `tok:`/`code:` bo'shliqlari yashaydi.

    CHEKLOV: bitta konteynerli tasvirda redis `--save '' --appendonly no` bilan
    ishlaydi (docker/supervisord.conf), ya'ni REDIS qayta ishga tushsa FSM
    baribir yo'qoladi. Bu saqlagich BOT jarayonining restartidan himoya qiladi.
    Anketa qoralamasi esa DB'da (`employment_requests.draft_data`) — u redis
    restartidan ham omon qoladi.
    """
    try:
        return RedisStorage.from_url(
            settings.bot_fsm_redis_url, state_ttl=_FSM_TTL, data_ttl=_FSM_TTL
        )
    except Exception as exc:  # noqa: BLE001 — redis yo'q muhitda bot baribir ishlasin
        logger.warning(
            "RedisStorage ochilmadi (%s) — MemoryStorage'ga o'tildi. "
            "Bot restartida yarim to'ldirilgan oqimlar YO'QOLADI.", exc
        )
        return MemoryStorage()


def build_dispatcher() -> Dispatcher:
    dp = Dispatcher(storage=build_storage())

    # Private filtr DISPETCHER darajasida: barcha routerlarga bir yo'la tegadi
    # va yangi router yozgan odam uni unutib qo'ya olmaydi. Ilgari filtr har
    # routerda alohida edi va FAQAT `message` ga qo'yilgandi — ya'ni inline
    # tugmalar (til tanlash, ariza turi, parol tasdig'i) GURUHDA ham javob
    # berardi.
    dp.message.filter(F.chat.type == "private")
    dp.callback_query.filter(F.message.chat.type == "private")
    # Jonli joylashuv (qaror LO) — guruhdagi joylashuv soatga yozilmasin.
    dp.edited_message.filter(F.chat.type == "private")

    # TARTIB MUHIM: `registration` birinchi bo'lishi SHART. `auth.router` da
    # `CommandStart()` bor va u har qanday `/start` ni o'ziga oladi — keyin
    # ulangan router `/start` ni umuman ko'rmaydi, ya'ni ro'yxatdan o'tish
    # kirish nuqtasi jimgina o'lik bo'lib qolardi.
    dp.include_router(registration.router)
    dp.include_router(auth.router)
    dp.include_router(bot_requests.router)
    # `actions` dan OLDIN: amaliyot oqimida bosilgan menyu tugmasi avval
    # `practice.leave_flow` da holatni yopadi (qaror LO).
    dp.include_router(practice.router)
    dp.include_router(actions.router)
    dp.include_router(stale)   # oxirida — boshqa hech kim olmagan tugma
    # Menyu faqat tasdiqlangan talabaga (0022). `auth.router` ATAYLAB
    # to'silmaydi: web ro'yxatdan o'tish va kirishni tasdiqlash shu yerda.
    for r in (bot_requests.router, practice.router, actions.router):
        r.message.middleware(VerifiedOnly())
        r.callback_query.middleware(VerifiedOnly())
    # Jonli joylashuv yangilanishlari `edited_message` bo'lib keladi.
    practice.router.edited_message.middleware(VerifiedOnly(silent=True))
    return dp


async def configure_menu_button(bot: Bot) -> bool:
    """Chat menyu tugmasi → Mini App (kabinet). True — o'rnatildi.

    Xato botni YIQITMAYDI: tugma qulaylik, polling esa asosiy ish. Tugma matni
    Telegram'da bot uchun bitta (tilga bo'linmaydi), shuning uchun o'zbekcha.
    """
    if not settings.TELEGRAM_MINI_APP_MENU:
        return False
    url = settings.PUBLIC_BASE_URL.rstrip("/") + "/"
    if not url.startswith("https://"):
        logger.warning("Mini App menyu tugmasi o'rnatilmadi: PUBLIC_BASE_URL https emas (%s)", url)
        return False
    try:
        await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(
            text=tr("menu.webapp", "UZ"), web_app=WebAppInfo(url=url),
        ))
    except Exception:  # noqa: BLE001 — tarmoq/Telegram xatosi pollingni to'xtatmasin
        logger.exception("Mini App menyu tugmasini o'rnatib bo'lmadi")
        return False
    return True


async def main() -> None:
    # parse_mode SHART: handlerlar <b>…</b> yuboradi, aiogram 3.7+ da standart
    # parse_mode YO'Q — teglar foydalanuvchiga xom matn bo'lib ko'rinardi.
    bot = Bot(
        token=settings.TELEGRAM_BOT_TOKEN,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    bot.session.middleware(RetryTransient())
    dp = build_dispatcher()
    await configure_menu_button(bot)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
