"""Profil va vakansiya embeddinglarini qayta quradi.

NEGA (ikki sabab, ikkalasi ham bir xil oqibatga olib keladi):

1. 0006 dan oldin embedding matni yo'nalishni ENUM KODI bilan yozardi
   (`Yo'nalish: COMPUTER_ENGINEERING`), 0006 dan keyin katalogdagi inson
   tilidagi nom bilan yozadi (`Yo'nalish: Kompyuter injiniringi`).
2. Bosqich 3 (reja §9 siyosati) dan oldin VAKANSIYA matni korxona nomini
   o'z ichiga olardi (`Backend dasturchi — EPAM Systems. ...`), endi
   atributsiyasiz quriladi (`mask_job_context`).

Eski va yangi vektorlar bitta pgvector indeksida aralashsa, kosinus masofa
taqqoslash asosi buziladi va saralash balli JIMGINA siljiydi — xato ham, log
ham chiqmaydi. Shu sababli har ikki o'zgarishdan keyin bu skript ishga
tushirilishi SHART. Bir marta yuritish ikkala sababni ham qoplaydi.

    docker compose run --rm -e PYTHONPATH=/app api python scripts/reembed.py
    # faqat sanash (yozmaydi):
    docker compose run --rm -e PYTHONPATH=/app api python scripts/reembed.py --dry-run

Xususiyatlari:
- IDEMPOTENT: qayta ishga tushirish zararsiz, har safar hammasi qayta quriladi.
- Embedding provayderi ishlamasa (Gemini yo'q/limit) — o'sha qator O'TKAZIB
  YUBORILADI va ESKI vektor saqlanadi (`_refresh_embedding` shunday ishlaydi).
  Oxirida nechtasi o'tkazib yuborilgani aytiladi; 0 bo'lmasa qayta ishga tushirish
  kerak. ponytail: navbat/retry yo'q — bir marta ketadigan migratsiya vazifasi
  uchun ortiqcha; muvaffaqiyatsiz qatorlar uchun skriptni qaytadan yuritish yetadi.
- Bo'laklab commit qiladi (`_BATCH`), ya'ni uzilib qolsa bajarilgan ish saqlanadi.
"""
from __future__ import annotations

import asyncio
import sys

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.database import AsyncSessionLocal
from app.models.job import Job
from app.models.student import Student
from app.services import job_service, student_service

_BATCH = 25


async def _reembed_students(dry_run: bool) -> tuple[int, int]:
    done = skipped = 0
    async with AsyncSessionLocal() as db:
        students = list(
            (
                await db.execute(
                    select(Student).options(
                        selectinload(Student.skills), selectinload(Student.program)
                    )
                )
            ).scalars()
        )
        print(f"talabalar: {len(students)}")
        for i, st in enumerate(students, 1):
            before = st.profile_embedding
            if dry_run:
                name = st.program.name_uz
                print(f"  [dry] {st.student_id_number}: {student_service._profile_text(st, name)[:90]}")
                continue
            await student_service._refresh_embedding(db, st)
            if st.profile_embedding is before:
                skipped += 1
                print(f"  O'TKAZILDI {st.student_id_number} (embedding olinmadi)")
            else:
                done += 1
            if i % _BATCH == 0:
                await db.commit()
                print(f"  ... {i}/{len(students)}")
        if not dry_run:
            await db.commit()
    return done, skipped


async def _reembed_jobs(dry_run: bool) -> tuple[int, int]:
    done = skipped = 0
    async with AsyncSessionLocal() as db:
        jobs = list(
            (await db.execute(select(Job).options(selectinload(Job.target_program)))).scalars()
        )
        print(f"vakansiyalar: {len(jobs)}")
        for i, job in enumerate(jobs, 1):
            before = job.job_embedding
            if dry_run:
                name = job.target_program.name_uz
                print(f"  [dry] {job.title}: {job_service._job_text(job, name)[:90]}")
                continue
            await job_service._refresh_embedding(db, job)
            if job.job_embedding is before:
                skipped += 1
                print(f"  O'TKAZILDI {job.title} (embedding olinmadi)")
            else:
                done += 1
            if i % _BATCH == 0:
                await db.commit()
                print(f"  ... {i}/{len(jobs)}")
        if not dry_run:
            await db.commit()
    return done, skipped


async def main() -> None:
    dry_run = "--dry-run" in sys.argv
    if dry_run:
        print("DRY-RUN — hech narsa yozilmaydi\n")

    s_done, s_skip = await _reembed_students(dry_run)
    j_done, j_skip = await _reembed_jobs(dry_run)

    if dry_run:
        return
    print(f"\ntalaba: {s_done} yangilandi, {s_skip} o'tkazildi")
    print(f"vakansiya: {j_done} yangilandi, {j_skip} o'tkazildi")
    if s_skip or j_skip:
        print(
            "\nDIQQAT: o'tkazib yuborilgan qatorlarda ESKI (enum kodi bilan qurilgan)\n"
            "vektor qoldi — ular saralashда noto'g'ri baholanadi. Embedding\n"
            "provayderini tekshirib, skriptni QAYTA ishga tushiring."
        )
        raise SystemExit(1)
    print("\nBarcha embeddinglar katalog nomi bilan qayta qurildi.")


if __name__ == "__main__":
    asyncio.run(main())
