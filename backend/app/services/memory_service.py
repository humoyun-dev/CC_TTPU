"""Talaba xotirasi (qaror LF): suhbatning ixcham tuzilgan xulosasi.

To'liq suhbat SAQLANMAYDI. Har `career` chat so'rovi YANGI juftlikni
(talaba xabari + javob) buferga qo'shadi; buferda `MEMORY_EVERY` talaba xabari
bo'lsa commit'dan keyin fon vazifasi buferdagi xabarlar bilan xulosani
yangilaydi (yengil zanjir, qaror LD) va faqat o'zi qamragan xabarlarni
buferdan olib tashlaydi. Bufer suhbatlararo yashaydi — suhbat oxiridagi 1–2
xabar ham keyingi xulosaga kiradi. Xulosa YANGI bo'lsa (bufer kichik) chat faqat
oxirgi `MEMORY_WINDOW` xabarni yuboradi — eskisini xulosa qamraydi (arzonroq).
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_pipeline.factory import get_ai_provider
from app.ai_pipeline.pii_masker import (
    build_anon_token,
    mask_job_context,
    mask_student_profile,
    scrub_text,
    strip_names,
)
from app.ai_pipeline.prompts.assistant import MEMORY_SYSTEM, memory_update_prompt
from app.ai_pipeline.schemas import ChatMessage
from app.core.database import AsyncSessionLocal, run_after_commit
from app.models.application import Application
from app.models.document import StudentDocument
from app.models.enums import CandidacyStatus, DocType, RequestStatus
from app.models.job import Job
from app.models.memory import StudentMemory
from app.models.placement import EmploymentRequest, EmploymentSurvey
from app.models.student import Student, StudentLanguage

logger = logging.getLogger("ttpu.memory")

FIELDS = ("goals", "interests", "concerns", "advice_given", "next_steps")
MEMORY_EVERY = 3     # har shuncha talaba xabarida xulosa yangilanadi
# Xulosa bor bo'lsa yuboriladigan oxirgi xabarlar. >= 2 * MEMORY_EVERY bo'lishi SHART:
# aks holda xulosaga hali kirmagan xabar oynadan ham tushib qoladi.
MEMORY_WINDOW = 6
BUFFER_MAX = 16      # xulosaga hali kirmagan xabarlar chegarasi (uzoq nosozlikda eskisi tushadi)
MESSAGE_MAX = 1000   # buferdagi bitta xabar uzunligi
ITEM_MAX = 160
ITEMS_MAX = 5


def clean_summary(data: object) -> dict[str, list[str]]:
    """Faqat ma'lum maydonlar; PII tozalanadi; band uzunligi va soni chegaralanadi."""
    src = data if isinstance(data, dict) else {}
    out: dict[str, list[str]] = {}
    for f in FIELDS:
        raw = src.get(f) or []
        items = raw if isinstance(raw, list) else [raw]
        seen: set[str] = set()
        clean: list[str] = []
        for x in items:
            s = " ".join(scrub_text(str(x)).split())[:ITEM_MAX]
            if s and s.lower() not in seen:
                seen.add(s.lower())
                clean.append(s)
        out[f] = clean[:ITEMS_MAX]
    return out


def parse_summary(raw: str) -> dict[str, list[str]] | None:
    """Model javobidagi JSON — faqat UNDA BOR maydonlar (yo'g'i eski qiymatda qoladi).

    Topilmasa yoki ma'lum maydon yo'q bo'lsa — None (eski xulosa qoladi).
    """
    try:
        data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict) or not any(f in data for f in FIELDS):
        return None
    cleaned = clean_summary(data)
    return {f: cleaned[f] for f in FIELDS if f in data}


def has_summary(memory: StudentMemory | None) -> bool:
    return bool(memory and any((memory.summary or {}).get(f) for f in FIELDS))


async def get(db: AsyncSession, student_id: uuid.UUID) -> StudentMemory | None:
    return await db.get(StudentMemory, student_id)


def _pair(user_text: str, reply: str) -> list[dict]:
    return [{"role": "user", "content": scrub_text(user_text)[:MESSAGE_MAX]},
            {"role": "assistant", "content": scrub_text(reply)[:MESSAGE_MAX]}]


def _users(messages: list[dict]) -> int:
    return sum(1 for m in messages if m.get("role") == "user")


async def note_turn(db: AsyncSession, student_id: uuid.UUID, user_text: str, reply: str) -> bool:
    """YANGI juftlikni buferga qo'shadi (so'rov tranzaksiyasida); xulosa ortda bo'lsa navbatga.

    Qator `FOR UPDATE` bilan olinadi: bot va web bir vaqtda yozsa ham bufer
    buzilmaydi. `populate_existing` — chat boshida `get()` yuklagan eski nusxa
    o'rniga bazadagi joriy qiymat.
    """
    await db.execute(insert(StudentMemory).values(student_id=student_id)
                     .on_conflict_do_nothing(index_elements=[StudentMemory.student_id]))
    row = (await db.execute(
        select(StudentMemory).where(StudentMemory.student_id == student_id)
        .with_for_update().execution_options(populate_existing=True))).scalar_one()
    row.pending_messages = [*(row.pending_messages or []), *_pair(user_text, reply)][-BUFFER_MAX:]
    row.pending_turns = _users(row.pending_messages)
    if row.pending_turns < MEMORY_EVERY:
        return False
    # Xulosa ortda — har xabarda navbat (oldingi yangilanish yiqilgan bo'lsa ham o'zi tiklanadi).
    sid = str(student_id)
    run_after_commit(db, lambda: enqueue_update(sid))
    return True


def enqueue_update(student_id: str) -> None:
    try:
        from app.workers.memory_tasks import update_memory

        update_memory.delay(student_id)
    except Exception as exc:  # noqa: BLE001 — chat javobi allaqachon tayyor; keyingi xabarda qayta
        logger.warning("xotira yangilanishi navbatga qo'yilmadi (%s): %s", student_id, exc)


async def update(student_id: uuid.UUID) -> str:
    """Eski xulosa + buferdagi xabarlar -> yangilangan xulosa. Xatoda HECH NARSA o'zgarmaydi."""
    async with AsyncSessionLocal() as db:
        row = await db.get(StudentMemory, student_id)
        if row is None:
            return "missing"
        old = clean_summary(row.summary)
        batch = list(row.pending_messages or [])
    if not batch:
        return "empty"
    try:
        raw = await get_ai_provider().chat(
            messages=[ChatMessage(role="user", content=memory_update_prompt(old, batch))],
            system=MEMORY_SYSTEM, language="uz", temperature=0.2,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("xotira: AI javob bermadi (%s): %s", student_id, exc)
        return "kept"
    new = parse_summary(raw)
    if new is None:
        logger.warning("xotira: model JSON qaytarmadi (%s)", student_id)
        return "kept"
    # Qator faqat YOZISH paytida bloklanadi: AI chaqiruvi davomida bloklansa
    # talabaning keyingi chat so'rovi kutib qolardi. Shu orada kelgan xabarlar
    # buferda QOLADI — faqat qamralgan qism olib tashlanadi.
    async with AsyncSessionLocal() as db:
        row = await db.get(StudentMemory, student_id, with_for_update=True)
        if row is None:
            return "missing"
        current = list(row.pending_messages or [])
        rest = (current[len(batch):] if current[:len(batch)] == batch
                else [m for m in current if m not in batch])
        row.summary = {**clean_summary(row.summary), **new}
        row.pending_messages, row.pending_turns = rest, _users(rest)
        row.summarized_at = datetime.now(UTC)
        await db.commit()
    return "ok"


# ── Profil konteksti (AI'siz, anonim) ───────────────────────────────────

_CLOSED_CANDIDACY = (
    CandidacyStatus.DECLINED, CandidacyStatus.REJECTED,
    CandidacyStatus.WITHDRAWN, CandidacyStatus.CANCELLED,
)


async def build_profile(db: AsyncSession, student: Student) -> dict:
    """Ism, telefon, talaba ID, korxona nomi YO'Q — `mask_student_profile` + qo'shimchalar."""
    sid = student.id
    cv = (await db.execute(
        select(StudentDocument).where(StudentDocument.student_id == sid,
                                      StudentDocument.doc_type == DocType.RESUME_CV)
        .order_by(StudentDocument.created_at.desc()).limit(1))).scalar_one_or_none()
    data = (cv.ai_extracted_data or {}) if cv else {}
    # Ism-familiya AI yozgan CV xulosasida va talaba bio'sida uchraydi (review, 2026-10-08).
    names = (student.first_name, student.last_name, data.get("full_name"))
    profile = mask_student_profile(
        {
            "program": student.program.name_uz if student.program else None,
            "current_gpa": student.current_gpa,
            "graduation_year": student.graduation_year,
            "bio": strip_names(student.bio or "", names),
            "skills": [s.skill_name for s in student.skills if s.is_verified],
            "claimed_skills": [s.skill_name for s in student.skills if not s.is_verified],
            "projects": [{"title": strip_names(p.title, names), "skills": list(p.skills)}
                         for p in student.projects],
        },
        anon_token=build_anon_token(student.id),
    )
    langs = (await db.execute(
        select(StudentLanguage.language_code, StudentLanguage.level)
        .where(StudentLanguage.student_id == sid))).all()
    survey = (await db.execute(
        select(EmploymentSurvey.status).where(EmploymentSurvey.student_id == sid)
        .order_by(EmploymentSurvey.created_at.desc()).limit(1))).scalar_one_or_none()
    reqs = (await db.execute(
        select(EmploymentRequest.type, EmploymentRequest.status)
        .where(EmploymentRequest.student_id == sid,
               EmploymentRequest.status.not_in([RequestStatus.DRAFT, RequestStatus.CLOSED])))).all()
    apps = (await db.execute(
        select(Job.title, Job.company_name, Application.candidacy_status)
        .join(Job, Job.id == Application.job_id)
        .where(Application.student_id == sid,
               Application.candidacy_status.not_in(_CLOSED_CANDIDACY)))).all()
    profile.update({
        "course": student.course_year,
        "employment_status": survey.value if survey else None,
        "languages": [{"code": code, "level": level.value} for code, level in langs],
        # Faqat ko'nikma va tozalangan xulosa — `emails`/`phones`/`full_name` ATAYLAB yo'q.
        "cv": None if not data or "error" in data else {
            "ats_score": float(cv.ai_confidence_score) if cv.ai_confidence_score is not None else None,
            "skills": [str(s) for s in (data.get("skills") or [])][:20],
            "summary": scrub_text(strip_names(str(data.get("summary") or ""), names))[:600],
        },
        "open_requests": [{"type": t.value, "status": s.value} for t, s in reqs],
        "candidacies": [
            {"title": mask_job_context({"title": title, "company": company})["title"],
             "stage": stage.value}
            for title, company, stage in apps
        ],
    })
    return profile


async def staff_view(db: AsyncSession, student_id: uuid.UUID) -> dict | None:
    """Koordinator ko'rinishi (talaba profili) — xulosa bo'lmasa None."""
    row = await db.get(StudentMemory, student_id)
    if not has_summary(row):
        return None
    return {"summary": clean_summary(row.summary), "summarized_at": row.summarized_at}
