"""Korxona havolasi — AUTENTIFIKATSIYASIZ yo'llar (reja §10).

Bu routerda `Depends(get_current_user)` YO'Q va bu ataylab: korxona uchun
akkaunt tizimi birinchi relizga kirmaydi. Kirish kaliti — havoladagi token.

LEKIN: "parolsiz" degani "tekshiruvsiz" degani emas. Har bir yo'l
`employer_link_service` orqali to'rt tekshiruvdan o'tadi (havola, a'zolik,
taqdim etish holati, JORIY rozilik) va har urinish — muvaffaqiyatli ham,
bloklangan ham — jurnalga yoziladi.

RAD ETISH JAVOBLARI BIR XIL: nomzod a'zo emasmi, taqdim etilmaganmi yoki
roziligi bekor qilinganmi — korxona buni BILMAYDI, hammasi 404. Aniq sabab
FAQAT jurnalda (`EmployerAccessLog.outcome`), ya'ni markaz ko'radi.

HUJJATLAR OQIMI ILOVA ORQALI: presigned URL BERILMAYDI. Sabab — reja §10
"fayllar public storage orqali chetlab o'tilmasin" va "har amal joriy
rozilikni qayta tekshirsin": bir marta berilgan presigned havola rozilik
bekor qilingandan keyin ham ishlab turardi.
"""
from __future__ import annotations

import html
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit, storage
from app.core.academic import TZ
from app.core.config import settings
from app.core.database import get_db
from app.core.i18n import normalize_lang, t
from app.models.enums import AccessAction, UserLanguage
from app.schemas.employer import EmployerViewOut, InterestIn, InterestOut
from app.schemas.hiring import FeedbackIn, FeedbackRecorded
from app.services import employer_link_service as links

async def _rate_limit(token: str, request: Request) -> None:
    """Havola bo'yicha so'rov cheklovi.

    ROUTER DARAJASIDA (endpoint'da emas): bu routerga keyin qo'shilgan
    har qanday yo'l cheklovni AVTOMATIK oladi. Endpoint'ga qo'ysak, yangi
    yo'l yozgan odam uni unutishi mumkin edi va aynan shu yo'l himoyasiz
    qolardi.

    Kalit — tokenning `token_prefix` bilan bir xil BOSHLANG'ICH 12 belgisi.
    Butun token Redis kalitiga YOZILMAYDI: u parolga teng va Redis
    dumpi/loglarida qolib ketmasligi kerak. Prefiks esa bazada ham ochiq
    saqlanadi (havolani identifikatsiyalash uchun).

    IP bo'yicha ALOHIDA cheklov YO'Q: bir korxonaning butun ofisi bitta
    NAT ortida bo'lishi mumkin va ular bir-birini bloklab qo'yardi.
    Nishon — havola, IP emas.
    """
    ok = await ratelimit.hit(
        "employer_token",
        token[:12],
        limit=settings.EMPLOYER_RATE_LIMIT,
        window_seconds=settings.EMPLOYER_RATE_WINDOW_SECONDS,
    )
    if not ok:
        # 429 + `Retry-After`: korxona qachon qayta urinishini BILADI.
        raise HTTPException(
            status_code=429,
            detail=t("employer.rate_limited", normalize_lang(
                request.headers.get("accept-language")
            )),
            headers={"Retry-After": str(settings.EMPLOYER_RATE_WINDOW_SECONDS)},
        )


_EXT = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}


def _doc_label(doc_type: str, lang: UserLanguage) -> str:
    """`RESUME_CV` -> "Resume (CV)" — ilgari korxona xom kodni ko'rardi."""
    text = t(f"doctype.{doc_type}", lang)
    return text[:1].upper() + text[1:]


def _local_date(moment, lang: UserLanguage) -> str:
    """Toshkent sanasi, admin panel bilan BIR XIL: uz/ru `14.10.2026`, en `14/10/2026`.

    Ilgari UTC `.date()` edi — Toshkentda yarim tundan keyin tugaydigan havola
    korxonaga bir kun OLDIN tugayotgandek ko'rinardi (admin 14.10, korxona 13.10).
    """
    d = moment.astimezone(TZ)
    return d.strftime("%d/%m/%Y" if lang is UserLanguage.EN else "%d.%m.%Y")


router = APIRouter(dependencies=[Depends(_rate_limit)])

DB = Annotated[AsyncSession, Depends(get_db)]
UA = Annotated[str | None, Header(alias="User-Agent")]

# Korxonaga ketadigan YAGONA rad etish matni. Sabab ajratilmaydi.
#
# `@` bilan boshlanadi: bu MATN emas, TARJIMA KALITI. Xato javobini
# renderlaydigan handler (`main.py`) uni `Accept-Language` bo'yicha
# tarjima qiladi — sahifaning qolgan qismi bilan BIR XIL tilda bo'lsin.
_NOT_FOUND = "@employer.not_found"


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


@router.get("/{token}", response_model=EmployerViewOut)
async def employer_view(
    token: str,
    request: Request,
    db: DB,
    user_agent: UA = None,
    accept_language: Annotated[str | None, Header()] = None,
    accept: Annotated[str | None, Header()] = None,
) -> EmployerViewOut | Response:
    """Taqdim etilgan nomzodlar ro'yxati.

    Roziligi bekor qilingan nomzod ro'yxatdan TUSHADI (reja §10 qabul
    mezoni) va "bekor qilindi" deb ham yozilmaydi — bu ham ma'lumot.
    """
    link = await links.resolve(db, token)
    candidates = await links.visible_candidates(db, link)
    links.record(
        db, link, AccessAction.VIEW, ip=_ip(request), user_agent=user_agent,
        target_type="candidate_list", target_id=str(link.candidate_list_id),
    )
    await db.commit()

    clist = link.candidate_list
    lang = normalize_lang(accept_language)
    view = EmployerViewOut(
        company_name=clist.company.name,
        list_title=clist.title,
        job_title=clist.job.title if clist.job else None,
        shared_at=clist.shared_at,
        expires_at=link.expires_at,
        candidates=candidates,
        disclaimer=t("employer.disclaimer", lang),
    )
    # Brauzer HTML so'raydi, API mijozi JSON. `*/*` (curl, testlar) — JSON:
    # standart javob mashina o'qiydigan bo'lib qolsin.
    if "text/html" in (accept or ""):
        return Response(
            content=_page_html(token, view, lang),
            media_type="text/html; charset=utf-8",
            # Havola ortidagi ma'lumot PII — hech qanday keshda qolmasin.
            headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow"},
        )
    return view


@router.get("/{token}/candidates/{student_id}/documents/{document_id}")
async def employer_document(
    token: str,
    student_id: uuid.UUID,
    document_id: uuid.UUID,
    request: Request,
    db: DB,
    user_agent: UA = None,
) -> Response:
    """Hujjatni ILOVA ORQALI uzatadi (presigned URL emas).

    Reja §10: faqat xodim tasdiqlagan va SHU korxonaga ulashishga rozilik
    berilgan hujjat ochiladi. `document_id` ni almashtirish ishlamaydi:
    hujjat rozilikdagi ro'yxatda va AYNAN shu talabaga tegishli bo'lishi
    tekshiriladi.
    """
    link = await links.resolve(db, token)
    doc, deny = await links.document_or_deny(db, link, student_id, document_id)
    if deny is not None:
        links.record(
            db, link, AccessAction.DOWNLOAD, target_type="document",
            target_id=str(document_id), ip=_ip(request), user_agent=user_agent,
            outcome=deny,
        )
        await db.commit()
        # Sabab korxonaga AYTILMAYDI — u faqat jurnalda.
        raise HTTPException(status_code=404, detail=_NOT_FOUND)

    links.record(
        db, link, AccessAction.DOWNLOAD, target_type="document",
        target_id=str(document_id), ip=_ip(request), user_agent=user_agent,
    )
    await db.commit()

    data = storage.get_document_bytes(storage.object_key(doc.file_path))
    # Kengaytma HAQIQIY turdan (yuklashda magic-byte bo'yicha aniqlangan).
    # Ilgari har fayl `RESUME_CV.bin` bo'lib yuklanardi — korxona xodimining
    # kompyuteri uni PDF sifatida ochmasdi.
    ext = _EXT.get(doc.content_type or "", "bin")
    return Response(
        content=data,
        media_type=doc.content_type or "application/octet-stream",
        headers={
            # `attachment`: brauzerda ochilmasin, yuklab olinsin. PDF ichidagi
            # JS yoki tashqi havolalar sahifa kontekstida ishlamasligi uchun.
            "Content-Disposition": f'attachment; filename="{doc.doc_type.value}.{ext}"',
            # Kesh YO'Q: rozilik bekor qilinsa keyingi so'rov to'xtashi kerak,
            # brauzer keshidan ochilib ketmasin.
            "Cache-Control": "no-store",
        },
    )


@router.post(
    "/{token}/candidates/{student_id}/interest", response_model=InterestOut
)
async def employer_interest(
    token: str,
    student_id: uuid.UUID,
    payload: InterestIn,
    request: Request,
    db: DB,
    user_agent: UA = None,
    accept_language: Annotated[str | None, Header()] = None,
) -> InterestOut:
    """Korxona nomzodga qiziqish bildiradi.

    Bu HOLATNI O'ZGARTIRMAYDI: nomzodlik bosqichini faqat xodim qo'lda qayd
    etadi (reja §9). Qiziqish — signal, qaror emas; aks holda tashqi tomon
    tizimning biznes holatini boshqarib ketardi.
    """
    link = await links.resolve(db, token)
    _consent, deny = await links.candidate_access(db, link, student_id)

    links.record(
        db, link, AccessAction.INTEREST, target_type="student",
        target_id=str(student_id), ip=_ip(request), user_agent=user_agent,
        outcome=deny,
    )
    # Xodimga xabar: qiziqish bildirilgani ish signali.
    if deny is None:
        await _notify_owner(db, link, student_id)
    await db.commit()

    if deny is not None:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    lang = normalize_lang(accept_language)
    return InterestOut(recorded=True, message=t("employer.interest_recorded", lang))


@router.post(
    "/{token}/candidates/{student_id}/feedback", response_model=FeedbackRecorded
)
async def employer_feedback(
    token: str,
    student_id: uuid.UUID,
    payload: FeedbackIn,
    request: Request,
    db: DB,
    accept_language: Annotated[str | None, Header()] = None,
) -> FeedbackRecorded:
    """Korxona nomzod haqida FIKR yuboradi (4-bosqich): qaror, sabab, izoh, qulay vaqt.

    `interest` kabi HOLATNI O'ZGARTIRMAYDI — fikr koordinatorga ish bo'lib
    qaytadi (ish joyi + xabar), bosqichni xodim qayd etadi. Tekshiruvlar
    boshqa korxona yo'llari bilan BIR XIL (a'zolik, taqdim etish, rozilik),
    rad etish javobi ham bir xil 404.
    """
    from app.services import hiring_service

    link = await links.resolve(db, token)
    member, deny = await links.member_access(db, link, student_id)
    if deny is not None:
        links.record(
            db, link, AccessAction.INTEREST, target_type="student",
            target_id=str(student_id), ip=_ip(request), outcome=deny,
        )
        await db.commit()
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    await hiring_service.add_feedback(db, link, member, payload)
    await db.commit()
    lang = normalize_lang(accept_language)
    return FeedbackRecorded(recorded=True, message=t("employer.feedback_recorded", lang))


async def _notify_owner(db: AsyncSession, link, student_id: uuid.UUID) -> None:
    """Ro'yxat egasiga xabar — outbox orqali (commitdan keyin yetkaziladi)."""
    from app.models.enums import NotificationChannel
    from app.models.user import User
    from app.services import outbox_service

    owner_id = link.candidate_list.owner_id
    if owner_id is None:
        return
    owner = await db.get(User, owner_id)
    if owner is None:
        return
    channel = (
        NotificationChannel.TELEGRAM if owner.telegram_id else NotificationChannel.EMAIL
    )
    await outbox_service.enqueue(
        db,
        channel=channel,
        recipient_user_id=owner.id,
        template_key="notify.employer_interest",
        # Bitta korxona bitta nomzodga bir marta qiziqish bildirsa bitta
        # xabar. Takroriy bosish yangi xabar YARATMAYDI (reja §9).
        dedup_key=f"interest:{link.id}:{student_id}",
        payload={"company": link.candidate_list.company.name},
        language=owner.language,
    )


# ── Korxona sahifasi (HTML) ───────────────────────────────────────────────
#
# Nega alohida frontend emas: korxona uchun akkaunt tizimi yo'q, sahifa BITTA
# va u faqat havola egasiga ko'rinadi. Uchinchi Vite ilovasi (build, deploy,
# CI) shu bitta sahifa uchun ortiqcha bo'lardi.
#
# Nega Jinja2 emas: bitta sahifa uchun yangi bog'liqlik qo'shilmaydi. Barcha
# qiymatlar `_e()` (html.escape) dan o'tadi — dosye PDF'ida ham aynan shu
# naqsh ishlatilgan (`dossier_service._e`). Bu YAGONA himoya, shuning uchun
# quyidagi shablonda `{...}` ichiga xom qiymat QO'YILMAYDI.

# Maydonlar TARTIBI (matni emas): yorliqlar `employer.field.*` kalitlaridan
# olinadi.
#
# Ilgari bu yerda qattiq O'ZBEKCHA matn turardi, sahifadagi ogohlantirish
# esa `Accept-Language` bo'yicha tarjima qilinardi — natijada ruscha yoki
# inglizcha brauzerda ARALASH TILLI sahifa chiqardi (brauzer sinovida
# aniqlandi: o'zbekcha jadval + inglizcha ogohlantirish).
_FIELD_ORDER = (
    "name",
    "student_id_number",
    "program",
    "current_gpa",
    "graduation_year",
    "language_level",
    "verified_skills",
)


def _e(value: object) -> str:
    """HTML-escape. Talaba ismi va korxona nomi foydalanuvchi kiritgan matn."""
    return html.escape("" if value is None else str(value), quote=True)


def _field_value(key: str, value: object) -> str:
    if key == "verified_skills":
        return _e(", ".join(value or []) or "—")  # type: ignore[arg-type]
    return _e("—" if value in (None, "") else value)


def _candidate_html(token: str, cand: dict, lang: UserLanguage) -> str:
    sid = cand.get("student_id", "")
    rows = "".join(
        f"<tr><th>{_e(t(f'employer.field.{key}', lang))}</th>"
        f"<td>{_field_value(key, cand[key])}</td></tr>"
        for key in _FIELD_ORDER
        if key in cand
    )
    docs = cand.get("documents") or []
    if docs:
        doc_html = "".join(
            f'<li><a href="/api/v1/employer/{_e(token)}/candidates/{_e(sid)}'
            f'/documents/{_e(d["id"])}">{_e(_doc_label(d["doc_type"], lang))}</a></li>'
            for d in docs
        )
        doc_block = (
            f"<p class=lbl>{_e(t('employer.documents', lang))}</p>"
            f"<ul class=docs>{doc_html}</ul>"
        )
    else:
        # Reja §10: birinchi relizda roziliksiz asl CV ochilmaydi. Sababni
        # AYTAMIZ — aks holda korxona "tizim buzuq" deb o'ylardi.
        doc_block = f"<p class=note>{_e(t('employer.no_documents', lang))}</p>"
    return (
        f'<article class=card data-sid="{_e(sid)}">'
        f"<table>{rows}</table>{doc_block}"
        f"{_status_html(cand, lang)}{_feedback_form(lang)}</article>"
    )


# Korxona tanlaydigan rad sabablari — `candidacy_service.REASON_CODES` ning
# korxonaga TEGISHLI qismi (talaba tomonidagi "boshqa taklif", "o'qish" emas).
_EMPLOYER_REASONS = (
    "SKILLS_GAP", "EXPERIENCE", "LANGUAGE", "EDUCATION", "POSITION_FILLED",
    "SALARY", "LOCATION", "SCHEDULE", "OTHER",
)
_DECISIONS = ("INTERVIEW", "INTERESTED", "NOT_NOW", "REJECTED")


def _status_html(cand: dict, lang: UserLanguage) -> str:
    """Korxonaning o'zi yuborgan oxirgi fikr va kelishilgan suhbat (4-bosqich)."""
    parts = []
    fb = cand.get("feedback")
    if fb:
        decision = t("feedback.decision." + fb["decision"], lang)
        parts.append(
            f"<p class=note>{_e(t('employer.last_feedback', lang))}: "
            f"<b>{_e(decision)}</b></p>"
        )
    iv = cand.get("interview")
    if iv:
        from app.services.hiring_service import local_time
        from datetime import datetime

        when = local_time(datetime.fromisoformat(iv["scheduled_at"]))
        where = iv.get("location") or t(f"interview.format.{iv['format']}", lang)
        parts.append(
            f"<p class=note>{_e(t('employer.interview_at', lang))}: "
            f"<b>{_e(when)}</b> · {_e(where)}</p>"
        )
    return "".join(parts)


def _feedback_form(lang: UserLanguage) -> str:
    decisions = "".join(
        f'<option value="{d}">{_e(t(f"feedback.decision.{d}", lang))}</option>'
        for d in _DECISIONS
    )
    reasons = "".join(
        f'<option value="{r}">{_e(t(f"reason.{r}", lang))}</option>' for r in _EMPLOYER_REASONS
    )
    return (
        "<form class=fb onsubmit=\"return send(event, this)\">"
        f"<p class=lbl>{_e(t('employer.feedback_title', lang))}</p>"
        f"<select name=decision onchange=\"toggle(this)\">{decisions}</select>"
        f"<select name=reason_code hidden><option value=''>"
        f"{_e(t('employer.reason_pick', lang))}</option>{reasons}</select>"
        f"<input name=proposed_times maxlength=500 "
        f"placeholder=\"{_e(t('employer.proposed_times', lang))}\">"
        f"<textarea name=comment maxlength=1000 rows=2 "
        f"placeholder=\"{_e(t('employer.comment', lang))}\"></textarea>"
        f"<button class=btn>{_e(t('employer.feedback_send', lang))}</button>"
        "<span class=msg></span></form>"
    )


def _page_html(token: str, view: EmployerViewOut, lang: UserLanguage) -> str:
    cards = "".join(
        _candidate_html(token, c, lang) for c in view.candidates
    ) or f"<p class=note>{_e(t('employer.no_candidates', lang))}</p>"
    job = f" · {_e(view.job_title)}" if view.job_title else ""
    return f"""<!doctype html>
<html lang={lang.value.lower()}><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<meta name=robots content="noindex,nofollow">
<title>TTPU — nomzodlar</title>
<style>
:root{{--ink:#0f172a;--muted:#64748b;--line:#e2e8f0;--bg:#f8fafc;--brand:#1f3b73}}
*{{box-sizing:border-box}}
body{{margin:0;padding:24px 16px;font:15px/1.5 system-ui,sans-serif;color:var(--ink);background:var(--bg)}}
main{{max-width:760px;margin:0 auto}}
h1{{font-size:20px;margin:0 0 4px}}
.sub{{color:var(--muted);font-size:13px;margin:0 0 16px}}
.warn{{border:1px solid #fcd34d;background:#fffbeb;border-radius:10px;padding:12px;font-size:13px;margin:0 0 20px}}
.card{{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px;margin:0 0 12px}}
table{{width:100%;border-collapse:collapse;font-size:14px}}
th{{text-align:left;color:var(--muted);font-weight:500;width:40%;padding:3px 0;vertical-align:top}}
td{{padding:3px 0}}
.lbl{{color:var(--muted);font-size:12px;margin:10px 0 2px}}
.docs{{margin:0;padding-left:18px;font-size:14px}}
.note{{color:var(--muted);font-size:13px;margin:10px 0 0}}
.btn{{margin-top:12px;padding:7px 14px;border:1px solid var(--brand);background:var(--brand);color:#fff;border-radius:8px;font-size:14px;cursor:pointer}}
.btn:disabled{{opacity:.5;cursor:default}}
.msg{{margin-left:10px;font-size:13px;color:var(--muted)}}
.fb{{margin-top:12px;display:flex;flex-wrap:wrap;gap:8px;align-items:center}}
.fb .lbl{{width:100%;margin:0}}
.fb select,.fb input,.fb textarea{{font:inherit;font-size:14px;padding:6px 8px;border:1px solid var(--line);border-radius:8px;background:#fff}}
.fb input,.fb textarea{{flex:1 1 220px}}
.fb .btn{{margin-top:0}}
</style></head><body><main>
<h1>{_e(view.company_name)}</h1>
<p class=sub>{_e(view.list_title)}{job} · {_e(t('employer.link_expires', lang))}: {_e(_local_date(view.expires_at, lang))}</p>
<p class=warn>{_e(view.disclaimer)}</p>
{cards}
</main>
<script>
// Korxona fikri — JSON POST (4-bosqich). Framework kerak emas: bitta forma.
function toggle(sel) {{
  // Rad etishda SABAB majburiy (server ham tekshiradi) — maydon shu payt chiqadi.
  const r = sel.form.reason_code;
  r.hidden = sel.value !== 'REJECTED'; r.required = !r.hidden;
  sel.form.proposed_times.hidden = sel.value !== 'INTERVIEW';
}}
async function send(ev, form) {{
  ev.preventDefault();
  const btn = form.querySelector('button'), msg = form.querySelector('.msg');
  const sid = form.closest('.card').dataset.sid;
  const body = {{decision: form.decision.value}};
  if (form.reason_code.value) body.reason_code = form.reason_code.value;
  if (form.comment.value.trim()) body.comment = form.comment.value.trim();
  if (form.proposed_times.value.trim()) body.proposed_times = form.proposed_times.value.trim();
  btn.disabled = true; msg.textContent = '...';
  try {{
    const r = await fetch(location.pathname + '/candidates/' + sid + '/feedback',
      {{method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify(body)}});
    const d = await r.json().catch(() => ({{}}));
    // Xatoni YASHIRMAYMIZ: 404 kelsa nomzod endi ko'rinmaydi (rozilik bekor
    // qilingan bo'lishi mumkin) va korxona buni bilishi kerak.
    msg.textContent = r.ok ? (d.message || 'OK')
      : (typeof d.detail === 'string' ? d.detail : 'xatolik');
    btn.disabled = false;
  }} catch (e) {{
    msg.textContent = 'tarmoq xatosi'; btn.disabled = false;
  }}
  return false;
}}
document.querySelectorAll('form.fb select[name=decision]').forEach(toggle);
</script></body></html>"""
