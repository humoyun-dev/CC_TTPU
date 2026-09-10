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

from sqlalchemy import select

from app.core import storage
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.document import StudentDocument


async def main(delete: bool) -> None:
    known: set[str] = set()
    async with AsyncSessionLocal() as db:
        for (path,) in (await db.execute(select(StudentDocument.file_path))).all():
            known.add(storage.object_key(path))

    orphans = [
        obj.object_name
        for obj in storage._client.list_objects(settings.MINIO_BUCKET, recursive=True)
        if obj.object_name not in known
    ]

    print(f"MinIO obyektlari: DB'да {len(known)} ta, yetim {len(orphans)} ta")
    for name in orphans:
        print(f"  yetim: {name}")
        if delete:
            storage._client.remove_object(settings.MINIO_BUCKET, name)
    if orphans and delete:
        print(f"{len(orphans)} ta yetim obyekt o'chirildi")


if __name__ == "__main__":
    asyncio.run(main("--delete" in sys.argv))
