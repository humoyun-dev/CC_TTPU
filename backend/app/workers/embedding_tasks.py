"""Embedding worker'i — vektorlarni SO'ROVDAN TASHQARIDA hisoblaydi.

Yozish yo'li (`student_service`, `job_service`) endi faqat BELGI qo'yadi
(`embedding_stale_at`, migratsiya 0013); vektorni shu worker hisoblaydi.

NEGA: embedding TASHQI AI xizmatiga tarmoq chaqiruvi. U HTTP so'rovi
ichida qolsa har anketa saqlash o'sha xizmat qancha javob bersa shuncha
kutar, kutayotgan so'rov esa worker'ni va DB ulanishini band qilib
turardi — ommaviy kunda navbat aynan shu yerda to'planadi.

NAVBAT DB'DA, redisda emas: belgi ma'lumot bilan BIR tranzaksiyada
yoziladi, ya'ni navbat o'chsa yoki worker qayta ishga tushsa ham vazifa
yo'qolmaydi. Bu `notification_outbox` bilan bir xil dizayn.

POYGA HIMOYASI: `FOR UPDATE SKIP LOCKED` — ikki worker parallel ishlasa
bitta qator ikki marta hisoblanmaydi (keraksiz AI sarfi).

ZAHARLI QATOR: xato bo'lsa belgi TOZALANMAYDI, lekin `now()` ga
SURILADI. Shunda qator navbat OXIRIGA tushadi va boshqalar och qolmaydi
(starvation), ayni paytda cheksiz issiq sikl ham bo'lmaydi.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime
from time import monotonic

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.job import Job
from app.models.knowledge import KnowledgeChunk
from app.models.student import Student
from app.services import job_service, knowledge_service, student_service
from app.workers.celery_app import celery_app, run_async

logger = logging.getLogger("ttpu.embedding.worker")

# Har tikda nechta qator. AI xizmatining rate-limiti bor, shuning uchun
# butun navbatni bir tikda yutishga urinmaymiz — qolgani keyingi tikda.
_BATCH = 50
# BUTUN TASK uchun budjet, har bosqich uchun EMAS.
#
# Ilgari bu chegara `_drain` ning har chaqiruviga qo'yilgandi va ular
# ikkita (talabalar + vakansiyalar), ya'ni eng yomon holatda 360 s —
# Celery `task_soft_time_limit` (240 s) dan OSHIB ketardi va task
# `SoftTimeLimitExceeded` bilan O'LDIRILARDI. Bu sinovda aynan shunday
# bo'ldi: AI kaliti yaroqsiz bo'lgani uchun har chaqiruv tarmoq
# timeout'igacha kutar va budjet tez tugardi.
#
# Endi deadline BIR MARTA hisoblanadi va ikkala bosqich uni BO'LISHADI.
_TIME_BUDGET_SECONDS = 180


async def _claim(db, model, options):
    """Eng uzoq kutgan ESKIRGAN qatorni BLOKLAB oladi (bo'lmasa `None`).

    `options` — matn quruvchiga kerak bo'ladigan EAGER yuklamalar. Ular
    bo'lmasa `student.skills` ga murojaat sinxron lazy load chaqirib
    `MissingGreenlet` berardi: worker async sessiyada ishlaydi.

    `FOR UPDATE ... SKIP LOCKED` bog'langan jadvalga TEGMAYDI
    (`of_=model`): aks holda PostgreSQL talaba ko'nikmalarini ham
    bloklab, keraksiz raqobat yaratardi.
    """
    q = select(model).where(model.embedding_stale_at.is_not(None))
    if options:
        q = q.options(*options)
    return (
        await db.execute(
            q.order_by(model.embedding_stale_at.asc())
            .limit(1)
            .with_for_update(skip_locked=True, of=model)
        )
    ).scalar_one_or_none()


def _text_hash(text: str) -> str:
    """Vektor quriladigan matnning barmoq izi."""
    return hashlib.sha256(text.strip().encode()).hexdigest()


async def _drain(
    model, build_text, build_vec, field: str, done: dict, deadline: float, options=()
) -> None:
    processed = 0
    while processed < _BATCH:
        if monotonic() > deadline:
            logger.info("embedding: vaqt budjeti tugadi (%s ta ishlandi)", processed)
            return
        async with AsyncSessionLocal() as db:
            row = await _claim(db, model, options)
            if row is None:
                return
            processed += 1

            # MATN O'ZGARMAGAN bo'lsa AI'ga UMUMAN chiqmaymiz.
            #
            # Yozish yo'li har tahrirda belgi qo'yadi — u matn o'zgardimi
            # yoki yo'qmi BILMAYDI (bilish uchun yo'nalish nomini va
            # ko'nikmalarni yuklash kerak, ya'ni yozishga qo'shimcha
            # so'rov). Shuning uchun tekshiruv SHU YERDA: worker matnni
            # baribir quradi.
            #
            # Talaba telefon raqamini o'zgartirsa vektor qayta
            # so'ralardi — bulutli xizmatda bu behuda pul.
            text_ = await build_text(db, row)
            digest = _text_hash(text_)
            if row.embedding_hash == digest and getattr(row, field) is not None:
                row.embedding_stale_at = None
                done["skipped"] += 1
                await db.commit()
                continue

            vec = await build_vec(db, row)
            if vec is None:
                # AI javob bermadi — belgi QOLADI, lekin navbat oxiriga
                # suriladi. Eski vektor saqlanib qoladi (bo'lsa).
                row.embedding_stale_at = datetime.now(UTC)
                done["failed"] += 1
                await db.commit()
                # AI javob bermayapti (kvota / uzilish / byudjet) — qolgan 49 taga
                # ham urilish faqat rad javoblari va kunlik byudjetni yoqadi:
                # 2026-10 da kvota tugagach worker daqiqasiga ~100 marta urilib
                # turdi. Keyingi tikda qayta uriniladi.
                return
            else:
                setattr(row, field, vec)
                row.embedding_hash = digest
                row.embedding_stale_at = None
                done["ok"] += 1
            await db.commit()


async def _tick_once() -> dict:
    done = {"ok": 0, "failed": 0, "skipped": 0}
    # YAGONA deadline: ikkala bosqich uni bo'lishadi, aks holda umumiy
    # vaqt Celery chegarasidan oshib task o'ldirilardi.
    deadline = monotonic() + _TIME_BUDGET_SECONDS
    # Bilim bazasi (qaror LE): matn AI'siz tayyorlanadi. Xatosi vektor
    # navbatini TO'XTATMASIN — talaba/vakansiya vektorlari undan muhimroq.
    for step in (knowledge_service.sync_guide, knowledge_service.index_pending):
        try:
            await step()
        except Exception:  # noqa: BLE001
            logger.exception("bilim bazasi: %s yiqildi", step.__name__)
    await _drain(
        Student,
        student_service.embedding_text,
        student_service.build_embedding,
        "profile_embedding",
        done,
        deadline,
        options=(selectinload(Student.skills), selectinload(Student.projects)),
    )
    # Vakansiya matni FAQAT o'z ustunlaridan quriladi (`required_skills` —
    # massiv ustun, munosabat emas), shuning uchun eager yuklama kerak emas.
    await _drain(
        Job, job_service.embedding_text, job_service.build_embedding,
        "job_embedding", done, deadline,
    )
    await _drain(
        KnowledgeChunk, knowledge_service.embedding_text, knowledge_service.build_embedding,
        "embedding", done, deadline,
    )
    if any(done.values()):
        logger.info(
            "embedding: %s yangilandi, %s o'tkazib yuborildi (matn o'zgarmagan), "
            "%s qayta navbatga",
            done["ok"], done["skipped"], done["failed"],
        )
    return done


@celery_app.task(name="app.workers.embedding_tasks.refresh_embeddings")
def refresh_embeddings() -> dict:
    return run_async(_tick_once())


async def pending_count() -> dict:
    """Navbatda nechta qator turibdi — `ops/health` uchun."""
    async with AsyncSessionLocal() as db:
        from sqlalchemy import func

        return {
            "students": (
                await db.execute(
                    select(func.count())
                    .select_from(Student)
                    .where(Student.embedding_stale_at.is_not(None))
                )
            ).scalar_one(),
            "jobs": (
                await db.execute(
                    select(func.count())
                    .select_from(Job)
                    .where(Job.embedding_stale_at.is_not(None))
                )
            ).scalar_one(),
        }


__all__ = ["refresh_embeddings", "pending_count", "settings"]
