"""Talaba uchun karyera yordami (reja 5-bosqich).

Qabul mezoni: "talaba tavsiyaning sababini tushunadi, bajaradigan keyingi
qadamini ko'radi; AI mavjud bo'lmagan tajribani CV'ga qo'shmaydi".

IKKI QATLAM:
- DETERMINISTIK (AI yo'q, pul yo'q, har doim ishlaydi): profil qadamlari
  (`next_steps`) va vakansiya bo'yicha vazifalar (`derive_tasks`). Har biri
  SABABI bilan: "Til sertifikatini yuklang — 7 ta faol vakansiya B2 talab
  qiladi". Vazifalar HOLATDAN hisoblanadi: sertifikat tasdiqlangach vazifa
  o'zi yo'qoladi — "bajarildi" belgisini saqlash kerak emas.
- AI (best-effort, keshlanadi): CV sifati tavsiyasi va suhbatga tayyorgarlik
  maslahati. AI ishlamasa deterministik qism baribir qaytadi.

AI QO'RIQCHISI (`guard_highlight`): "CV'da ta'kidlang" ro'yxatida faqat
talabada BOR ko'nikma qoladi; qolgani "o'rganing" ga ko'chadi. Prompt ham
shuni so'raydi, lekin promptga tayanib qolmaymiz — model gohida baribir
qo'shadi.

Matnlar SERVERDA tarjima qilinadi (foydalanuvchi tilida): bot va web bir
xil matnni ko'rsatadi, ikki joyda tarjima saqlanmaydi.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.ai_pipeline.factory import get_ai_provider
from app.ai_pipeline.pii_masker import mask_job_context, scrub_text, strip_names
from app.ai_pipeline.schemas import ChatMessage, CVReviewResult
from app.core import tokens
from app.core.config import settings
from app.core.i18n import request_language_or, t
from app.models.application import Application, Interview
from app.models.document import StudentDocument
from app.models.enums import CandidacyStatus, DocStatus, DocType, JobStatus
from app.models.job import Job
from app.models.student import Student
from app.models.user import User
from app.services import job_service, match_explain, registry_service, skill_catalog

logger = logging.getLogger("ttpu.career")

# AI javobi keshi: bir xil kontekst uchun bir kunda qayta pul to'lanmaydi (qaror HJ).
_CACHE_TTL = 24 * 3600


async def _student(db: AsyncSession, user: User) -> Student:
    """Talaba — ko'nikma, loyiha, hujjat va yo'nalishi bilan."""
    from fastapi import HTTPException

    student = (
        await db.execute(
            select(Student)
            .options(
                selectinload(Student.skills), selectinload(Student.projects),
                selectinload(Student.documents), selectinload(Student.program),
            )
            .where(Student.user_id == user.id)
        )
    ).scalar_one_or_none()
    if student is None:
        raise HTTPException(status_code=404, detail=t("student.no_profile"))
    return student


def _latest(docs: list[StudentDocument], doc_type: DocType) -> StudentDocument | None:
    of_type = [d for d in docs if d.doc_type == doc_type]
    return max(of_type, key=lambda d: d.created_at) if of_type else None


def _step(key: str, lang: str, action: str, **params) -> dict:
    return {
        "key": key,
        "title": t(f"career.step.{key}", lang, **params),
        "reason": t(f"career.why.{key}", lang, **params),
        "action": action,
    }


# ── Profil qadamlari ───────────────────────────────────────────────────────

async def next_steps(db: AsyncSession, user: User) -> dict:
    """Talabaning keyingi qadamlari — MUHIMLIK tartibida, har biri sababi bilan."""
    lang = request_language_or(user.language).value
    st = await _student(db, user)
    steps: list[dict] = []

    if st.registry_matched_at is None and await registry_service.has_data(db):
        steps.append(_step("verify_identity", lang, "office", office=settings.REGISTRY_VERIFY_OFFICE))

    invited = (
        await db.execute(
            select(func.count()).select_from(Application).where(
                Application.student_id == st.id,
                Application.candidacy_status == CandidacyStatus.INVITED,
            )
        )
    ).scalar_one()
    if invited:
        steps.append(_step("answer_invitations", lang, "/applications", n=invited))

    now = datetime.now(UTC)
    soon = (
        await db.execute(
            select(func.count()).select_from(Interview)
            .join(Application, Application.id == Interview.application_id)
            .where(
                Application.student_id == st.id,
                Interview.status == "SCHEDULED",
                Interview.scheduled_at > now,
                Interview.scheduled_at <= now + timedelta(days=7),
            )
        )
    ).scalar_one()
    if soon:
        steps.append(_step("prepare_interview", lang, "/applications", n=soon))

    cv = _latest(st.documents, DocType.RESUME_CV)
    if cv is None:
        steps.append(_step("upload_cv", lang, "/documents"))
    elif cv.status == DocStatus.REJECTED:
        steps.append(_step("fix_cv", lang, "/documents"))

    if any(s.source == "CV" for s in st.skills):
        steps.append(_step("review_cv_skills", lang, "/profile"))
    if len(st.skills) < 3:
        steps.append(_step("add_skills", lang, "/profile", n=len(st.skills)))
    if not st.projects:
        steps.append(_step("add_project", lang, "/profile"))
    if st.language_level is None:
        need_lang = (
            await db.execute(
                select(func.count()).select_from(Job).where(
                    Job.status == JobStatus.ACTIVE, Job.min_language_level.is_not(None)
                )
            )
        ).scalar_one()
        # Hech bir faol vakansiya til talab qilmasa qadam CHIQMAYDI: "0 ta
        # vakansiya talab qiladi" degan sabab talabani chalg'itardi.
        if need_lang:
            steps.append(_step("upload_language_cert", lang, "/documents", n=need_lang))
    claimed = [s for s in st.skills if not s.is_verified and s.source not in ("CERTIFICATE", "STAFF")]
    project_skills = {skill_catalog.key(n) for p in st.projects for n in p.skills}
    unproven = [s for s in claimed if skill_catalog.key(s.skill_name) not in project_skills]
    if unproven:
        steps.append(_step("prove_skills", lang, "/profile", n=len(unproven)))
    if not (st.bio or "").strip():
        steps.append(_step("add_bio", lang, "/profile"))

    # To'liqlik — profil DALIL bilan qanchalik to'ldirilgan (6 band).
    done = [
        st.registry_matched_at is not None or not await registry_service.has_data(db),
        cv is not None and cv.status != DocStatus.REJECTED,
        len(st.skills) >= 3,
        bool(st.projects),
        st.language_level is not None,
        bool((st.bio or "").strip()),
    ]
    return {"completeness": round(100 * sum(done) / len(done)), "steps": steps}


# ── Vakansiya bo'yicha vazifalar ───────────────────────────────────────────

def derive_tasks(explanation: dict, lang: str) -> list[dict]:
    """Izohdan vazifalar (toza funksiya). Dalil paydo bo'lsa vazifa O'ZI yo'qoladi."""
    tasks: list[dict] = []
    for it in explanation["rules"]:
        if it["key"] == "rule:language" and it["status"] == match_explain.UNKNOWN:
            tasks.append(_task("upload_language_cert", lang, level=it["required"]))
        elif it["key"] == "rule:language" and it["status"] == match_explain.NOT_MET:
            tasks.append(_task("improve_language", lang, level=it["required"]))
        elif it["key"] == "rule:gpa" and it["status"] == match_explain.CLAIMED:
            tasks.append(_task("verify_gpa", lang))
    for it in explanation["skills"]:
        if it["status"] == match_explain.UNKNOWN:
            key = "learn_skill" if it["kind"] == "REQUIRED" else "learn_optional"
            tasks.append(_task(key, lang, skill=it["label"]))
        elif it["status"] == match_explain.CLAIMED:
            tasks.append(_task("prove_skill", lang, skill=it["label"]))
    return tasks


def _task(kind: str, lang: str, **params) -> dict:
    return {
        "kind": kind,
        "title": t(f"career.task.{kind}", lang, **params),
        "reason": t(f"career.task_why.{kind}", lang, **params),
        **params,
    }


def student_explanation(job, student: Student, amap: dict) -> dict:
    """Talabaga ko'rinadigan izoh — xodim tuzatishlarisiz (ular ichki)."""
    return match_explain.explain(
        job=job, student=student, amap=amap,
        docs_by_id={d.id: d for d in student.documents},
    )


async def _cached_ai(key_parts: list, call):
    """Bir xil kontekst uchun AI javobi 24 soat saqlanadi (Redis)."""
    digest = hashlib.sha256(
        json.dumps(key_parts, sort_keys=True, ensure_ascii=False, default=str).encode()
    ).hexdigest()[:32]
    r = tokens.client()
    key = f"career:ai:{digest}"
    hit = await r.get(key)
    if hit:
        return json.loads(hit)
    value = await call()
    await r.set(key, json.dumps(value, ensure_ascii=False), ex=_CACHE_TTL)
    return value


def _known_skill_keys(student: Student, amap: dict, extra: list[str] = ()) -> set[str]:
    names = [s.skill_name for s in student.skills]
    names += [n for p in student.projects for n in p.skills]
    names += list(extra)
    return {skill_catalog.key(skill_catalog.canonical(n, amap)) for n in names}


async def prepare(db: AsyncSession, user: User, job_id) -> dict:
    """Tanlangan vakansiyaga tayyorgarlik: izoh + vazifalar + AI maslahati."""
    lang = request_language_or(user.language).value
    st = await _student(db, user)
    job = await job_service.get_or_404(db, job_id, viewer=user, student=st)
    amap = await skill_catalog.alias_map(db)
    explanation = student_explanation(job, st, amap)
    have = sorted(
        it["label"] for it in explanation["skills"] if it["status"] != match_explain.UNKNOWN
    )
    gaps = sorted(it["label"] for it in explanation["skills"] if it["status"] == match_explain.UNKNOWN)
    ctx = mask_job_context(
        {"title": job.title, "company": job.company_name, "description": job.description}
    )

    async def _tips() -> str:
        prompt = (
            f"Vakansiya: {ctx['title']}.\nTavsif: {ctx['description']}\n"
            f"Nomzodda BOR ko'nikmalar: {', '.join(have) or '—'}.\n"
            f"Nomzodda YO'Q (o'rganishi kerak): {', '.join(gaps) or '—'}.\n\n"
            "Suhbatga tayyorgarlik bo'yicha qisqa maslahat bering: 5 ta ehtimoliy savol va "
            "har biriga qanday tayyorlanish (bir-ikki gap); nimani ta'kidlash kerak "
            "(faqat BOR ko'nikmalardan). Nomzodda yo'q tajribani unga nisbat bermang. "
            "Jami 1500 belgidan oshmasin — javob Telegram xabarida o'qiladi."
        )
        return await get_ai_provider().chat(
            messages=[ChatMessage(role="user", content=prompt)],
            system=None, language=lang, temperature=settings.AI_SKILLGAP_TEMPERATURE,
        )

    try:
        # Kalitdagi "v2" — prompt o'zgarsa eski javob keshdan qaytmasin.
        tips = await _cached_ai(["prep-v2", lang, ctx, have, gaps], _tips)
    except Exception as exc:  # noqa: BLE001 — deterministik qism baribir qaytadi
        logger.warning("prepare tips xatosi: %s", exc)
        tips = None
    return {
        "job_id": str(job.id),
        "job_title": job.title,
        "explanation": explanation,
        "tasks": derive_tasks(explanation, lang),
        "tips": tips,
    }


# ── CV tahlili ─────────────────────────────────────────────────────────────

def guard_highlight(result: CVReviewResult, known: set[str], amap: dict) -> CVReviewResult:
    """Talabada YO'Q ko'nikma "CV'da ta'kidlang" da qolmaydi — "o'rganing" ga ko'chadi.

    Reja: "AI mavjud bo'lmagan tajribani CV'ga qo'shmaydi". Toza funksiya —
    promptdan qat'i nazar oxirgi qo'riqchi shu.
    """
    highlight, learn, seen = [], [], set()
    for name in result.skills_to_highlight + result.skills_to_learn:
        canon = skill_catalog.canonical(name, amap)
        k = skill_catalog.key(canon)
        if k in seen:
            continue
        seen.add(k)
        (highlight if k in known and name in result.skills_to_highlight else learn).append(canon)
    return result.model_copy(update={"skills_to_highlight": highlight, "skills_to_learn": learn})


async def cv_review(db: AsyncSession, user: User, job_id=None) -> dict:
    """CV bo'yicha uch ALOHIDA baho (reja AI talabi): nima o'qildi / sifat / moslik."""
    lang = request_language_or(user.language).value
    st = await _student(db, user)
    cv = _latest(st.documents, DocType.RESUME_CV)
    if cv is None:
        return {"document": None, "steps": [_step("upload_cv", lang, "/documents")]}
    data = cv.ai_extracted_data or {}
    document = {"id": str(cv.id), "status": cv.status.value, "ats_score": cv.ai_confidence_score}
    if not data or "error" in data:
        # AI CV'ni o'qiy olmagan — tavsiya bera olmaymiz, sababini aytamiz.
        return {"document": document, "steps": [_step("cv_unreadable", lang, "/documents")]}

    # 1) AJRATIB OLINGAN ma'lumot — talaba ko'radi va profilda tuzatadi.
    #    Ism va aloqa ma'lumotlari ATAYLAB yo'q (worker ham saqlamaydi).
    # Ism-familiya AI yozgan CV xulosasida ham bo'ladi — u AI'ga qayta ketadi
    # (review, 2026-10-08; tashqi AI siyosati: mazmun ketadi, atributsiya ketmaydi).
    names = (st.first_name, st.last_name, data.get("full_name"))
    extraction = {
        "skills": list(data.get("skills") or []),
        "education": [scrub_text(strip_names(x, names)) for x in data.get("education") or []],
        "projects": [scrub_text(strip_names(x, names)) for x in data.get("projects") or []],
        "languages": list(data.get("languages") or []),
        "summary": scrub_text(strip_names(data.get("summary") or "", names)),
    }
    amap = await skill_catalog.alias_map(db)
    job = None
    fit = None
    job_ctx = None
    if job_id is not None:
        job = await job_service.get_or_404(db, job_id, viewer=user, student=st)
        # 3) MOSLIK — deterministik izoh (3-bosqich), AI emas.
        fit = student_explanation(job, st, amap)
        job_ctx = mask_job_context({
            "title": job.title, "company": job.company_name, "description": job.description,
        })
        job_ctx["required_skills"] = list(job.required_skills)
        job_ctx["preferred_skills"] = list(job.preferred_skills)
    cv_ctx = {
        **extraction,
        "program": st.program.name_uz if st.program else None,
        "graduation_year": st.graduation_year,
        "ats_score": cv.ai_confidence_score and float(cv.ai_confidence_score),
    }

    # 2) SIFAT — AI tavsiyasi, qo'riqchi bilan.
    async def _review() -> dict:
        res = await get_ai_provider().review_cv(
            cv_context=cv_ctx, job_context=job_ctx, language=lang
        )
        return res.model_dump()

    quality = None
    try:
        raw = await _cached_ai(["cv", lang, cv_ctx, job_ctx], _review)
        known = _known_skill_keys(st, amap, extraction["skills"])
        quality = guard_highlight(CVReviewResult(**raw), known, amap).model_dump()
    except Exception as exc:  # noqa: BLE001 — ajratilgan ma'lumot va moslik baribir qaytadi
        logger.warning("cv_review xatosi: %s", exc)
    return {
        "document": document,
        "extraction": extraction,
        "quality": quality,
        "fit": fit,
        "tasks": derive_tasks(fit, lang) if fit else [],
    }
