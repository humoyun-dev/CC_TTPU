"""Arizalar qamrovi — bosh sahifa analitikasi (egasi, 2026-10-05).

Namuna — "So'rovnoma tahlili" ekrani: jami talabalar, ishtirok etganlar va
qamrov, kurslar kesimida, yo'nalishlar bo'yicha batafsil, AI xulosa. Bu
yerda "ishtirok" — tanlangan o'quv yilida bandlik arizasini YUBORGAN talaba
(qoralama sanalmaydi).

Manbalar ataylab har xil va javobda nomlanadi:
  - **Jami** — dekanat reestri (`student_registry`, faol qatorlar). Reestrdagi
    kurs import SANASIDAGI o'quv yiliga nisbatan cohort'ga aylanadi (qaror
    KQ) va tanlangan yil uchun qayta hisoblanadi — ariza berganlar kursi
    bilan bir xil qoida. Ilgari xom `course_year` olinardi: o'tgan yilni
    tanlasa ham bugungi reestr kursi chiqardi, ya'ni surat va maxraj
    boshqa-boshqa kogorta edi. O'sha yili hali o'qimaganlar (kurs < 1) va
    reestr bo'yicha bitirib ketganlar sanalmaydi. Bitirganlar reestrda yo'q —
    ularning "jami"si `None` (noma'lum, 0 emas).
  - **Umumiy qamrov** — faqat hozirgi talabalar (1–4-kurs va kursi
    noma'lum): bitirganlar maxrajda yo'q, suratga ham qo'shilmaydi.
  - **Ro'yxatdan o'tgan** — tizimdagi talaba (arxivlanmagan), o'quv yili
    oxirigacha yaratilgan.
  - **Ariza berdi** — o'quv yili ichida (1-sentabr, Toshkent) yuborilgan
    ariza egalari. Kurs O'SHA o'quv yili uchun hisoblanadi (0023 qoidasi),
    ya'ni o'tgan yilni tanlasa talaba o'sha yilgi kursida turadi.

PII CHIQMAYDI: faqat sonlar va yo'nalish nomlari. AI xulosaga arizalarning
erkin matni ketadi — telefon, pochta, ID va talabaning o'z ismi olib
tashlanadi; kim yozgani yuborilmaydi (AI siyosati: mazmun, muallif emas).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import and_, case, func, literal, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_pipeline.factory import get_ai_provider
from app.ai_pipeline.pii_masker import scrub_text
from app.ai_pipeline.schemas import ChatMessage
from app.core import academic
from app.core.academic import TZ
from app.core.i18n import t
from app.models.catalog import CatalogItem
from app.models.enums import RequestStatus
from app.models.placement import EmploymentRequest
from app.models.registry import StudentRegistryEntry
from app.models.student import Student

logger = logging.getLogger("ttpu.coverage")

COURSES = (1, 2, 3, 4, academic.GRADUATED)
# AI'ga ketadigan matnlar chegarasi: eng yangi arizalar; har biri qisqartiriladi.
_INSIGHT_MAX = 300
_INSIGHT_CHARS = 300


def _window(year: int) -> tuple[datetime, datetime]:
    """O'quv yili: 1-sentabr 00:00 (Toshkent) dan keyingi 1-sentabrgacha."""
    return datetime(year, 9, 1, tzinfo=TZ), datetime(year + 1, 9, 1, tzinfo=TZ)


def _course_at(year: int):
    """`Student.course_year` bilan bir xil qoida, lekin TANLANGAN o'quv yili uchun."""
    diff = literal(year) - Student.cohort_year + 1
    return case(
        (Student.cohort_year.is_(None), None),
        else_=func.greatest(1, func.least(diff, academic.GRADUATED)),
    )


def _submitted(year: int):
    start, end = _window(year)
    return and_(
        EmploymentRequest.status != RequestStatus.DRAFT,
        EmploymentRequest.submitted_at >= start,
        EmploymentRequest.submitted_at < end,
    )


def _pct(part: int, whole: int | None) -> float | None:
    return round(part * 100 / whole, 1) if whole else None


async def _years(db: AsyncSession, current: int, year: int) -> list[int]:
    """Tanlov uchun o'quv yillari: ariza yuborilgan har yil + joriy + tanlangan.

    Sentabrda boshlanadigan yil = Toshkent vaqtidan 8 oy ayirilgandagi yil.
    """
    shifted = func.timezone("Asia/Tashkent", EmploymentRequest.submitted_at) - text("interval '8 months'")
    found = (
        await db.execute(
            select(func.distinct(func.extract("year", shifted)))
            .where(EmploymentRequest.status != RequestStatus.DRAFT, EmploymentRequest.submitted_at.is_not(None))
        )
    ).scalars()
    return sorted({int(y) for y in found} | {current, year}, reverse=True)


async def coverage(db: AsyncSession, *, year: int | None, lang: str) -> dict:
    current = academic.academic_year()
    year = current if year is None else year
    _, end = _window(year)
    course = _course_at(year).label("course")

    active = StudentRegistryEntry.is_active.is_(True)
    # Reestr qatorining TANLANGAN yildagi kursi: y − import o'quv yili + kurs.
    import_year = func.extract(
        "year", func.timezone("Asia/Tashkent", StudentRegistryEntry.created_at) - text("interval '8 months'")
    )
    reg_course = literal(year) - import_year + StudentRegistryEntry.course_year
    registry = {
        (int(c) if c is not None else None): n
        for c, n in (
            await db.execute(
                select(reg_course.label("c"), func.count())
                .where(
                    active,
                    StudentRegistryEntry.course_year.is_(None)
                    | reg_course.between(1, academic.PROGRAM_YEARS),
                )
                .group_by("c")
            )
        ).all()
    }
    registry_updated = await db.scalar(select(func.max(StudentRegistryEntry.created_at)).where(active))

    # (kurs, yo'nalish) -> son. Kurs ham, yo'nalish ham talabaning BITTA
    # xususiyati, ya'ni yo'nalishlar yig'indisi kursdagi noyob talabaga teng.
    registered = (
        await db.execute(
            select(course, Student.program_id, func.count(Student.id))
            .where(Student.archived_at.is_(None), Student.created_at < end)
            .group_by(course, Student.program_id)
        )
    ).all()
    applied = (
        await db.execute(
            select(course, Student.program_id, EmploymentRequest.type, func.count(EmploymentRequest.id))
            .select_from(EmploymentRequest)
            .join(Student, Student.id == EmploymentRequest.student_id)
            .where(_submitted(year))
            .group_by(course, Student.program_id, EmploymentRequest.type)
        )
    ).all()

    cells: dict = {}

    def cell(c, pid) -> dict:
        return cells.setdefault((c, pid), {"registered": 0, "requests": 0, "by_type": {}})

    for c, pid, n in registered:
        cell(c, pid)["registered"] = n
    # Noyob ariza beruvchi alohida so'raladi: turlar bo'yicha sanalsa, ikki
    # turdagi arizasi bor talaba ikki marta tushardi.
    distinct_applicants = dict(
        ((c, pid), n)
        for c, pid, n in (
            await db.execute(
                select(course, Student.program_id, func.count(func.distinct(Student.id)))
                .select_from(EmploymentRequest)
            .join(Student, Student.id == EmploymentRequest.student_id)
                .where(_submitted(year))
                .group_by(course, Student.program_id)
            )
        ).all()
    )
    for c, pid, rtype, n in applied:
        x = cell(c, pid)
        x["requests"] += n
        x["by_type"][rtype.value] = x["by_type"].get(rtype.value, 0) + n

    labels = {
        p.id: p.label(lang)
        for p in (
            await db.execute(select(CatalogItem).where(CatalogItem.id.in_({pid for _, pid in cells})))
        ).scalars()
    } if cells else {}

    rows = []
    for c in (*COURSES, None):
        progs = []
        for (cc, pid), x in cells.items():
            if cc != c:
                continue
            progs.append({
                "program_id": str(pid),
                "label": labels.get(pid, "—"),
                "registered": x["registered"],
                "applicants": distinct_applicants.get((cc, pid), 0),
                "requests": x["requests"],
                "by_type": x["by_type"],
            })
        progs.sort(key=lambda p: (-p["applicants"], -p["registered"], p["label"]))
        total = None if c == academic.GRADUATED else registry.get(c, 0)
        applicants = sum(p["applicants"] for p in progs)
        by_type: dict[str, int] = {}
        for p in progs:
            for k, n in p["by_type"].items():
                by_type[k] = by_type.get(k, 0) + n
        row = {
            "course": c,
            "total": total,
            "registered": sum(p["registered"] for p in progs),
            "applicants": applicants,
            "requests": sum(p["requests"] for p in progs),
            # Kursi noma'lum qatorda reestr va tizim — bog'lanmagan to'plamlar.
            "coverage": _pct(applicants, total) if c is not None else None,
            "by_type": by_type,
            "programmes": progs,
        }
        # Kursi noma'lum qator faqat ichida nimadir bo'lsa.
        if c is not None or row["total"] or row["registered"] or row["applicants"]:
            rows.append(row)

    registry_total = sum(registry.values())
    applicants = sum(r["applicants"] for r in rows)
    current_students = sum(r["applicants"] for r in rows if r["course"] != academic.GRADUATED)
    return {
        "year": year,
        "current_year": current,
        "years": await _years(db, current, year),
        "registry_updated_at": registry_updated.isoformat() if registry_updated else None,
        "kpi": {
            "registry_total": registry_total,
            "registered": sum(r["registered"] for r in rows),
            "applicants": applicants,
            "requests": sum(r["requests"] for r in rows),
            "applicants_students": current_students,
            "coverage": _pct(current_students, registry_total),
        },
        "courses": rows,
    }


# ── AI xulosa ──────────────────────────────────────────────────────────────

_PROMPT = (
    "Quyida TTPU talabalarining bandlik bo'limiga yuborgan arizalaridagi erkin matnlar "
    "(qiziqishlar va izohlar) berilgan. Har qator: [ariza turi] matn. JOB — ish, "
    "INTERNSHIP — amaliyot, TRAINEESHIP — stajirovka.\n\n{rows}\n\n"
    "Vazifa: asosiy mavzularni aniqlang va har biriga nechta ariza tegishli ekanini "
    "sanang (eng ko'pi bilan 6 ta mavzu); umumiy xulosa bering (2–4 gap); bandlik bo'limi "
    "uchun 3–5 ta amaliy tavsiya bering. Faqat matnda bor narsaga tayaning, shaxslarni "
    "aniqlashga urinmang. Javobni FAQAT JSON ko'rinishida bering, boshqa matnsiz: "
    '{{"summary": "...", "themes": [{{"title": "...", "count": 0}}], "recommendations": ["..."]}}'
)


def _strip_names(body: str, *names: str | None) -> str:
    for name in names:
        if name and len(name) > 1:
            body = re.sub(re.escape(name), "[ISM]", body, flags=re.IGNORECASE)
    return body


def _parse(raw: str) -> dict:
    """Model JSON qaytarishi kerak; qaytarmasa matnning o'zi xulosa bo'ladi."""
    try:
        data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
        themes = [
            {"title": str(x["title"]), "count": int(x.get("count") or 0)}
            for x in data.get("themes") or []
            if isinstance(x, dict) and x.get("title")
        ]
        return {
            "summary": str(data.get("summary") or "").strip() or None,
            "themes": themes,
            "recommendations": [str(r) for r in data.get("recommendations") or [] if r],
        }
    except (ValueError, TypeError, KeyError):
        return {"summary": raw.strip()[:2000] or None, "themes": [], "recommendations": []}


async def insight(db: AsyncSession, *, year: int | None, lang: str) -> dict:
    year = academic.academic_year() if year is None else year
    found = (
        await db.execute(
            select(
                EmploymentRequest.type, EmploymentRequest.interests, EmploymentRequest.note,
                Student.first_name, Student.last_name,
            )
            .select_from(EmploymentRequest)
            .join(Student, Student.id == EmploymentRequest.student_id)
            .where(
                _submitted(year),
                (EmploymentRequest.interests.is_not(None)) | (EmploymentRequest.note.is_not(None)),
            )
            .order_by(EmploymentRequest.submitted_at.desc())
            .limit(_INSIGHT_MAX)
        )
    ).all()
    rows = []
    for rtype, interests, note, first, last in found:
        body = " / ".join(x.strip() for x in (interests, note) if x and x.strip())
        if body:
            body = scrub_text(_strip_names(body, first, last))[:_INSIGHT_CHARS]
            rows.append(f"- [{rtype.value}] {body}")
    result = {"year": year, "sample_size": len(rows), "summary": None, "themes": [], "recommendations": []}
    if not rows:
        return result
    try:
        raw = await get_ai_provider().chat(
            messages=[ChatMessage(role="user", content=_PROMPT.format(rows="\n".join(rows)))],
            system=None, language=lang, temperature=0.2,
        )
    except Exception as exc:  # noqa: BLE001 — byudjet, tarmoq: xodimga tushunarli 503
        logger.warning("arizalar AI xulosasi xatosi: %s", exc)
        raise HTTPException(status_code=503, detail=t("insight.unavailable")) from exc
    return {**result, **_parse(raw)}

