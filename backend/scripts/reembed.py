"""Profil va vakansiya embeddinglarini qayta qurishga NAVBATGA qo'yadi.

NEGA (uchta sabab, uchalasi ham bir xil oqibatga olib keladi):

1. 0006 dan oldin embedding matni yo'nalishni ENUM KODI bilan yozardi
   (`Yo'nalish: COMPUTER_ENGINEERING`), 0006 dan keyin katalogdagi inson
   tilidagi nom bilan yozadi (`Yo'nalish: Kompyuter injiniringi`).
2. Bosqich 3 (reja §9 siyosati) dan oldin VAKANSIYA matni korxona nomini
   o'z ichiga olardi (`Backend dasturchi — EPAM Systems. ...`), endi
   atributsiyasiz quriladi (`mask_job_context`).
3. EMBEDDING MODELI almashsa (Gemini <-> local, yoki model versiyasi) MATN
   o'zgarmaydi, lekin vektor fazosi butunlay boshqa bo'ladi.

Eski va yangi vektorlar bitta pgvector indeksida aralashsa, kosinus masofa
taqqoslash asosi buziladi va saralash balli JIMGINA siljiydi — xato ham, log
ham chiqmaydi. Shu sababli har uch o'zgarishdan keyin bu skript ishga
tushirilishi SHART.

SKRIPT O'ZI HISOBLAMAYDI. 0013 dan beri vektorni WORKER quradi
(`app/workers/embedding_tasks.py`): navbat DB'da, poyga himoyasi
(`FOR UPDATE SKIP LOCKED`), vaqt budjeti va zaharli qatorni navbat oxiriga
surish — hammasi o'sha yerda. Bu yerda ikkinchi nusxasini yozish ikkisining
vaqt o'tib ajralib ketishini anglatardi. Skript faqat navbatga qo'yadi:

  - `embedding_stale_at = now()` — qator worker navbatiga tushadi;
  - `embedding_hash = NULL` — busiz worker "matn o'zgarmagan" deb O'TKAZIB
    YUBORARDI (0015 keshi) va 3-sabab bo'yicha qayta qurish UMUMAN
    bo'lmasdi.

    docker compose run --rm -e PYTHONPATH=/app api python scripts/reembed.py
    # faqat sanash (yozmaydi):
    docker compose run --rm -e PYTHONPATH=/app api python scripts/reembed.py --dry-run

Keyin borishini `GET /admin/ops/health` dagi `embeddings` bo'limidan kuzating:
`pending` nolga tushganda qayta qurish tugagan, `stuck` o'ssa AI xizmati
javob bermayapti.

IDEMPOTENT: qayta ishga tushirish zararsiz — bitta UPDATE, xuddi shu holat.
ESKI VEKTOR O'CHIRILMAYDI: yangisi hisoblanguncha qator pgvector
saralashida qoladi (`embedding_tasks` shunday ishlaydi).
"""
from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.orm import selectinload

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.job import Job
from app.models.student import Student
from app.services import job_service, student_service

# (nom, model, matn quruvchi, eager yuklamalar).
#
# Yuklamalar matn quruvchiga kerak: `_profile_text` `student.skills` ga
# murojaat qiladi va async sessiyada lazy load `MissingGreenlet` beradi.
# Vakansiya matni faqat o'z ustunlaridan quriladi (`required_skills` —
# massiv ustun, munosabat emas).
_TABLES = (
    ("talabalar", Student, student_service.embedding_text,
     (selectinload(Student.skills), selectinload(Student.projects))),
    ("vakansiyalar", Job, job_service.embedding_text, ()),
)

# Quruq ishda nechta namuna matn ko'rsatiladi.
_SAMPLES = 3


async def _preview(db, label, model, build_text, options) -> None:
    total = (await db.execute(select(func.count()).select_from(model))).scalar_one()
    print(f"{label}: {total}")
    q = select(model).limit(_SAMPLES)
    if options:
        q = q.options(*options)
    for row in (await db.execute(q)).scalars():
        print(f"  [dry] {(await build_text(db, row))[:90]}")


async def _enqueue(db, model) -> int:
    """Hamma qatorni navbatga qo'yadi va barmoq izini TOZALAYDI."""
    res = await db.execute(
        update(model).values(embedding_stale_at=datetime.now(UTC), embedding_hash=None)
    )
    return res.rowcount


async def main() -> None:
    dry_run = "--dry-run" in sys.argv
    async with AsyncSessionLocal() as db:
        if dry_run:
            print("DRY-RUN — hech narsa yozilmaydi\n")
            for label, model, build_text, options in _TABLES:
                await _preview(db, label, model, build_text, options)
            return

        total = 0
        for label, model, _, _ in _TABLES:
            n = await _enqueue(db, model)
            total += n
            print(f"{label}: {n} qator navbatga qo'yildi")
        await db.commit()

    print(
        f"\n{total} qator navbatda. Vektorlarni worker quradi — u har "
        f"{settings.EMBEDDING_TICK_SECONDS} soniyada navbatdan oladi.\n"
        "Borishini kuzating: GET /admin/ops/health -> embeddings.pending"
        " (nolga tushsa tugadi), embeddings.stuck (o'ssa AI javob bermayapti)."
    )


if __name__ == "__main__":
    asyncio.run(main())
