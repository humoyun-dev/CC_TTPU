"""Menyu amallari: vakansiyalar + Quick Apply, arizalar, hujjatlar, hujjat
yuklash, 24/7 karyera maslahati, til tanlash. Hammasi bot-service auth orqali
backend API'ga boradi (bir xil endpointlar).
"""
from __future__ import annotations

import html
import secrets

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder

from app.bot import api_client as api
from app.bot.texts import MENU, close_buttons, lang_of, md_to_html, menu_btn, not_menu, send_secret_link, tr
from app.core.config import settings

_CHAT_WINDOW = settings.CHAT_HISTORY_LIMIT * 2  # user+model juftliklari

router = Router(name="actions")
# Private filtr DISPETCHER darajasida (bot_instance.build_dispatcher) — u
# `message` va `callback_query` ga birga tegadi va yangi routerda unutilmaydi.

_DOC_TYPES = ("LANGUAGE_CERTIFICATE", "ENGINEERING_CERTIFICATE", "RESUME_CV")


def _esc(value) -> str:
    """Backend/talaba matni HTML xabarga ekranlanib qo'yiladi.

    Bot `parse_mode=HTML` da: "Johnson & Johnson" yoki "R&D <Lab>" Telegram'da
    "can't parse entities" bilan BUTUN xabarni yiqitardi. Faqat ARGUMENTLAR
    ekranlanadi — `tr()` shablonlari pochta bilan umumiy va o'z teglari bor.
    """
    return html.escape(str(value), quote=False)


def _doc_label(doc_type: str, lang: str) -> str:
    """Hujjat turi talaba tilida (ilgari faqat o'zbekcha qotirilgan edi)."""
    label = tr(f"doctype.{doc_type}", lang)
    return label[:1].upper() + label[1:]


class ChatFlow(StatesGroup):
    active = State()


class UploadFlow(StatesGroup):
    file = State()


# ── Vakansiyalar + Quick Apply ──────────────────────────────────────────

def _program_label(item: dict | None, lang: str = "UZ") -> str:
    """Katalog havolasidan (`CatalogRef`) tilga mos nom.

    API uchta nomni yuboradi va tilni MIJOZ tanlaydi. Tarjima yo'q bo'lsa UZ ga
    qaytiladi — `name_uz` majburiy maydon. Havola umuman yo'q bo'lsa "—".
    """
    if not item:
        return "—"
    key = {"RU": "name_ru", "EN": "name_en"}.get(lang.upper())
    return (key and item.get(key)) or item.get("name_uz") or "—"


@router.message(menu_btn("menu.jobs"))
async def list_jobs(msg: Message, state: FSMContext) -> None:
    try:
        jobs = await api.get_jobs(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    lang = await lang_of(state, msg.from_user.id)
    if not jobs:
        await msg.answer(tr("bot.jobs_none", lang))
        return
    for j in jobs[:10]:
        title, company = _esc(j["title"]), _esc(j["company_name"])
        kb = InlineKeyboardBuilder()
        kb.button(text=tr("bot.apply_btn", lang), callback_data=f"apply:{j['id']}")
        # Tayyorgarlik (5-bosqich): nima yetishmaydi va nega — ariza oldidan.
        kb.button(text=tr("career.prep_button", lang), callback_data=f"prep:{j['id']}")
        kb.adjust(1)
        await msg.answer(
            f"<b>{title}</b> — {company}\n"
            f"{tr('bot.program', lang)}: {_esc(_program_label(j.get('target_program'), lang))} "
            f"| Min GPA: {j['min_gpa']}\n\n"
            f"{_esc(j['description'][:400])}",
            reply_markup=kb.as_markup(),
        )


@router.callback_query(F.data.startswith("apply:"))
async def do_apply(cb: CallbackQuery, state: FSMContext) -> None:
    job_id = cb.data.split(":", 1)[1]
    try:
        await api.apply(cb.from_user.id, job_id)
        await cb.answer(tr("bot.applied", await lang_of(state, cb.from_user.id)), show_alert=True)
    except api.BackendError as exc:
        await cb.answer(exc.detail, show_alert=True)
        return
    # Topshirilgan vakansiyada «Ariza topshirish» endi kerak emas — faqat
    # «Tayyorgarlik» qoladi (tugma kerakli joyda, egasi qoidasi).
    markup = cb.message.reply_markup
    if markup:
        rows = [[b for b in row if b.callback_data != cb.data] for row in markup.inline_keyboard]
        try:
            await cb.message.edit_reply_markup(
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[r for r in rows if r])
            )
        except TelegramBadRequest:
            pass


# ── Karyera yordami (5-bosqich) ─────────────────────────────────────────

# Telegram xabari 4096 belgidan oshmasin (HTML teglari bilan birga).
_TG_LIMIT = 3900


def _clip(text: str, limit: int = _TG_LIMIT) -> str:
    """XOM matnni qisqartiradi. HTML'ga aylantirishdan OLDIN chaqiriladi:
    tayyor HTML'ni kesish `<b>...` tegini yarimta qoldirib, Telegram butun
    xabarni "can't parse entities" bilan rad etardi (jonli sinovda ko'rindi)."""
    limit = max(limit, 0)
    return text if len(text) <= limit else text[: max(limit - 1, 0)] + "…"


def _fit_html(markdown: str, limit: int = _TG_LIMIT) -> str:
    """AI Markdown -> Telegram HTML, LIMITGA SIG'ADIGAN qilib.

    HTML'ga aylantirish matnni uzaytiradi (`**x**` -> `<b>x</b>`, `<` ->
    `&lt;`), ya'ni xom matnni limitgacha kesish yetmaydi — natija 4096 dan
    oshib Telegram rad etardi. Sig'maguncha xom matn 10% dan qisqartiriladi.
    """
    raw, cut = markdown, False
    while True:
        out = md_to_html(raw + ("…" if cut else ""))
        if len(out) <= limit or len(raw) < 100:
            return out
        raw, cut = raw[: int(len(raw) * 0.9)], True


@router.message(menu_btn("menu.next_steps"))
async def next_steps(msg: Message, state: FSMContext) -> None:
    """Keyingi qadamlar — har biri SABABI bilan (matnlar serverdan, talaba tilida)."""
    lang = await lang_of(state, msg.from_user.id)
    try:
        data = await api.next_steps(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    if not data["steps"]:
        await msg.answer(tr("career.bot_empty", lang))
        return
    lines = [tr("career.bot_header", lang, p=data["completeness"])]
    for i, step in enumerate(data["steps"], 1):
        lines.append(f"\n{i}. <b>{html.escape(step['title'])}</b>\n{html.escape(step['reason'])}")
    await msg.answer(_clip("\n".join(lines)))


@router.callback_query(F.data.startswith("prep:"))
async def prepare_for_job(cb: CallbackQuery, state: FSMContext) -> None:
    """Vakansiyaga tayyorgarlik: vazifalar (sababi bilan) + AI maslahati."""
    lang = await lang_of(state, cb.from_user.id)
    await cb.answer()
    try:
        data = await api.prepare(cb.from_user.id, cb.data.split(":", 1)[1])
    except api.BackendError as exc:
        await cb.message.answer(exc.detail)
        return
    lines = [tr("career.prep_header", lang, job=html.escape(data["job_title"]))]
    if data["tasks"]:
        for task in data["tasks"]:
            lines.append(f"\n• <b>{html.escape(task['title'])}</b>\n{html.escape(task['reason'])}")
    else:
        lines.append(tr("career.prep_no_tasks", lang))
    if data.get("tips"):
        head = "\n".join(lines)
        title = tr("career.tips", lang)
        budget = _TG_LIMIT - len(head) - len(title) - 50
        lines.append(f"\n{title}\n{_fit_html(data['tips'], budget)}")
    await cb.message.answer("\n".join(lines))


@router.message(menu_btn("menu.applications"))
async def my_apps(msg: Message, state: FSMContext) -> None:
    try:
        apps = await api.get_applications(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    lang = await lang_of(state, msg.from_user.id)
    if not apps:
        await msg.answer(tr("bot.apps_none", lang))
        return
    lines = [
        # `candidacy_status`, `status` EMAS: maydon 0005 da qayta nomlangan
        # (AI bahosi biznes holatidan ajratilgan). Eski nom `KeyError` berib
        # botni 500 ga olib borardi.
        # Holat TARJIMA KALITI orqali: ilgari xom enum ("SHARED") ko'rsatilardi
        # va talaba uni "korxona ko'rdi" deb tushunishi mumkin edi — aslida
        # faqat taqdim etilgan. Reja §9 aynan shu aralashtirishni taqiqlaydi.
        f"• {_esc(a['job_title'])} — {_esc(a['company_name'])}: "
        f"<b>{tr('candidacy.' + a['candidacy_status'], lang)}</b>"
        + (f" ({a['match_score']}%)" if a.get("match_score") is not None else "")
        for a in apps
    ]
    await msg.answer("\n".join(lines))

    # JAVOB KUTILAYOTGAN takliflar alohida — har biriga tugma bilan.
    # Busiz talaba xabar olib, javob beradigan joyini topa olmasdi: rozilik
    # so'rovi Telegramga keladi, ya'ni javob ham shu yerda bo'lishi kerak.
    for a in apps:
        if a["candidacy_status"] != "INVITED":
            continue
        kb = InlineKeyboardBuilder()
        kb.button(text=tr("consent.yes", lang), callback_data=f"cons:y:{a['id']}")
        kb.button(text=tr("consent.no", lang), callback_data=f"cons:n:{a['id']}")
        kb.adjust(2)
        # OGOHLANTIRISH tugmalardan OLDIN ko'rsatiladi.
        #
        # Ilgari bu yerda faqat savol va maydonlar ro'yxati bor edi, spec
        # (qaror Y) esa "bu matn UI'da ham, BOTDA HAM ko'rsatiladi" deb
        # DA'VO qilardi. Bot — birlamchi kanal, ya'ni web'ga kirmagan talaba
        # "bekor qilsam korxona yuklab olgan nusxa qaytarib olinmaydi"
        # ogohlantirishini UMUMAN ko'rmasdi, keyin esa "ma'lumotlarim
        # o'chirildi" deb o'ylardi. Yuridik nizoda `text_version="v1"` uning
        # ogohlantirishni ko'rganini tasdiqlagan bo'lardi — aslida ko'rmagan.
        await msg.answer(
            tr("consent.ask", lang, company=_esc(a["company_name"]), job=_esc(a["job_title"]))
            + "\n\n"
            + tr("consent.fields_title", lang)
            + ": "
            + tr("consent.fields_list", lang)
            + "\n\n⚠️ "
            + tr("consent.revoke_warning", lang),
            reply_markup=kb.as_markup(),
        )


# Telegram `callback_data` uchun QAT'IY 64 BAYT chegara qo'yadi va undan
# oshgan tugmani BUTUN xabar bilan birga rad etadi (`Message` yuborilmaydi).
# Shuning uchun har dinamik qiymat shu byudjetga sig'ishi HISOBLANADI, taxmin
# qilinmaydi — `tests/test_m28.py` uni haqiqiy UUID'lar bilan tekshiradi.
CALLBACK_DATA_LIMIT = 64


def _doc_picker(sid: str, docs: list[dict], chosen: set[str], lang) -> object:
    """Hujjat tanlash klaviaturasi: har hujjat — YOQISH/O'CHIRISH tugmasi.

    Tugmalar SESSIYA TOKENI (`sid`) va ro'yxatdagi TARTIB RAQAMINI olib
    yuradi — nomzodlik yoki hujjat ID'sini EMAS.

    NEGA ID EMAS: `cdoc:<candidacy UUID>:<document UUID>` 78 BAYT chiqardi
    va Telegram 64 baytdan oshgan `callback_data` ni rad etadi — ya'ni
    ulashadigan hujjati BOR talabaga klaviatura UMUMAN yuborilmasdi.

    NEGA SESSIYA TOKENI: talaba bir vaqtda IKKI taklifni ocha oladi va
    tanlov holati bitta (FSM). Tokensiz: B taklifi uchun hujjat tanlab,
    ekranni yuqoriga surib A xabaridagi "Tasdiqlash" ni bossa, B uchun
    tanlangan hujjatlar A KORXONASIGA ulashilardi — talaba hech qachon
    rozi bo'lmagan tashkilotga. Token har klaviatura uchun yangidan
    beriladi, ya'ni ESKI xabardagi tugma holatga MOS KELMAYDI va rad
    etiladi.

    Ro'yxatning o'zi FSM holatida (`consent_docs`) — u klaviatura
    chizilgan PAYTDA saqlanadi, ya'ni indeks siljib ketmaydi.
    """
    kb = InlineKeyboardBuilder()
    for i, d in enumerate(docs):
        mark = "☑️" if d["id"] in chosen else "⬜️"
        label = _doc_label(d["doc_type"], lang)
        kb.button(text=f"{mark} {label}", callback_data=f"cdoc:{sid}:{i}")
    kb.button(text=tr("consent.docs_confirm", lang), callback_data=f"cdok:{sid}")
    kb.adjust(1)
    return kb.as_markup()


async def _picker_session(state: FSMContext, sid: str) -> dict | None:
    """Sessiya tokeni HOZIRGI tanlovga mos kelsa — holatni qaytaradi.

    Mos kelmasa `None`: eski xabardagi tugma bosilgan yoki holat
    yo'qolgan (redis restarti). Ikkala holatda ham AMAL BAJARILMAYDI —
    ayniqsa tasdiqlash: eskirgan tugma rozilik YOZMASLIGI kerak.
    """
    data = await state.get_data()
    if not data.get("consent_sid") or data["consent_sid"] != sid:
        return None
    if not data.get("consent_cand") or not data.get("consent_docs"):
        return None
    return data


async def _finish_consent(cb: CallbackQuery, state: FSMContext, candidacy_id: str,
                          *, accept: bool, document_ids: list[str] | None = None) -> None:
    """Javobni backendga yuboradi va tugmalarni olib tashlaydi."""
    lang = await lang_of(state, cb.from_user.id)
    try:
        await api.respond_consent(
            cb.from_user.id, candidacy_id, accept=accept, document_ids=document_ids
        )
    except api.BackendError as exc:
        # 409 — eski tugma bosilgan (allaqachon javob berilgan). Matn
        # backenddan keladi, bot o'zidan to'qib chiqarmaydi.
        await cb.answer(exc.detail, show_alert=True)
        return
    key = "consent.granted" if accept else "consent.declined"
    # Tugmalar OLIB TASHLANADI: aks holda talaba qayta bosib 409 olardi.
    # `close_buttons` — rozilik ALLAQACHON yozilgan; tahrir yiqilsa (eski
    # xabar) ham tasdiq yuborilsin, talaba qayta bosmasin.
    await close_buttons(cb)
    if accept and document_ids:
        await cb.message.answer(
            tr(key, lang) + "\n" + tr("consent.docs_shared", lang, n=len(document_ids))
        )
    elif accept and document_ids is not None:
        # Tanlov ko'rsatilgan, lekin hech narsa belgilanmagan. Talaba nima
        # bo'lganini BILISHI kerak: aks holda u hujjatini ham yuborgan deb
        # o'ylab, korxona esa faqat maydonlarni ko'rardi.
        await cb.message.answer(tr(key, lang) + "\n" + tr("consent.docs_none", lang))
    else:
        await cb.message.answer(tr(key, lang))
    await state.update_data(
        consent_sid=None, consent_docs=None, consent_pick=None, consent_cand=None
    )
    await cb.answer()


@router.callback_query(F.data.startswith("cdoc:"))
async def consent_doc_toggle(cb: CallbackQuery, state: FSMContext) -> None:
    """Hujjatni tanlash/bekor qilish — klaviatura joyida yangilanadi.

    Sessiya tokeni mos kelmasa HECH NARSA qilinmaydi: aks holda eski
    taklif xabaridagi belgilash YANGI taklifning tanlovini o'zgartirib,
    eski xabarni yangi taklifning hujjatlari bilan qayta chizardi.
    """
    parts = cb.data.split(":")
    lang = await lang_of(state, cb.from_user.id)
    if len(parts) != 3:
        await cb.answer(tr("consent.docs_expired", lang), show_alert=True)
        return
    _, sid, raw_idx = parts
    data = await _picker_session(state, sid)
    if data is None or not raw_idx.isdigit() or int(raw_idx) >= len(data["consent_docs"]):
        await cb.answer(tr("consent.docs_expired", lang), show_alert=True)
        return
    docs = data["consent_docs"]
    doc_id = docs[int(raw_idx)]["id"]
    chosen = set(data.get("consent_pick") or [])
    chosen.symmetric_difference_update({doc_id})
    await state.update_data(consent_pick=sorted(chosen))
    await cb.message.edit_reply_markup(
        reply_markup=_doc_picker(sid, docs, chosen, lang)
    )
    await cb.answer()


@router.callback_query(F.data.startswith("cdok:"))
async def consent_doc_confirm(cb: CallbackQuery, state: FSMContext) -> None:
    """Tanlov tugadi — rozilik AYNAN SHU PAYTDA yoziladi.

    Nomzodlik SESSIYADAN olinadi, tugmadan emas: ikkalasi bitta
    klaviatura chizilganda BIRGA yozilgan, ya'ni "qaysi hujjatlar" va
    "qaysi taklif" bir-biridan ajralib ketolmaydi.

    Sessiya mos kelmasa rozilik YOZILMAYDI. Ilgari bu yerda holat bo'sh
    bo'lsa ham rozilik ketaverardi — talaba tasdiqlaganini o'ylab,
    aslida hech qaysi hujjat ulashilmasdi.
    """
    lang = await lang_of(state, cb.from_user.id)
    sid = cb.data.split(":", 1)[1]
    data = await _picker_session(state, sid)
    if data is None:
        await cb.answer(tr("consent.docs_expired", lang), show_alert=True)
        return
    await _finish_consent(
        cb, state, data["consent_cand"], accept=True,
        document_ids=list(data.get("consent_pick") or []),
    )


@router.callback_query(F.data.startswith("cons:"))
async def consent_answer(cb: CallbackQuery, state: FSMContext) -> None:
    """Rozilik javobi. `accept` tugma prefiksidan, mijoz yuborgan matndan emas.

    "Roziman" bosilganda rozilik DARHOL yozilmaydi: avval talaba QAYSI
    hujjatini ulashishini tanlaydi. Rozilik berish bilan "CV'mni ham
    bering" degani BIR XIL EMAS (reja §10) — ilgari hujjat ro'yxati hech
    qachon to'ldirilmasdi va korxona ko'rinishidagi "hujjatlar" bo'limi
    HAMISHA bo'sh chiqardi.

    Ulashishga yaroqli hujjati bo'lmagan talabaga qo'shimcha qadam
    KO'RSATILMAYDI — u bosadigan tugmasi yo'q ekranni ko'rardi.
    """
    _, choice, candidacy_id = cb.data.split(":", 2)
    lang = await lang_of(state, cb.from_user.id)

    if choice == "y":
        try:
            docs = [
                d for d in await api.get_documents(cb.from_user.id)
                if d.get("is_shareable")
            ]
        except api.BackendError:
            # Hujjat ro'yxati kelmasa rozilik YO'QOLMAYDI: hujjatsiz davom
            # etamiz (maydonlar baribir ulashiladi).
            docs = []
        if docs:
            # Har klaviatura — YANGI sessiya. Eski xabardagi tugma shu
            # tokenga mos kelmay qoladi va ishlamaydi (aralashish yo'q).
            sid = secrets.token_urlsafe(6)
            await state.update_data(
                consent_sid=sid,
                consent_docs=docs,
                consent_pick=[],
                consent_cand=candidacy_id,
            )
            await close_buttons(cb)
            await cb.message.answer(
                tr("consent.docs_ask", lang),
                reply_markup=_doc_picker(sid, docs, set(), lang),
            )
            await cb.answer()
            return

    await _finish_consent(cb, state, candidacy_id, accept=choice == "y")


@router.callback_query(F.data.startswith("fu:"))
async def followup_answer(cb: CallbackQuery, state: FSMContext) -> None:
    """Kuzatuv savoliga javob (reja §11).

    Token tugma PREFIKSIDAN olinadi, mijoz yuborgan matndan emas. Eski tugma
    bosilsa backend 404 beradi va bosqich O'ZGARMAYDI — xabar shu haqda.
    """
    _, choice, token = cb.data.split(":", 2)
    lang = await lang_of(state, cb.from_user.id)
    try:
        await api.answer_followup(cb.from_user.id, token, yes=choice == "y")
    except api.BackendError as exc:
        # 404 — token ishlatilgan yoki eskirgan. Sabab backenddan keladi.
        await cb.answer(exc.detail, show_alert=True)
        return
    # Tugmalar OLIB TASHLANADI: qayta bosilsa token yo'q va 404 olardi.
    await close_buttons(cb)
    await cb.message.answer(tr("followup.answer_saved", lang))
    await cb.answer()


@router.message(menu_btn("menu.followups"))
async def my_followups(msg: Message, state: FSMContext) -> None:
    """Javob kutilayotgan savollar — tugmalar bilan qayta yuboriladi.

    Nega kerak: xabar eskirib ketgan yoki o'chirilgan bo'lishi mumkin, lekin
    savol hali javobsiz. Bu yerda talaba uni qayta topadi.
    """
    try:
        rows = await api.pending_followups(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    lang = await lang_of(state, msg.from_user.id)
    if not rows:
        await msg.answer(tr("followup.none", lang))
        return
    for q in rows:
        kb = InlineKeyboardBuilder()
        kb.button(text=tr("followup.yes", lang), callback_data=f"fu:y:{q['token']}")
        kb.button(text=tr("followup.no", lang), callback_data=f"fu:n:{q['token']}")
        kb.adjust(2)
        await msg.answer(
            tr(f"followup.ask_{q['stage'].lower()}", lang,
               company=_esc(q["company"]), position=_esc(q["position"])),
            reply_markup=kb.as_markup(),
        )


@router.message(menu_btn("menu.consents"))
async def my_consents(msg: Message, state: FSMContext) -> None:
    """Berilgan roziliklar + bekor qilish tugmasi."""
    try:
        rows = await api.my_consents(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    lang = await lang_of(state, msg.from_user.id)
    active = [r for r in rows if not r["revoked_at"]]
    if not rows:
        await msg.answer(tr("consent.none", lang))
        return
    # Bekor qilinganlar ham ko'rsatiladi (tarix), lekin tugmasiz.
    for r in rows:
        scope = (
            tr("consent.scope_job", lang, job=_esc(r.get("job_title") or "—"),
               company=_esc(r.get("company_name") or "—"))
            if r["job_id"]
            else tr("consent.scope_company", lang, company=_esc(r.get("company_name") or "—"))
        )
        if r["revoked_at"]:
            await msg.answer(f"❌ {scope}\n<i>{tr('consent.revoked_at', lang)}</i>")
            continue
        kb = InlineKeyboardBuilder()
        kb.button(text=tr("consent.revoke", lang), callback_data=f"crev:{r['id']}")
        await msg.answer(f"✅ {scope}", reply_markup=kb.as_markup())
    if active:
        # OGOHLANTIRISH: bekor qilish avval yuborilganini qaytarib olmaydi.
        await msg.answer(tr("consent.revoke_warning", lang))


@router.callback_query(F.data.startswith("crev:"))
async def consent_revoke(cb: CallbackQuery, state: FSMContext) -> None:
    consent_id = cb.data.split(":", 1)[1]
    lang = await lang_of(state, cb.from_user.id)
    try:
        await api.revoke_consent(cb.from_user.id, consent_id)
    except api.BackendError as exc:
        await cb.answer(exc.detail, show_alert=True)
        return
    await close_buttons(cb)
    await cb.message.answer(tr("consent.revoked", lang))
    await cb.answer()


@router.message(menu_btn("menu.documents"))
async def my_docs(msg: Message, state: FSMContext) -> None:
    try:
        docs = await api.get_documents(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    lang = await lang_of(state, msg.from_user.id)
    if not docs:
        await msg.answer(tr("bot.docs_none", lang))
        return
    # Holat TARJIMA KALITI orqali — ilgari xom enum ("AI_VERIFIED") chiqardi.
    lines = [
        f"• {_doc_label(d['doc_type'], lang)}: <b>{tr('docstatus.' + d['status'], lang)}</b>"
        + (f"\n  {_esc(d['review_notes'])}" if d.get("review_notes") else "")
        for d in docs
    ]
    await msg.answer("\n".join(lines))


# ── Hujjat yuklash ─────────────────────────────────────────────────────

@router.message(menu_btn("menu.upload"))
async def upload_start(msg: Message, state: FSMContext) -> None:
    lang = await lang_of(state, msg.from_user.id)
    kb = InlineKeyboardBuilder()
    for value in _DOC_TYPES:
        kb.button(text=_doc_label(value, lang), callback_data=f"ut:{value}")
    kb.adjust(1)
    await state.set_state(UploadFlow.file)
    await msg.answer(tr("bot.doc_ask_type", lang), reply_markup=kb.as_markup())


@router.callback_query(UploadFlow.file, F.data.startswith("ut:"))
async def upload_type(cb: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(doc_type=cb.data.split(":", 1)[1])
    await cb.answer()
    await close_buttons(cb)
    await cb.message.answer(tr("bot.doc_ask_file", await lang_of(state, cb.from_user.id)))


@router.message(UploadFlow.file, F.document | F.photo)
async def upload_file(msg: Message, state: FSMContext, bot: Bot) -> None:
    data = await state.get_data()
    doc_type = data.get("doc_type")
    if not doc_type:
        await msg.answer(tr("bot.doc_type_first", await lang_of(state, msg.from_user.id)))
        return
    if msg.document:
        file_id = msg.document.file_id
        filename = msg.document.file_name or "document.pdf"
        mime = msg.document.mime_type or "application/pdf"
    else:
        file_id = msg.photo[-1].file_id
        filename = "photo.jpg"
        mime = "image/jpeg"
    tg_file = await bot.get_file(file_id)
    buf = await bot.download_file(tg_file.file_path)
    content = buf.read()
    try:
        doc = await api.upload_document(msg.from_user.id, doc_type, filename, content, mime)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    lang = await lang_of(state, msg.from_user.id)
    await state.clear()
    await msg.answer(
        tr("bot.doc_uploaded", lang, status=f"<b>{tr('docstatus.' + doc['status'], lang)}</b>"),
        reply_markup=MENU(lang),
    )


# ── 24/7 karyera maslahati ────────────────────────────────────────────

@router.message(menu_btn("menu.assistant"))
async def chat_start(msg: Message, state: FSMContext) -> None:
    await state.set_state(ChatFlow.active)
    await state.update_data(history=[])
    await msg.answer(tr("bot.assistant_start", await lang_of(state, msg.from_user.id)))


@router.message(Command("stop"), ChatFlow.active)
async def chat_stop(msg: Message, state: FSMContext) -> None:
    lang = await lang_of(state, msg.from_user.id)
    await state.clear()
    await msg.answer(tr("common.chat_ended", lang), reply_markup=MENU(lang))


@router.message(ChatFlow.active, F.text, not_menu)
async def chat_turn(msg: Message, state: FSMContext) -> None:
    data = await state.get_data()
    history = data.get("history", [])
    history.append({"role": "user", "content": msg.text})
    try:
        out = await api.assistant_chat(msg.from_user.id, history[-_CHAT_WINDOW:])
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    reply = out["reply"]
    history.append({"role": "assistant", "content": reply})
    await state.update_data(history=history[-_CHAT_WINDOW:])
    tail = ""
    if out.get("sources"):
        lang = await lang_of(state, msg.from_user.id)
        items = "; ".join(f"[{s['n']}] {html.escape(s['title'])}" for s in out["sources"])
        tail = "\n\n" + tr("assistant.sources", lang, items=items)
    await msg.answer(_fit_html(reply, _TG_LIMIT - len(tail)) + tail)


# ── Web uchun parol (0017) ───────────────────────────────────────────

@router.message(menu_btn("menu.web_password"))
async def web_password(msg: Message, state: FSMContext) -> None:
    """Web'ga kirish uchun parol o'rnatish havolasi.

    Parol BOTDA so'ralmaydi va yuborilmaydi (qaror D) — havola beriladi,
    parolni talaba web'da o'zi qo'yadi. Login esa uning TALABA ID si.
    """
    try:
        result = await api.bot_password_link(msg.from_user.id)
    except api.BackendError as exc:
        await msg.answer(exc.detail)
        return
    await send_secret_link(
        msg, result["detail"], result["link"], await lang_of(state, msg.from_user.id)
    )


# ── Til ──────────────────────────────────────────────────────────────

@router.message(menu_btn("menu.language"))
async def language_menu(msg: Message) -> None:
    kb = InlineKeyboardBuilder()
    for code, label in (("UZ", "O'zbekcha"), ("RU", "Русский"), ("EN", "English")):
        kb.button(text=label, callback_data=f"lang:{code}")
    kb.adjust(3)
    await msg.answer("Til / Язык / Language:", reply_markup=kb.as_markup())


@router.callback_query(F.data.startswith("lang:"))
async def set_language(cb: CallbackQuery, state: FSMContext) -> None:
    code = cb.data.split(":", 1)[1]
    try:
        await api.set_language(cb.from_user.id, code)
    except api.BackendError as exc:
        await cb.answer(exc.detail, show_alert=True)
        return
    # `lang_of` avval FSM keshini o'qiydi: kesh yangilanmasa keyingi javoblar
    # eski tilda kelardi. Menyu ham qayta yuboriladi — tugmalar yangi tilda.
    await state.update_data(language=code)
    await cb.answer("✅", show_alert=False)
    await close_buttons(cb)
    await cb.message.answer(tr("bot.lang_set", code), reply_markup=MENU(code))
