"""MinIO obyektlari bilan student_documents jadvalini solishtiradi.

Yuklash tranzaksiyasi rollback bo'lса (audit/commit xatosi, mijoz uzilishi)
MinIO'да yozuvsiz obyekt qolishi mumkin (versioned bucket). Bu skript ularni
topadi.

    python -m scripts.reconcile_minio            # faqat hisobot
    python -m scripts.reconcile_minio --delete   # yetim obyektlarni o'chirish

Davriy (masalan kunlik) cron sifatida ishlatish tavsiya etiladi.
"""
from __future__ import annotations

import asyncio
import sys
from datetime import UTC, datetime

from sqlalchemy import select

from app.core import storage
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.document import StudentDocument
from scripts.prune import MIN_ORPHAN_AGE


async def main(delete: bool) -> None:
    known: set[str] = set()
    async with AsyncSessionLocal() as db:
        for (path,) in (await db.execute(select(StudentDocument.file_path))).all():
            known.add(storage.object_key(path))

    # Yangi obyekt yetim EMAS: yuklashda fayl qatordan OLDIN yoziladi, ya'ni
    # tranzaksiya hali commit bo'lmagan bo'lishi mumkin.
    cutoff = datetime.now(UTC) - MIN_ORPHAN_AGE
    orphans, young = [], 0
    for obj in storage._client.list_objects(settings.MINIO_BUCKET, recursive=True):
        if obj.object_name in known:
            continue
        if obj.last_modified is None or obj.last_modified > cutoff:
            young += 1
            continue
        orphans.append(obj.object_name)

    print(f"MinIO obyektlari: DB'да {len(known)} ta, yetim {len(orphans)} ta"
          f" (yangi, tegilmadi: {young} ta)")
    for name in orphans:
        print(f"  yetim: {name}")
        if delete:
            storage._client.remove_object(settings.MINIO_BUCKET, name)
    if orphans and delete:
        print(f"{len(orphans)} ta yetim obyekt o'chirildi")


if __name__ == "__main__":
    asyncio.run(main("--delete" in sys.argv))
