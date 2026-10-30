"""Menyu faqat TASDIQLANGAN talabaga (loyiha egasi, 0022).

Router darajasidagi ICHKI middleware: filtrlar mos kelgandan keyin, handlerdan
oldin ishlaydi — ya'ni faqat menyu amallari to'siladi, ro'yxatdan o'tish
oqimi va web tasdiqlash (auth.router) emas. Menyu klaviaturasi tasdiqlanmagan
talabaga KO'RSATILMAYDI, lekin tugma matnini qo'lda yozish ham shu yerda to'xtaydi.

Tasdiq bir marta berilgach qaytarib olinmaydi, shuning uchun `verified=True`
FSM'da keshlanadi — har menyu bosilishida backendga ortiqcha so'rov ketmasin.
"""
from __future__ import annotations

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, ReplyKeyboardRemove

from app.bot import api_client as api
from app.bot.texts import tr
from app.core.config import settings


class VerifiedOnly(BaseMiddleware):
    def __init__(self, *, silent: bool = False) -> None:
        # `silent` — jonli joylashuv tahrirlari (qaror LO): har bir necha soniyada keladi,
        # tasdiqlanmagan talabaga har biriga "ro'yxatdan o'ting" yuborilmasin.
        self.silent = silent

    async def __call__(self, handler, event, data):
        user = data.get("event_from_user")
        state = data.get("state")
        if user is None or state is None:
            return await handler(event, data)
        cached = await state.get_data()
        if cached.get("verified"):
            return await handler(event, data)
        try:
            st = await api.registration_status(user.id)
        except api.BackendError as exc:
            if exc.status not in (401, 403, 404):
                return await handler(event, data)  # backend nosoz — handler o'zi xabar beradi
            st = {"completed": False, "verified": False}
        if st["completed"] and st["verified"]:
            await state.update_data(verified=True)
            return await handler(event, data)

        if self.silent:
            return None
        lang = cached.get("language", "UZ")
        text = (
            tr("rf.locked", lang, office=settings.REGISTRY_VERIFY_OFFICE)
            if st["completed"] else tr("rf.finish_first", lang)
        )
        if isinstance(event, CallbackQuery):
            await event.answer(text[:200], show_alert=True)
        else:
            await event.answer(text, reply_markup=ReplyKeyboardRemove())
        return None
