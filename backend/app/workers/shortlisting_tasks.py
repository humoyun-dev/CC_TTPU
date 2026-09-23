"""2-oqim (Path B): vakansiya bo'yicha gibrid saralash.

(1) Qat'iy SQL filtr: program_id (katalog, TENGLIK), current_gpa >= min_gpa,
    language_level >= min_language_level (`cefr_level` PG enum TARTIBI — enum
    haqiqatan kerak bo'lgan yagona joy). Til darajasi KIRITILMAGAN nomzod
    chiqarib tashlanmaydi (3-bosqich): ma'lumot yo'qligi talabga mos emaslik
    emas — izohda UNKNOWN bo'lib ko'rinadi.
(2) pgvector kosinus: job_embedding <=> profile_embedding bo'yicha prefiltr
    (embedding bo'lmasa — GPA bo'yicha, cheklangan son).
(3) Anonim kontekstda score_candidate (PII maskalangan, bounded concurrency).
(4) Yakuniy ball = w1*GPA + w2*skills + w3*semantic + w4*til  -> applications
    (skills hadi DALIL bo'yicha: `match_explain.skills_coverage`)
    (match_score, ai_reasoning, ai_shortlisted_at). Biznes holati
    (`candidacy_status`) O'ZGARMAYDI — AI nomzodni ilgari surmaydi (reja §5).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable
import logging
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import selectinload

from app.ai_pipeline.factory import get_ai_provider
from app.ai_pipeline.pii_masker import (
    build_anon_token,
    mask_job_context,
    mask_student_profile,
)
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.ai_cache import AIScoreCache
from app.models.application import Application
from app.models.enums import CEFR_RANK, CandidacyStatus, JobStatus
from app.models.job import Job
from app.models.student import Student
from app.services import job_service, match_explain, skill_catalog
from app.workers.celery_app import celery_app, run_async

logger = logging.getLogger("ttpu.shortlist")

_CEFR_MAX = max(CEFR_RANK.values())  # C2 = 6


def composite_score(
    *,
    gpa: float | None,
    gpa_max: float,
    skills_coverage: float,
    semantic_score: float | None,
    cefr_rank: int,
    job_requires_language: bool = True,
) -> float:
    """0..100 yakuniy moslik balli (toza funksiya — alohida test qilinadi).

    `skills_coverage` (0..1) — `match_explain.skills_coverage`: tasdiqlangan
    ko'nikma 1.0, talaba aytgani 0.5, ma'lumot yo'q 0. Ilgari faqat
    tasdiqlanganlar sanalardi, ya'ni CV'da yoki loyihada ko'rsatilgan
    ko'nikma butunlay e'tiborsiz edi.

    Vakansiyada `min_language_level` bo'lmasa til hadi (w4) tushiriladi va
    qolgan og'irliklar (GPA/skills/semantic) qayta normallashtiriladi — aks
    holda sertifikatsiz nomzod til talab qilmagan ish uchun ham jazolanadi.
    """
    # GPA NOMA'LUM (0022 dan ixtiyoriy) -> hadi 0, xuddi noma'lum til kabi:
    # filtrdan chiqarilmaydi, lekin dalilsiz ball ham olmaydi.
    g = min(1.0, max(0.0, gpa / gpa_max)) if gpa_max and gpa is not None else 0.0
    sk = min(1.0, max(0.0, skills_coverage))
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
    """Qat'iy SQL filtri.

    Yo'nalish `program_id` (UUID) bo'yicha TENGLIK bilan solishtiriladi — ilgari
    `department` enumi ishlatilardi. Diqqat: SQL'da `NULL = NULL` -> NULL, ya'ni
    filtr ustuni NULL bo'lib qolsa so'rov XATOSIZ nol qator qaytaradi va
    saralash jimgina bo'sh natija beradi. Shu sababli ikkala ustun ham DB'da
    NOT NULL (0006) va quyida qo'shimcha qo'riqchi bor.
    """
    if job.target_program_id is None:  # pragma: no cover — DB'da NOT NULL
        raise ValueError(
            f"job {job.id}: target_program_id yo'q — saralash bo'sh natija "
            "berishi mumkin edi, shuning uchun to'xtatildi"
        )
    q = (
        select(Student)
        .options(
            selectinload(Student.skills),
            selectinload(Student.program),
            selectinload(Student.projects),
        )
        .where(
            Student.program_id == job.target_program_id,
            # GPA NOMA'LUM nomzod QOLADI (0022: GPA ixtiyoriy) — til bilan
            # bir xil qoida. Ma'lum va PAST GPA chiqariladi.
            or_(Student.current_gpa.is_(None), Student.current_gpa >= job.min_gpa),
            # "Korxonaga ulashmang" degan talaba saralanmaydi (0022).
            Student.share_with_employers.is_not(False),
        )
    )
    if job.min_language_level is not None:
        # Daraja NOMA'LUM nomzod QOLADI (3-bosqich). Ilgari `IS NOT NULL`
        # sharti uni jimgina chiqarib tashlardi — til sertifikatini hali
        # yuklamagan kuchli nomzod xodim ko'z o'ngidan butunlay yo'qolardi.
        # Ma'lum va PAST daraja esa majburiy qoida bo'yicha chiqariladi.
        q = q.where(
            or_(
                Student.language_level.is_(None),
                Student.language_level >= job.min_language_level,  # PG enum tartibi
            )
        )
    if job.job_embedding is not None:
        q = q.order_by(
            Student.profile_embedding.cosine_distance(job.job_embedding).nulls_last()
        )
    else:
        q = q.order_by(Student.current_gpa.desc().nulls_last())
    q = q.limit(limit)
    return list((await db.execute(q)).scalars())


def _job_context(job: Job, program_name: str) -> dict:
    """LLM baholovchisiga ketadigan vakansiya konteksti.

    Yo'nalish INSON TILIDAGI nom bilan uzatiladi (`Kompyuter injiniringi`),
    ilgarigi enum kodi (`COMPUTER_ENGINEERING`) emas — model uni matn sifatida
    o'qiydi va kod undan ko'ra yomon kontekst berardi.

    `mask_job_context` — reja §9: nomzod tomoni allaqachon `mask_student_profile`
    bilan anonimlashtirilgan, vakansiya tomoni esa korxona nomini va to'liq
    tavsifni o'z holicha yuborardi. Ball uchun MAZMUN kerak, korxona KIMLIGI
    kerak emas.
    """
    return mask_job_context(
        {
            "title": job.title,
            "company": job.company_name,
            "program": program_name,
            "required_skills": list(job.required_skills),
            "preferred_skills": list(job.preferred_skills),
            "min_gpa": float(job.min_gpa),
            "min_language_level": job.min_language_level.value if job.min_language_level else None,
            "description": job.description,
        }
    )


def _context_hash(job_ctx: dict, cand_ctx: dict) -> str:
    """Baho bog'liq bo'lgan KONTEKSTNING barmoq izi.

    Ikkala kontekst ham shu yerda — baho ularning JUFTLIGIGA tegishli.
    Faqat vakansiyani izlash yetmaydi: talaba yangi ko'nikma qo'shsa baho
    o'zgarishi kerak. Faqat nomzodni izlash ham yetmaydi: xodim
    vakansiya talablarini tahrirlasa ham shunday.
    """
    blob = json.dumps([job_ctx, cand_ctx], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()


async def _score_candidates(
    students: list[Student],
    job: Job,
    language: str,
    on_progress: Callable[[int, int], None] | None = None,
    cached: dict | None = None,
):
    """[(student, semantic|None, reasoning|None)] — bounded concurrency.

    `on_progress(done, total)` HAR nomzod tugaganda chaqiriladi (bo'lsa).
    VAQT VA PUL AYNAN SHU YERDA ketadi — har nomzod uchun bitta LLM
    chaqirig'i — shuning uchun foiz ko'rsatkichi faqat shu joydan
    chiqishi mumkin.

    `cached` — `{student_id: (context_hash, score, reasoning)}`. Kontekst
    izi MOS kelsa LLM'ga UMUMAN chiqilmaydi.

    NEGA KESH: `top_n=10` va prefiltr ko'paytuvchisi 3 bo'lsa bitta
    saralash 30 ta chaqiruv. Xodim vakansiyani bir oz tahrirlab qayta
    ishga tushirsa yana 30 ta — garchi nomzodlarning KO'PCHILIGI uchun
    kontekst o'zgarmagan bo'lsa ham. Bulutli xizmatda bu to'g'ridan-
    to'g'ri pul.
    """
    provider = get_ai_provider()
    cached = cached or {}
    reused = 0
    job_ctx = _job_context(job, job.target_program.name_uz)
    sem = asyncio.Semaphore(settings.SHORTLIST_LLM_CONCURRENCY)
    total = len(students)
    done = 0

    def nonlocal_reused() -> None:
        nonlocal reused
        reused += 1

    def _tick() -> None:
        nonlocal done
        done += 1
        if on_progress is None:
            return
        try:
            on_progress(done, total)
        except Exception:  # noqa: BLE001
            # Progress — QULAYLIK, natija emas. Uni yozish xatosi saralashni
            # buzmasligi kerak (masalan natija backend'i vaqtincha yo'q).
            logger.warning("progress yozilmadi (%s/%s)", done, total)

    async def _one(student: Student):
        cand_ctx = mask_student_profile(
            {
                "program": student.program.name_uz,
                "current_gpa": student.current_gpa,
                "graduation_year": student.graduation_year,
                "bio": student.bio,
                "skills": [s.skill_name for s in student.skills if s.is_verified],
                "claimed_skills": [s.skill_name for s in student.skills if not s.is_verified],
                "projects": [{"title": p.title, "skills": p.skills} for p in student.projects],
            },
            anon_token=build_anon_token(student.id),
        )
        digest = _context_hash(job_ctx, cand_ctx)
        hit = cached.get(student.id)
        if hit is not None and hit[0] == digest and hit[1] is not None:
            # Kontekst O'ZGARMAGAN — saqlangan baho AYNAN shu juftlik
            # uchun olingan, qayta so'rash bir xil natijaga pul to'lash.
            nonlocal_reused()
            _tick()
            return student, float(hit[1]), hit[2], digest

        async with sem:
            try:
                r = await provider.score_candidate(
                    job_context=job_ctx, candidate_context=cand_ctx, language=language
                )
                return student, float(r.semantic_score), r.reasoning, digest
            except NotImplementedError:
                raise
            except Exception as exc:  # noqa: BLE001 — bitta nomzod xatosi butun oqimni buzmasin
                logger.warning("score_candidate xatosi (%s): %s", student.id, exc)
                return student, None, None, digest
            finally:
                # XATO BO'LSA HAM sanaladi: aks holda foiz 100% ga hech
                # qachon yetmasdi va xodim tugamagan deb o'ylardi.
                _tick()

    rows = await asyncio.gather(*[_one(s) for s in students])
    if reused:
        logger.info(
            "saralash: %s nomzod keshdan olindi (%s ta LLM chaqirig'i tejaldi)",
            reused, reused,
        )
    return rows


async def run_shortlist(
    job_id: str,
    top_n: int = 10,
    language: str = "uz",
    *,
    actor: object | None = None,  # audit uchun officer User (yoki None — celery)
    ip: str | None = None,
    on_progress: Callable[[int, int], None] | None = None,
) -> dict:
    async with AsyncSessionLocal() as db:
        job = (
            await db.execute(
                # `target_program` LLM konteksti uchun kerak; yuklanmasa async
                # sessiyada lazy load -> MissingGreenlet.
                select(Job)
                .options(selectinload(Job.target_program))
                .where(Job.id == job_id)
            )
        ).scalar_one_or_none()
        if job is None:
            return {"job_id": job_id, "error": "not_found"}

        # Yakunlangan vakansiyani saralash — behuda AI chaqiruvi va chalkash
        # ma'lumot: o'lik vakansiya uchun nomzodlik qatorlari yaratilardi.
        # Ilgari bu yerda holat sharti UMUMAN yo'q edi.
        #
        # KO'RINISH (`visibility`) esa bu yerda ATAYLAB tekshirilmaydi: yopiq
        # vakansiya uchun nomzod saralash — aynan kerakli xatti-harakat
        # (reja §7/§8: yopiq vakansiya ro'yxat orqali to'ldiriladi).
        if job.status in (JobStatus.CLOSED, JobStatus.ARCHIVED):
            logger.info("shortlist: %s vakansiyasi %s — o'tkazib yuborildi",
                        job_id, job.status.value)
            return {"job_id": job_id, "error": "job_not_open", "status": job.status.value}

        # Vektor ESKIRGAN bo'lsa SHU YERDA hisoblanadi.
        #
        # Vakansiya yaratilgandan so'ng vektorni `embedding_tasks` worker'i
        # to'ldiradi (so'rov yo'lidan AI chaqiruvi olib tashlangan,
        # migratsiya 0013). Lekin xodim vakansiyani yaratib DARHOL saralashni
        # bosishi mumkin — o'sha payt vektor hali yo'q va prefiltr GPA'ga
        # tushib qolardi (`_filter_candidates` ga qarang), ya'ni saralash
        # sifati jimgina pasayardi.
        #
        # Bu yer — ALLAQACHON fon vazifasi, ya'ni AI chaqiruvi hech kimni
        # kuttirmaydi. Xato bo'lsa `build_embedding` `None` qaytaradi va
        # eski xatti-harakat (GPA bo'yicha tartib) saqlanadi.
        if job.embedding_stale_at is not None:
            vec = await job_service.build_embedding(db, job)
            if vec is not None:
                job.job_embedding = vec
                job.embedding_stale_at = None
                await db.commit()

        limit = max(top_n, top_n * settings.SHORTLIST_PREFILTER_MULTIPLIER)
        candidates = await _filter_candidates(db, job, limit)

        # ALLAQACHON HISOBLANGAN baholar (migratsiya 0015).
        #
        # Kesh ALOHIDA jadvalda, `applications` da emas: o'lchov shuni
        # talab qildi. Baho nomzodlik qatorida saqlansa u FAQAT top-N
        # uchun yozilardi va prefiltrdan o'tgan qolgan nomzodlar har
        # safar qayta baholanardi — 30 chaqiruvdan faqat 10 tasi
        # tejalardi. Saralanmagan talabaga nomzodlik yaratish esa
        # mumkin emas: bu biznes hodisasi, kesh emas.
        prior = {
            c.student_id: (c.context_hash, c.semantic_score, c.reasoning)
            for c in (
                await db.execute(
                    select(AIScoreCache).where(AIScoreCache.job_id == job.id)
                )
            ).scalars()
        }
        scored = await _score_candidates(
            candidates, job, language, on_progress, cached=prior
        )

        amap = await skill_catalog.alias_map(db)
        rows = []
        skipped_no_ai = 0
        for student, semantic, reasoning, ctx_hash in scored:
            if semantic is None:
                skipped_no_ai += 1
            explanation = match_explain.explain(job=job, student=student, amap=amap)
            cefr_rank = CEFR_RANK.get(student.language_level, 0) if student.language_level else 0
            score = composite_score(
                gpa=float(student.current_gpa) if student.current_gpa is not None else None,
                gpa_max=settings.GPA_SCALE_MAX,
                skills_coverage=match_explain.skills_coverage(explanation),
                semantic_score=semantic,
                cefr_rank=cefr_rank,
                job_requires_language=job.min_language_level is not None,
            )
            rows.append((student, score, reasoning, ctx_hash))

        # Keshni YANGILAYMIZ — top-N emas, BARCHA baholanganlar uchun.
        # Aks holda keyingi saralash o'sha nomzodlarni qayta to'lardi.
        #
        # AI javob BERMAGANLAR yozilmaydi: kesh ularni abadiy
        # "hisoblangan" deb qoldirar va qayta urinish bo'lmasdi.
        cache_rows = {c.student_id: c for c in (
            await db.execute(select(AIScoreCache).where(AIScoreCache.job_id == job.id))
        ).scalars()}
        for student, semantic, reasoning, ctx_hash in scored:
            if semantic is None:
                continue
            row = cache_rows.get(student.id)
            if row is None:
                db.add(
                    AIScoreCache(
                        job_id=job.id, student_id=student.id,
                        context_hash=ctx_hash, semantic_score=semantic,
                        reasoning=reasoning,
                    )
                )
            else:
                row.context_hash = ctx_hash
                row.semantic_score = semantic
                row.reasoning = reasoning

        rows.sort(key=lambda r: r[1], reverse=True)
        top = rows[:top_n]

        existing = {
            a.student_id: a
            for a in (
                await db.execute(select(Application).where(Application.job_id == job.id))
            ).scalars()
        }
        # AI natijasi BIZNES holatini o'zgartirmaydi (reja §5): saralash faqat
        # `ai_shortlisted_at` + ball + izohni yozadi. Nomzodlik `INTERNAL` bo'lib
        # qoladi — ya'ni talabaga hech narsa aytilmaydi va korxona ko'rmaydi.
        now = datetime.now(UTC)
        for student, score, reasoning, _ctx in top:
            app = existing.get(student.id)
            if app is None:
                db.add(
                    Application(
                        job_id=job.id,
                        student_id=student.id,
                        candidacy_status=CandidacyStatus.INTERNAL,
                        ai_shortlisted_at=now,
                        match_score=score,
                        ai_reasoning=reasoning,
                    )
                )
            elif app.candidacy_status == CandidacyStatus.INTERNAL:
                # Jarayon boshlangan nomzodga (INVITED va undan keyin) tegilmaydi:
                # re-shortlist paytidagi 503 degradatsiyasi eski ballni buzmasin.
                app.ai_shortlisted_at = now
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


@celery_app.task(bind=True, name="app.workers.shortlisting_tasks.shortlist_job")
def shortlist_job(self, job_id: str, top_n: int = 10, language: str = "uz") -> dict:
    """Fon saralash. Bajarilish DARAJASINI natija backend'iga yozadi.

    Ilgari holat endpointi faqat `PENDING`/`SUCCESS` berardi, ya'ni xodim
    "ishlayaptimi yoki osilib qoldimi?" degan savolga javob olmasdi. Bu
    ayniqsa `PENDING` ning IKKI ma'nosi bilan qo'shilib chalkash edi
    (qaror BV): "navbatda" va "bunday task yo'q" ajratilmaydi.
    `PROGRESS` holati shu noaniqlikni YECHADI — u kelgan zahoti task
    HAQIQATAN ishlayotgani ma'lum bo'ladi.

    ponytail: har nomzod tugaganda bitta Redis yozuvi. Nomzodlar soni
    `top_n * SHORTLIST_PREFILTER_MULTIPLIER` bilan chegaralangan, ya'ni
    yuzlar tartibida — throttling kerak emas. Ming tartibiga chiqsa
    foizni 1% qadam bilan yozish kerak bo'ladi.
    """

    def _progress(done: int, total: int) -> None:
        self.update_state(
            state="PROGRESS",
            meta={"done": done, "total": total},
        )

    return run_async(run_shortlist(job_id, top_n, language, on_progress=_progress))
