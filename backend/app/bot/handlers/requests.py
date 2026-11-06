"""Bandlik arizasi — bot oqimi.

Web bilan BIR XIL endpointlarni ishlatadi (reja §6: "kanalga qarab alohida
biznes qoidasi yaratma"). Bot hech qanday biznes qarorini o'zi qabul qilmaydi:

  - keyingi savolni SERVER aytadi (`next_field`), bot savol tartibini
    BILMAYDI — aks holda web'da to'ldirilgan maydonni qayta so'rardi;
  - majburiy maydonlar ro'yxati ham serverdan (`missing`);
  - har javob DARHOL DB'ga yoziladi (`PATCH .../draft/{id}`), FSM'da emas —
    bot restart bo'lsa qoralama yo'qolmaydi (reja §6, kamchilik #2).

FSM'da faqat `request_id` va `next_field` turadi, ya'ni KURSOR. Shu sababli
talaba botda boshlab web'da davom etsa (yoki teskari) hech narsa
takrorlanmaydi.
"""
from __future__ import annotations

import html
import logging

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot import api_client as api
from app.bot.handlers.practice import PracFlow
from app.bot.texts import (
    MENU, any_menu, clear_prompt, close_buttons, lang_of, menu_btn, not_menu, remember_prompt, tr,
)

logger = logging.getLogger("ttpu.bot.requests")

router = Router(name="requests")

_TYPES = (
    ("JOB", "req.type_job"),
    ("INTERNSHIP", "req.type_internship"),
    ("TRAINEESHIP", "req.type_traineeship"),
)
_WORK_MODES = (
    ("ONSITE", "req.mode_onsite"),
    ("REMOTE", "req.mode_remote"),
    ("HYBRID", "req.mode_hybrid"),
    ("ANY", "req.mode_any"),
)
# `interests` MAJBURIY (server `missing` da qaytaradi), qolganlari o'tkazib
# yuborilishi mumkin.
_SKIPPABLE = frozenset({"preferred_region_id", "work_mode", "available_from", "note"})


class ReqFlow(StatesGroup):
    """FSM faqat KURSORNI saqlaydi — javoblar DB'da."""

    picking_type = State()
    answering = State()


def _skip_kb(lang: str) -> InlineKeyboardBuilder:
    kb = InlineKeyboardBuilder()
    kb.button(text=tr("req.skip", lang), callback_data="req:skip")
    return kb


async def _ask_next(
    target: Message, tg: int, state: FSMContext, draft: dict, lang: str
) -> None:
    """Serverning `next_field` ini so'raydi yoki yuborishni taklif qiladi."""
    await clear_prompt(target, state)   # chatda bir vaqtda BITTA faol savol
    await state.update_data(request_id=draft["request_id"], next_field=draft.get("next_field"))
    field = draft.get("next_field")

    if field is None:
        # Barcha maydon to'lgan — yuborishni taklif qilamiz.
        await _offer_submit(target, state, draft, lang)
        return

    if field == "preferred_region_id":
        try:
            options = await api.regions(tg)
        except api.BackendError as exc:
            await target.answer(exc.detail)
            return
        if not options:
            # Viloyat katalogi bo'sh — savolni O'TKAZIB YUBORAMIZ, jimgina
            # to'xtab qolmaymiz (katalog to'ldirilishi kutilayotgan holat).
            await _save_and_continue(target, tg, state, {field: ""}, lang, reask=False)
            return
        kb = InlineKeyboardBuilder()
        for opt in options:
            kb.button(text=opt["label"][:60], callback_data=f"req:region:{opt['id']}")
        kb.button(text=tr("req.skip", lang), callback_data="req:skip")
        kb.adjust(1)
        await remember_prompt(state, await target.answer(tr("req.ask_region", lang), reply_markup=kb.as_markup()))
        return

    if field == "work_mode":
        kb = InlineKeyboardBuilder()
        for value, key in _WORK_MODES:
            kb.button(text=tr(key, lang), callback_data=f"req:mode:{value}")
        kb.button(text=tr("req.skip", lang), callback_data="req:skip")
        kb.adjust(2)
        await remember_prompt(state, await target.answer(tr("req.ask_mode", lang), reply_markup=kb.as_markup()))
        return

    prompt = {
        "interests": "req.ask_interests",
        "available_from": "req.ask_available_from",
        "note": "req.ask_note",
    }.get(field, "req.ask_generic")
    markup = _skip_kb(lang).as_markup() if field in _SKIPPABLE else None
    await remember_prompt(state, await target.answer(tr(prompt, lang), reply_markup=markup))


async def _offer_submit(target: Message, state: FSMContext, draft: dict, lang: str) -> None:
    missing = draft.get("missing") or []
    if missing:
        # Server majburiy maydon yetishmasligini aytdi — bot o'zi qaror qilmaydi.
        await target.answer(tr("req.missing", lang, fields=", ".join(missing)))
        return
    kb = InlineKeyboardBuilder()
    kb.button(text=tr("req.submit", lang), callback_data="req:submit")
    await remember_prompt(state, await target.answer(tr("req.ready", lang), reply_markup=kb.as_markup()))


async def _save_and_continue(
    target: Message, tg: int, state: FSMContext, patch: dict, lang: str,
    *, reask: bool = True,
) -> None:
    """Javobni saqlaydi va serverning keyingi savolini so'raydi.

    Aylanish qo'riqchisi KERAK EMAS: server "so'ralganmi" ni kalit MAVJUDLIGI
    bo'yicha hisoblaydi, ya'ni bo'sh qiymat ham javob hisoblanadi va keyingi
    maydonga o'tiladi.
    """
    data = await state.get_data()
    try:
        draft = await api.save_draft(tg, data["request_id"], patch)
    except api.BackendError as exc:
        await target.answer(exc.detail)
        # Savolning tugmalari allaqachon olingan — savol QAYTA beriladi, aks
        # holda talaba «O'tkazib yuborish» siz qolardi. Kursor o'zgarmaydi.
        # `reask=False` — bo'sh viloyat katalogi yo'li: u o'zi shu yerga
        # qaytadi va cheksiz aylanardi.
        if reask:
            await _ask_next(target, tg, state, {
                "request_id": data["request_id"], "next_field": data.get("next_field"),
            }, lang)
        return
    await _ask_next(target, tg, state, draft, lang)


# ── Kirish ─────────────────────────────────────────────────────────────────

@router.message(StateFilter(ReqFlow, PracFlow), any_menu)
async def leave_draft(msg: Message, state: FSMContext) -> None:
    """Qoralama (yoki majburiy amaliyot arizasi) ichida menyu tugmasi — JAVOB EMAS, oqimdan chiqish.

    Ikkala oqim shu BITTA handlerda: `requests` routeri `practice` dan oldin ulanadi, ya'ni
    amaliyotdagi o'z handleri "Mening arizalarim" ni ko'rmasdi va holat ochiq qolib,
    keyingi erkin matn STIR/kompaniya nomi bo'lib qabul qilinardi (qaror LO).

    Qoralama serverda qoladi ("Ariza berish" uni davom ettiradi). Savolning
    tugmalari olinadi (ekranda osilib qolmasin) va holat yopiladi; keyin
    `SkipHandler` bilan tugmaning O'Z handleri ishlaydi. FSM ma'lumoti
    (til keshi) saqlanadi — `set_state(None)`, `clear()` emas.

    DIQQAT: keyingi handlerlar ESKI holatni (`ReqFlow:*`) ko'radi — aiogram
    `raw_state` ni yangilanish boshida bir marta o'qiydi. Shuning uchun
    holatdagi erkin matn handleri `not_menu` bilan himoyalangan.
    """
    await clear_prompt(msg, state)
    await state.set_state(None)
    raise SkipHandler


@router.message(menu_btn("menu.request"))
async def start_request(msg: Message, state: FSMContext) -> None:
    lang = await lang_of(state, msg.from_user.id)
    kb = InlineKeyboardBuilder()
    for value, key in _TYPES:
        kb.button(text=tr(key, lang), callback_data=f"req:type:{value}")
    kb.adjust(1)
    await state.set_state(ReqFlow.picking_type)
    await remember_prompt(state, await msg.answer(tr("req.ask_type", lang), reply_markup=kb.as_markup()))


@router.callback_query(ReqFlow.picking_type, F.data.startswith("req:type:"))
async def pick_type(cb: CallbackQuery, state: FSMContext) -> None:
    lang = await lang_of(state, cb.from_user.id)
    req_type = cb.data.rsplit(":", 1)[1]
    await cb.answer()
    await close_buttons(cb)
    try:
        draft = await api.open_draft(cb.from_user.id, req_type)
    except api.BackendError as exc:
        await cb.message.answer(exc.detail)
        return
    await state.set_state(ReqFlow.answering)
    await state.update_data(req_type=req_type)
    # Qoralama MAVJUD bo'lsa (web'da yoki ilgari botda boshlangan) — davom
    # etamiz, boshidan so'ramaymiz.
    if draft.get("draft_data"):
        await cb.message.answer(tr("req.continuing", lang))
    await _ask_next(cb.message, cb.from_user.id, state, draft, lang)


# ── Javoblar ───────────────────────────────────────────────────────────────

@router.message(ReqFlow.answering, F.text, not_menu)
async def take_text(msg: Message, state: FSMContext) -> None:
    lang = await lang_of(state, msg.from_user.id)
    data = await state.get_data()
    field = data.get("next_field")
    if not field:
        await msg.answer(tr("req.ready", lang))
        return
    value = (msg.text or "").strip()
    if not value:
        return
    await clear_prompt(msg, state)
    await _save_and_continue(msg, msg.from_user.id, state, {field: value}, lang)


@router.callback_query(ReqFlow.answering, F.data == "req:skip")
async def skip_field(cb: CallbackQuery, state: FSMContext) -> None:
    lang = await lang_of(state, cb.from_user.id)
    data = await state.get_data()
    await cb.answer()
    field = data.get("next_field")
    if field in _SKIPPABLE:
        await close_buttons(cb)
        # Bo'sh satr yoziladi: server uni "to'ldirilgan" deb sanaydi va keyingi
        # savolga o'tadi, lekin majburiy ro'yxatga kirmagani uchun zarari yo'q.
        await _save_and_continue(cb.message, cb.from_user.id, state, {field: ""}, lang)
        return
    await cb.message.answer(tr("req.cannot_skip", lang))


@router.callback_query(ReqFlow.answering, F.data.startswith("req:region:"))
async def take_region(cb: CallbackQuery, state: FSMContext) -> None:
    lang = await lang_of(state, cb.from_user.id)
    await cb.answer()
    await close_buttons(cb)
    await _save_and_continue(
        cb.message, cb.from_user.id, state,
        {"preferred_region_id": cb.data.rsplit(":", 1)[1]}, lang
    )


@router.callback_query(ReqFlow.answering, F.data.startswith("req:mode:"))
async def take_mode(cb: CallbackQuery, state: FSMContext) -> None:
    lang = await lang_of(state, cb.from_user.id)
    await cb.answer()
    await close_buttons(cb)
    await _save_and_continue(
        cb.message, cb.from_user.id, state,
        {"work_mode": cb.data.rsplit(":", 1)[1]}, lang
    )


@router.callback_query(ReqFlow.answering, F.data == "req:submit")
async def do_submit(cb: CallbackQuery, state: FSMContext) -> None:
    lang = await lang_of(state, cb.from_user.id)
    data = await state.get_data()
    await cb.answer()
    try:
        # Faqat TURNI yuboramiz: qolgan javoblar allaqachon serverdagi
        # qoralamada va `submit` ularni o'sha yerdan oladi. Bot ma'lumotni
        # qayta yuborsa, ikkala tomonda ikkita nusxa paydo bo'lardi.
        await api.submit_request(cb.from_user.id, {"type": data["req_type"]})
    except api.BackendError as exc:
        # FSM SAQLANADI — talaba tugmani qayta bosib urinib ko'radi.
        await cb.message.answer(exc.detail)
        return
    await close_buttons(cb)
    await state.clear()
    await cb.message.answer(tr("req.submitted", lang), reply_markup=MENU(lang))


# ── Mening arizalarim ──────────────────────────────────────────────────────

@router.message(menu_btn("menu.my_requests"))
async def list_my_requests(msg: Message, state: FSMContext) -> None:
    lang = await lang_of(state, msg.from_user.id)
    try:
        rows = await api.my_requests(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    if not rows:
        await msg.answer(tr("req.none", lang))
        return
    for r in rows[:10]:
        # Tur va holat TARJIMA KALITI orqali — ilgari xom enum ("JOB",
        # "IN_REVIEW") chiqardi. Xodim matni ekranlanadi: bot `parse_mode=HTML`
        # da va "A&B" yoki "<" butun xabarni yiqitardi.
        text = (
            f"<b>{tr('request.type.' + r['type'], lang)}</b> — "
            f"{tr('request.status.' + r['status'], lang)}"
        )
        # Xodimning TASHQI javobi ko'rsatiladi; ichki izoh API javobida
        # UMUMAN YO'Q (alohida sxema).
        if r.get("staff_reply"):
            text += f"\n💬 {html.escape(r['staff_reply'], quote=False)}"
        if r.get("closure_reason"):
            text += f"\n🔒 {html.escape(r['closure_reason'], quote=False)}"
        await msg.answer(text)
