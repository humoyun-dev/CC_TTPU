"""2-oqim (Path B): vakansiya bo'yicha gibrid saralash.

(1) Qat'iy SQL filtr: target_department, current_gpa >= min_gpa,
    language_level >= min_language_level (PG enum tartibi).
(2) pgvector kosinus: job_embedding <=> profile_embedding bo'yicha prefiltr
    (embedding bo'lmasa — GPA bo'yicha, cheklangan son).
(3) Anonim kontekstda score_candidate (PII maskalangan, bounded concurrency).
(4) Yakuniy ball = w1*GPA + w2*skills + w3*semantic + w4*til  -> applications
    (match_score, ai_reasoning, status=SHORTLISTED).
"""
from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.ai_pipeline.factory import get_ai_provider
from app.ai_pipeline.pii_masker import build_anon_token, mask_student_profile
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.application import Application
from app.models.enums import CEFR_RANK, AppStatus
from app.models.job import Job
from app.models.student import Student
from app.workers.celery_app import celery_app, run_async

logger = logging.getLogger("ttpu.shortlist")

_CEFR_MAX = max(CEFR_RANK.values())  # C2 = 6


def composite_score(
    *,
    gpa: float,
    gpa_max: float,
    matched_skills: list[str],
    required_skills: list[str],
    semantic_score: float | None,
    cefr_rank: int,
    job_requires_language: bool = True,
) -> float:
    """0..100 yakuniy moslik balli (toza funksiya — alohida test qilinadi).

    Vakansiyaда `min_language_level` bo'lmasa til hadi (w4) tushiriladi va
    qolgan og'irliklar (GPA/skills/semantic) qayta normallashtiriladi — aks
    holда sertifikatsiz nomzod til talab qilmagan ish uchun ham jazolanadi.
    """
    g = min(1.0, max(0.0, gpa / gpa_max)) if gpa_max else 0.0
    if required_skills:
        req = {s.strip().lower() for s in required_skills if s.strip()}
        got = {s.strip().lower() for s in matched_skills}
        sk = len(req & got) / len(req) if req else 1.0
    else:
        sk = 1.0
    sem = 0.0 if semantic_score is None else min(1.0, max(0.0, semantic_score / 100.0))
    lang = min(1.0, cefr_rank / _CEFR_MAX) if cefr_rank else 0.0

    if job_requires_language:
        total = (
            settings.MATCH_W_GPA * g
            + settings.MATCH_W_SKILLS * sk
            + settings.MATCH_W_SEMANTIC * sem
            + settings.MATCH_W_LANGUAGE * lang
        )
    else:
        denom = settings.MATCH_W_GPA + settings.MATCH_W_SKILLS + settings.MATCH_W_SEMANTIC
        total = (
            settings.MATCH_W_GPA * g
            + settings.MATCH_W_SKILLS * sk
            + settings.MATCH_W_SEMANTIC * sem
        ) / (denom or 1.0)
    return round(100 * total, 2)


async def _filter_candidates(db, job: Job, limit: int) -> list[Student]:
    q = (
        select(Student)
        .options(selectinload(Student.skills))
        .where(
            Student.department == job.target_department,
            Student.current_gpa >= job.min_gpa,
        )
    )
    if job.min_language_level is not None:
        q = q.where(
            Student.language_level.is_not(None),
            Student.language_level >= job.min_language_level,  # PG cefr_level enum tartibi
        )
    if job.job_embedding is not None:
        q = q.order_by(
            Student.profile_embedding.cosine_distance(job.job_embedding).nulls_last()
        )
    else:
        q = q.order_by(Student.current_gpa.desc())
    q = q.limit(limit)
    return list((await db.execute(q)).scalars())


def _job_context(job: Job) -> dict:
    return {
        "title": job.title,
        "company": job.company_name,
        "department": job.target_department.value,
        "required_skills": list(job.required_skills),
        "min_gpa": float(job.min_gpa),
        "min_language_level": job.min_language_level.value if job.min_language_level else None,
        "description": job.description,
    }


async def _score_candidates(students: list[Student], job: Job, language: str):
    """[(student, semantic|None, reasoning|None)] — bounded concurrency."""
    provider = get_ai_provider()
    job_ctx = _job_context(job)
    sem = asyncio.Semaphore(settings.SHORTLIST_LLM_CONCURRENCY)

    async def _one(student: Student):
        cand_ctx = mask_student_profile(
            {
                "department": student.department.value,
                "current_gpa": student.current_gpa,
                "graduation_year": student.graduation_year,
                "bio": student.bio,
                "skills": [s.skill_name for s in student.skills if s.is_verified],
            },
            anon_token=build_anon_token(student.id),
        )
        async with sem:
            try:
                r = await provider.score_candidate(
                    job_context=job_ctx, candidate_context=cand_ctx, language=language
                )
                return student, float(r.semantic_score), r.reasoning
            except NotImplementedError:
                raise
            except Exception as exc:  # noqa: BLE001 — bitta nomzod xatosi butun oqimni buzmasin
                logger.warning("score_candidate xatosi (%s): %s", student.id, exc)
                return student, None, None

    return await asyncio.gather(*[_one(s) for s in students])


async def run_shortlist(
    job_id: str,
    top_n: int = 10,
    language: str = "uz",
    *,
    actor: object | None = None,  # audit uchun officer User (yoki None — celery)
    ip: str | None = None,
) -> dict:
    async with AsyncSessionLocal() as db:
        job = (await db.execute(select(Job).where(Job.id == job_id))).scalar_one_or_none()
        if job is None:
            return {"job_id": job_id, "error": "not_found"}

        limit = max(top_n, top_n * settings.SHORTLIST_PREFILTER_MULTIPLIER)
        candidates = await _filter_candidates(db, job, limit)
        scored = await _score_candidates(candidates, job, language)

        req_skills = list(job.required_skills)
        rows = []
        skipped_no_ai = 0
        for student, semantic, reasoning in scored:
            if semantic is None:
                skipped_no_ai += 1
            verified = {s.skill_name.lower() for s in student.skills if s.is_verified}
            matched = sorted({s.lower() for s in req_skills} & verified)
            cefr_rank = CEFR_RANK.get(student.language_level, 0) if student.language_level else 0
            score = composite_score(
                gpa=float(student.current_gpa),
                gpa_max=settings.GPA_SCALE_MAX,
                matched_skills=matched,
                required_skills=req_skills,
                semantic_score=semantic,
                cefr_rank=cefr_rank,
                job_requires_language=job.min_language_level is not None,
            )
            rows.append((student, score, reasoning))

        rows.sort(key=lambda r: r[1], reverse=True)
        top = rows[:top_n]

        existing = {
            a.student_id: a
            for a in (
                await db.execute(select(Application).where(Application.job_id == job.id))
            ).scalars()
        }
        for student, score, reasoning in top:
            app = existing.get(student.id)
            if app is None:
                db.add(
                    Application(
                        job_id=job.id,
                        student_id=student.id,
                        status=AppStatus.SHORTLISTED,
                        match_score=score,
                        ai_reasoning=reasoning,
                    )
                )
            elif app.status in (AppStatus.APPLIED, AppStatus.SHORTLISTED):
                # RECOMMENDED / ACCEPTED / REJECTED — hech narsa yozmaymiz
                # (re-shortlist paytida 503 degradatsiyasi eski ballни buzmasin)
                app.status = AppStatus.SHORTLISTED
                app.match_score = score
                app.ai_reasoning = reasoning

        result = {
            "job_id": job_id,
            "scored": len(rows),
            "shortlisted": len(top),
            "skipped_no_ai": skipped_no_ai,
        }
        if actor is not None:
            from app.core import audit

            audit.record(
                db, action="shortlist.run", actor=actor, target_type="job",
                target_id=job.id, meta=result, ip=ip,
            )
        await db.commit()  # ariza ballari + audit — bitta tranzaksiyada
        return result


@celery_app.task(name="app.workers.shortlisting_tasks.shortlist_job")
def shortlist_job(job_id: str, top_n: int = 10, language: str = "uz") -> dict:
    return run_async(run_shortlist(job_id, top_n, language))
