"""Majburiy amaliyot — bot oqimi (qaror LO).

Ariza: rozilik → STIR → (reestr kartasi | qo'lda: nom → manzil → telefon) →
ofis nuqtasi. Keyin talaba jonli joylashuv ulashadi: har yangilanish
(`message` + `edited_message`) serverga ping bo'lib boradi. Soatni SERVER
hisoblaydi — bot faqat holat o'zgarganda xabar beradi, har ping'da emas.

Oqim ichida bosilgan menyu tugmasi `requests.leave_draft` da holatni yopadi
(u `requests` va `practice` oqimlari uchun bitta) — aks holda keyingi erkin
matn STIR deb qabul qilinardi.
"""
from __future__ import annotations

import html
import logging
import re
import time
from datetime import date, datetime

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, KeyboardButton, Message, ReplyKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot import api_client as api
from app.core.academic import TZ
from app.bot.texts import (
    MENU, clear_prompt, close_buttons, lang_of, menu_btn, not_menu, remember_prompt, tr,
)

logger = logging.getLogger("ttpu.bot.practice")

router = Router(name="practice")

_STIR = re.compile(r"\d{9}")


class PracFlow(StatesGroup):
    consent = State()
    stir = State()
    confirm = State()
    manual_name = State()
    manual_address = State()
    manual_phone = State()
    site = State()


# ── Formatlash ────────────────────────────────────────────────────────────────
def _hm(minutes, lang: str) -> str:
    """Nol qismlar tushiriladi: "47 daq", "4 soat", "1 soat 20 daq" (ilgari "0 soat 47 daq")."""
    h, m = divmod(int(minutes or 0), 60)
    if h and m:
        return tr("practice.hm", lang, h=h, m=f"{m:02d}")
    if h:
        return tr("practice.h", lang, h=h)
    return tr("practice.m", lang, m=m)


def _bar(counted, required, width: int = 10) -> str:
    filled = min(width, int(width * (counted or 0) / required)) if required else 0
    return "▓" * filled + "░" * (width - filled)


def _date(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return iso or ""


def _pace_text(prc: dict, lang: str) -> str:
    """Oxirgi kunlar va "kuniga qancha kerak" — menyudagi progressga qo'shimcha."""
    out = ""
    days = prc.get("recent_days") or []
    if any(d["minutes"] for d in days):
        rows = "\n".join(
            f"{_short_date(d['date'])} — {_hm(d['minutes'], lang)}" if d["minutes"]
            else f"{_short_date(d['date'])} — ·"
            for d in reversed(days)
        )
        out += tr("practice.bot.progress_days", lang, rows=rows)
    if prc.get("remaining_minutes"):
        out += tr("practice.bot.progress_left", lang, remaining=_hm(prc["remaining_minutes"], lang),
                  days=prc.get("days_left", 0))
        need = prc.get("needed_per_day_minutes")
        if need:
            key = "progress_pace_hard" if prc.get("pace_impossible") else "progress_pace"
            out += tr(f"practice.bot.{key}", lang, need=_hm(need, lang),
                      daily=_hm(prc.get("max_daily_minutes"), lang))
    return out


def _short_date(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d.%m")
    except (TypeError, ValueError):
        return iso or ""


def _kb(lang: str, *items: tuple[str, str]):
    kb = InlineKeyboardBuilder()
    for key, data in items:
        kb.button(text=tr(f"practice.bot.{key}", lang), callback_data=data)
    kb.adjust(1)
    return kb.as_markup()


async def _prompt(msg: Message, state: FSMContext, text: str, markup=None) -> None:
    """Bitta faol savol: oldingisining tugmalari olinadi, yangisi eslab qolinadi."""
    await clear_prompt(msg, state)
    await remember_prompt(state, await msg.answer(text, reply_markup=markup))


async def _to_menu(msg: Message, state: FSMContext, lang: str, text: str) -> None:
    await state.set_state(None)
    await state.update_data(prc_stir=None, prc_name=None, prc_address=None)
    await msg.answer(text, reply_markup=MENU(lang))


# ── Kirish (menyu) ────────────────────────────────────────────────────────────
@router.message(menu_btn("menu.practice"))
async def show_practice(msg: Message, state: FSMContext) -> None:
    lang = await lang_of(state, msg.from_user.id)
    try:
        st = await api.practice_status(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    req, prc = st.get("requirement"), st.get("practice")
    if not req:
        await msg.answer(tr("practice.bot.no_requirement", lang))
        return
    if not prc:
        text = tr("practice.bot.requirement_info", lang, title=html.escape(req["title"]),
                  required=req["required_hours"], starts=_date(req["starts_on"]),
                  ends=_date(req["ends_on"]), daily=req["max_daily_hours"],
                  min_session=req["min_session_minutes"])
        await _prompt(msg, state, text, _kb(lang, ("apply_btn", "prc:apply")))
        return

    company = html.escape((prc.get("company") or {}).get("name", ""))
    status = prc["status"]
    if status == "needs_location":
        await _ask_site(msg, state, lang, prc.get("radius_m"))
    elif status == "active":
        open_session = prc.get("open_session")
        # Ochiq sessiya jamiga qo'shiladi — jonli xabar va veb bilan bir xil son.
        extra = int(open_session.get("minutes", 0)) if open_session else 0
        counted = prc["counted_minutes"] + extra
        text = tr("practice.bot.progress", lang, title=html.escape(req["title"]), company=company,
                  bar=_bar(counted, prc["required_minutes"]),
                  counted=_hm(counted, lang), required=_hm(prc["required_minutes"], lang),
                  today=_hm(prc["today_minutes"] + extra, lang), daily=_hm(prc["max_daily_minutes"], lang),
                  ends=_date(req["ends_on"]))
        if open_session:
            key = "progress_grace" if open_session.get("in_grace") else "progress_open"
            text += tr(f"practice.bot.{key}", lang, minutes=open_session.get("minutes", 0))
        text += _pace_text(prc, lang)
        items = [("how_btn", "prc:how")]
        if prc.get("site_changes_left") and not open_session:
            items.append(("change_site_btn", "prc:site"))
        await _prompt(msg, state, text, _kb(lang, *items))
    elif status == "completed":
        await msg.answer(tr("practice.bot.completed", lang, company=company,
                            counted=_hm(prc["counted_minutes"], lang)))
    else:
        await msg.answer(tr("practice.bot.failed", lang, counted=_hm(prc["counted_minutes"], lang),
                            required=_hm(prc["required_minutes"], lang)))


@router.callback_query(F.data == "prc:how")
async def how(cb: CallbackQuery, state: FSMContext) -> None:
    lang = await lang_of(state, cb.from_user.id)
    await close_buttons(cb)
    await cb.message.answer(tr("practice.bot.how", lang))
    await cb.answer()


# ── Rozilik → STIR ────────────────────────────────────────────────────────────
@router.callback_query(F.data == "prc:apply")
async def start_apply(cb: CallbackQuery, state: FSMContext) -> None:
    lang = await lang_of(state, cb.from_user.id)
    await close_buttons(cb)
    await state.set_state(PracFlow.consent)
    await _prompt(cb.message, state, tr("practice.bot.consent", lang),
                  _kb(lang, ("consent_yes", "prc:consent:yes"), ("consent_no", "prc:consent:no")))
    await cb.answer()


@router.callback_query(PracFlow.consent, F.data.startswith("prc:consent:"))
async def consent(cb: CallbackQuery, state: FSMContext) -> None:
    lang = await lang_of(state, cb.from_user.id)
    await close_buttons(cb)
    await cb.answer()
    if cb.data.endswith(":no"):
        await _to_menu(cb.message, state, lang, tr("practice.bot.consent_declined", lang))
        return
    await state.set_state(PracFlow.stir)
    await cb.message.answer(tr("practice.bot.ask_stir", lang))


@router.message(PracFlow.stir, F.text, not_menu)
async def stir_typed(msg: Message, state: FSMContext) -> None:
    lang = await lang_of(state, msg.from_user.id)
    await clear_prompt(msg, state)
    stir = re.sub(r"\s+", "", msg.text)
    if not _STIR.fullmatch(stir):
        await msg.answer(tr("practice.bot.invalid_stir", lang))
        return
    try:
        res = await api.practice_lookup(msg.from_user.id, stir)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    await state.update_data(prc_stir=stir)
    result, company = res["result"], res.get("company") or {}

    if result == "found":
        extra = [tr("practice.bot.company_director", lang, director=html.escape(company["director"]))
                 if company.get("director") else "",
                 tr("practice.bot.company_oked", lang, oked=html.escape(company["oked"]))
                 if company.get("oked") else ""]
        await state.set_state(PracFlow.confirm)
        await _prompt(msg, state, tr(
            "practice.bot.company_card", lang, name=html.escape(company.get("name", "")), stir=stir,
            address=html.escape(company.get("legal_address") or "—"),
            extra="\n".join(e for e in extra if e),
        ), _kb(lang, ("confirm_yes", "prc:confirm:yes"), ("confirm_no", "prc:confirm:no")))
    elif result == "inactive":
        await msg.answer(tr("practice.bot.company_inactive", lang))
    elif result == "not_found":
        await state.set_state(PracFlow.manual_name)
        await msg.answer(tr("practice.bot.not_found", lang))
    elif result == "unavailable":
        await _prompt(msg, state, tr("practice.bot.unavailable", lang),
                      _kb(lang, ("manual_btn", "prc:manual")))
    else:  # limit
        await _to_menu(msg, state, lang, tr("practice.bot.limit", lang))


@router.callback_query(PracFlow.confirm, F.data.startswith("prc:confirm:"))
async def confirm(cb: CallbackQuery, state: FSMContext) -> None:
    lang = await lang_of(state, cb.from_user.id)
    await close_buttons(cb)
    await cb.answer()
    if cb.data.endswith(":no"):
        await state.set_state(PracFlow.stir)
        await cb.message.answer(tr("practice.bot.ask_stir", lang))
        return
    await _apply(cb.message, state, lang, cb.from_user.id)


# ── Qo'lda kiritish (reestrda topilmasa) ──────────────────────────────────────
@router.callback_query(PracFlow.stir, F.data == "prc:manual")
async def manual(cb: CallbackQuery, state: FSMContext) -> None:
    lang = await lang_of(state, cb.from_user.id)
    await close_buttons(cb)
    await state.set_state(PracFlow.manual_name)
    await cb.message.answer(tr("practice.bot.ask_name", lang))
    await cb.answer()


@router.message(PracFlow.manual_name, F.text, not_menu)
async def manual_name(msg: Message, state: FSMContext) -> None:
    lang = await lang_of(state, msg.from_user.id)
    await state.update_data(prc_name=msg.text.strip()[:500])
    await state.set_state(PracFlow.manual_address)
    await msg.answer(tr("practice.bot.ask_address", lang))


@router.message(PracFlow.manual_address, F.text, not_menu)
async def manual_address(msg: Message, state: FSMContext) -> None:
    lang = await lang_of(state, msg.from_user.id)
    await state.update_data(prc_address=msg.text.strip()[:500])
    await state.set_state(PracFlow.manual_phone)
    await _prompt(msg, state, tr("practice.bot.ask_phone", lang), _kb(lang, ("skip", "prc:phone:skip")))


@router.callback_query(PracFlow.manual_phone, F.data == "prc:phone:skip")
async def manual_phone_skip(cb: CallbackQuery, state: FSMContext) -> None:
    lang = await lang_of(state, cb.from_user.id)
    await close_buttons(cb)
    await cb.answer()
    await _apply(cb.message, state, lang, cb.from_user.id, phone="")


@router.message(PracFlow.manual_phone, F.text, not_menu)
async def manual_phone(msg: Message, state: FSMContext) -> None:
    lang = await lang_of(state, msg.from_user.id)
    await clear_prompt(msg, state)
    await _apply(msg, state, lang, msg.from_user.id, phone=msg.text.strip()[:32])


async def _apply(msg: Message, state: FSMContext, lang: str, tg: int, phone: str | None = None) -> None:
    """Arizani yuboradi. `phone` berilsa — kompaniya qo'lda kiritilgan."""
    data = await state.get_data()
    manual = None
    if phone is not None:
        manual = {"name": data.get("prc_name") or "", "address": data.get("prc_address") or "",
                  "phone": phone or None}
    try:
        prc = await api.practice_apply(tg, data.get("prc_stir") or "", manual)
    except api.BackendError as exc:
        if exc.status == 422:
            # Kompaniya nofaol / ma'lumot yetishmaydi — boshqa STIR so'raymiz.
            await state.set_state(PracFlow.stir)
            await msg.answer(exc.detail)
        else:
            await _to_menu(msg, state, lang, exc.detail)
        return
    await _ask_site(msg, state, lang, prc.get("radius_m"))


# ── Ofis nuqtasi ──────────────────────────────────────────────────────────────
async def _ask_site(msg: Message, state: FSMContext, lang: str, radius) -> None:
    await state.update_data(prc_stir=None, prc_name=None, prc_address=None)
    await state.set_state(PracFlow.site)
    # request_location — qurilmaning joriy nuqtasi (xaritadan tanlangan emas).
    kb = ReplyKeyboardMarkup(resize_keyboard=True, keyboard=[
        [KeyboardButton(text=tr("practice.bot.site_btn", lang), request_location=True)],
        [KeyboardButton(text=tr("practice.bot.cancel", lang))],
    ])
    await msg.answer(tr("practice.bot.ask_site", lang, radius=radius or 150), reply_markup=kb)


@router.callback_query(F.data == "prc:site")
async def change_site(cb: CallbackQuery, state: FSMContext) -> None:
    lang = await lang_of(state, cb.from_user.id)
    await close_buttons(cb)
    await cb.answer()
    await _ask_site(cb.message, state, lang, None)


@router.message(PracFlow.site, F.location)
async def site_location(msg: Message, state: FSMContext) -> None:
    lang = await lang_of(state, msg.from_user.id)
    if msg.forward_origin is not None or msg.venue is not None:
        # Ofis nuqtasi — talabaning o'z qurilmasidan (tugma), uzatilgan yoki joy kartasi emas.
        await msg.answer(tr("practice.bot.site_own_device", lang))
        return
    try:
        await api.practice_site(msg.from_user.id, msg.location.latitude, msg.location.longitude)
    except api.BackendError as exc:
        await _to_menu(msg, state, lang, exc.detail)
        return
    await _to_menu(msg, state, lang, tr("practice.bot.site_saved", lang))
    await msg.answer(tr("practice.bot.how", lang))


@router.message(PracFlow.site, not_menu)
async def site_other(msg: Message, state: FSMContext) -> None:
    # Joylashuv o'rniga "⬅️ Menyu" yoki boshqa narsa — menyuga qaytamiz.
    lang = await lang_of(state, msg.from_user.id)
    await _to_menu(msg, state, lang, tr("practice.bot.site_cancelled", lang))


# ── Jonli joylashuv → ping ────────────────────────────────────────────────────
_REJECTED = ("static_location", "forwarded", "out_of_period", "not_active", "completed")
# ── Jonli progress xabari ─────────────────────────────────────────────────────
# Hududga kirganda BITTA xabar yuboriladi va keyin o'zi yangilanib turadi (edit) —
# yangi xabar yubormaymiz, aks holda soatlab ulashilgan joylashuv chatni to'ldirardi.
LIVE_EDIT_SEC = 300   # Telegram tahrir chegarasidan ancha past, ya'ni xavfsiz


def _live_text(body: dict, lang: str, *, final: bool = False) -> str:
    open_session = None if final else body.get("open_session")
    extra = int(open_session.get("minutes", 0)) if open_session else 0
    counted = int(body.get("counted_minutes") or 0) + extra
    required = int(body.get("required_minutes") or 0)
    text = tr("practice.bot.live", lang,
              company=html.escape((body.get("company") or {}).get("name", "")),
              bar=_bar(counted, required), counted=_hm(counted, lang), required=_hm(required, lang),
              today=_hm(int(body.get("today_minutes") or 0) + extra, lang),
              daily=_hm(body.get("max_daily_minutes"), lang))
    if open_session:
        key = "live_grace" if open_session.get("in_grace") else "live_open"
        text += tr(f"practice.bot.{key}", lang, minutes=extra)
    elif final:
        # Sarlavha ham almashadi: "Soat hisoblanmoqda" ostida "Sessiya yopildi" ziddiyat bo'lardi.
        head, _, rest = text.partition("\n")
        text = tr("practice.bot.live_title_final", lang) + "\n" + rest
    return text + tr("practice.bot.live_updated", lang, time=datetime.now(TZ).strftime("%H:%M"))


async def _edit_live(msg: Message, live: dict, text: str) -> bool:
    """False — xabar o'chirilgan/yo'q, ya'ni yangisini yuborish kerak."""
    try:
        await msg.bot.edit_message_text(text, chat_id=msg.chat.id, message_id=live["msg_id"])
        return True
    except TelegramBadRequest as exc:
        if "not modified" in str(exc).lower():
            return True
        logger.info("jonli progress xabarini tahrirlab bo'lmadi: %s", exc)
        return False


async def _sync_live(msg: Message, state: FSMContext, body: dict, lang: str, edited: bool) -> None:
    data = await state.get_data()
    live = data.get("prc_live")
    events = {ev.get("type") for ev in body.get("events") or []}
    closed = "session_closed" in events or "completed" in events

    if closed:
        if live:
            await _edit_live(msg, live, _live_text(body, lang, final=True))
        await state.update_data(prc_live=None)
        return
    if not body.get("open_session"):
        return

    # Boshqa jonli joylashuv (yangi sessiya) — eski xabar o'rniga yangisi.
    fresh = live is None or "entered" in events
    if not fresh and edited and time.time() - live.get("at", 0) < LIVE_EDIT_SEC:
        return
    text = _live_text(body, lang)
    if not fresh and await _edit_live(msg, live, text):
        await state.update_data(prc_live={**live, "at": time.time()})
        return
    sent = await msg.answer(text)
    await state.update_data(prc_live={"msg_id": sent.message_id, "at": time.time()})


_REASONS = ("daily_limit", "outside_window", "low_accuracy")


def render_events(body: dict, lang: str, edited: bool) -> list[str]:
    """Ping javobidan talabaga ko'rsatiladigan matnlar (holat o'zgarishi bo'lsa)."""
    out: list[str] = []
    for ev in body.get("events") or []:
        kind = ev.get("type")
        if kind == "entered":
            company = html.escape((body.get("company") or {}).get("name", ""))
            out.append(tr("practice.bot.ev_entered", lang, company=company))
        elif kind == "left_grace":
            out.append(tr("practice.bot.ev_left_grace", lang, grace=ev.get("grace_minutes", 5)))
        elif kind == "returned":
            out.append(tr("practice.bot.ev_returned", lang))
        elif kind == "session_closed":
            if ev.get("reason") == "live_stopped":
                out.append(tr("practice.bot.ev_live_stopped", lang))
            if ev.get("too_short"):
                out.append(tr("practice.bot.ev_too_short", lang, raw=ev.get("raw_minutes", 0),
                              min_session=body.get("min_session_minutes", 60)))
            else:
                out.append(tr("practice.bot.ev_closed", lang, credited=_hm(ev.get("credited_minutes"), lang),
                              counted=_hm(body.get("counted_minutes"), lang),
                              required=_hm(body.get("required_minutes"), lang)))
            if ev.get("reason") == "daily_cap":
                out.append(tr("practice.bot.ev_daily_cap", lang, daily=_hm(body.get("max_daily_minutes"), lang)))
        elif kind == "completed":
            out.append(tr("practice.bot.ev_completed", lang, required=_hm(body.get("required_minutes"), lang)))
        elif kind == "rejected" and not edited and ev.get("reason") in _REJECTED:
            out.append(tr(f"practice.bot.rej_{ev['reason']}", lang))

    # Yangi (tahrirlanmagan) xabarga hodisa bo'lmasa ham javob beramiz — talaba
    # joylashuvi qabul qilinganini ko'rsin. Tahrirlar (har bir necha soniyada) jim.
    if not out and not edited:
        if body.get("reason") in _REASONS:
            out.append(tr(f"practice.bot.reason_{body['reason']}", lang))
        elif body.get("inside") is False:
            out.append(tr("practice.bot.outside", lang, distance=int(body.get("distance_m") or 0),
                          radius=body.get("radius_m", 150)))
    return out


def _unix(value) -> int:
    # aiogram: `date` — datetime; `edit_date` versiyaga qarab int yoki datetime.
    return int(value.timestamp()) if isinstance(value, datetime) else int(value)


async def _ping(msg: Message, state: FSMContext, edited: bool) -> None:
    loc = msg.location
    ts = msg.edit_date if edited and msg.edit_date else msg.date   # Telegram server vaqti
    payload = {
        "message_id": msg.message_id, "ts": _unix(ts),
        "latitude": loc.latitude, "longitude": loc.longitude,
        "accuracy_m": loc.horizontal_accuracy, "live_period": loc.live_period,
        "is_forwarded": msg.forward_origin is not None,
    }
    try:
        body = await api.practice_ping(msg.from_user.id, payload)
    except api.BackendError as exc:
        if exc.status == 404 and not edited:
            await msg.answer(tr("practice.bot.no_practice_location", await lang_of(state, msg.from_user.id)))
        elif exc.status != 404:
            logger.warning("practice ping: %s", exc)
        return
    lang = await lang_of(state, msg.from_user.id)
    for text in render_events(body, lang, edited):
        await msg.answer(text)
    try:
        await _sync_live(msg, state, body, lang, edited)
    except Exception:   # progress xabari ixtiyoriy: soat hisobi unga bog'liq emas
        logger.exception("jonli progress xabari")


@router.message(F.location)
async def location_message(msg: Message, state: FSMContext) -> None:
    await _ping(msg, state, edited=False)


@router.edited_message(F.location)
async def location_edited(msg: Message, state: FSMContext) -> None:
    await _ping(msg, state, edited=True)
