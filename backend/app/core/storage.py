"""MinIO (on-premise S3) klienti — talaba hujjatlari uchun obyektlar ombori.

Fayllar MinIO'da AES-256 (SSE-S3) bilan shifrlanadi; bazada faqat yo'l va SHA-256
hash saqlanadi.
"""
from __future__ import annotations

import logging

import io
from datetime import timedelta

from minio import Minio
from minio.commonconfig import ENABLED
from minio.error import S3Error
from minio.sse import SseS3
from minio.versioningconfig import VersioningConfig

from app.core.config import settings

logger = logging.getLogger("ttpu.storage")

_client = Minio(
    settings.MINIO_ENDPOINT,
    access_key=settings.MINIO_ACCESS_KEY,
    secret_key=settings.MINIO_SECRET_KEY,
    secure=settings.MINIO_SECURE,
)

# Presigned URL'lar brauzerdan ochilishi kerak — cluster ichidagi "minio:9000"
# emas, tashqi manzil (dev: localhost:9000). `region` berilgani uchun SDK region
# aniqlash uchun tarmoqqa chiqmaydi (imzo boshidanoq tashqi host bilan quriladi).
# Tashqi manzil bo'sh bo'lsa ham alohida klient: `_client` da region yo'q, u har
# imzo uchun MinIO'ga so'rov yuborardi — MinIO'siz CI'da hujjat navbati yiqilardi.
_presign_client = Minio(
    settings.MINIO_PUBLIC_ENDPOINT or settings.MINIO_ENDPOINT,
    access_key=settings.MINIO_ACCESS_KEY,
    secret_key=settings.MINIO_SECRET_KEY,
    secure=settings.MINIO_SECURE if settings.MINIO_PUBLIC_SECURE is None else settings.MINIO_PUBLIC_SECURE,
    region="us-east-1",
)


def ensure_bucket() -> None:
    """Bucket mavjudligini ta'minlaydi VA o'qilishini TEKSHIRADI.

    Tekshiruv nega kerak: obyektlar KMS kaliti bilan shifrlanadi
    (`MINIO_KMS_SECRET_KEY`). Kalit o'zgarsa yoki yo'qolsa, bucket
    JOYIDA turadi va yozish ham ishlaydi — lekin ESKI hujjatlarning
    HECH BIRI o'qilmaydi.

    Busiz bu faqat korxona havoladan hujjat ochmoqchi bo'lganda
    bilinardi: eng yomon payt, eng tashqi yuzada. Dev muhitida aynan
    shunday holat yuz berdi va faqat tasodifan topildi.

    Dev'da OGOHLANTIRISH, staging/prod'da esa TEZ YIQILISH: ishlab
    turgan tizimda hujjatlar o'qilmasligi — jimgina davom etish mumkin
    bo'lgan holat emas.
    """
    if not _client.bucket_exists(settings.MINIO_BUCKET):
        try:
            _client.make_bucket(settings.MINIO_BUCKET)
        except S3Error as exc:
            # Bir nechta uvicorn worker bo'sh MinIO'da BIR VAQTDA ishga tushadi:
            # bucket'ni boshqasi yaratib ulgurgan bo'lsa — bu muvaffaqiyat.
            if exc.code not in ("BucketAlreadyOwnedByYou", "BucketAlreadyExists"):
                raise
        _client.set_bucket_versioning(
            settings.MINIO_BUCKET, VersioningConfig(ENABLED)
        )
    try:
        # Bitta obyektni ro'yxatlash yetarli: KMS kaliti yaroqsiz bo'lsa
        # MinIO shu yerda `kms:InvalidCiphertextException` beradi.
        next(iter(_client.list_objects(settings.MINIO_BUCKET, recursive=True)), None)
    except Exception as exc:  # noqa: BLE001
        msg = (
            f"ombor O'QILMADI ({settings.MINIO_BUCKET}): {exc}. "
            "MINIO_KMS_SECRET_KEY obyektlar shifrlangan kalit bilan MOS "
            "kelmasligi mumkin — kalitni zaxira bilan BIRGA saqlang."
        )
        if settings.is_dev:
            logger.warning(msg)
        else:
            raise RuntimeError(msg) from exc


def object_key(file_path: str) -> str:
    """DB'dagi `bucket/key` yo'lidan MinIO obyekt kalitini ajratadi."""
    return file_path.split("/", 1)[1] if "/" in file_path else file_path


def iter_object_keys() -> "list[str]":
    """Ombordagi BARCHA obyekt kalitlari.

    `scripts/prune.py` yetim fayllarni topish uchun ishlatadi: DB qatori
    o'chgan bo'lsa ham fayl omborda qolib ketadi.
    """
    return [
        obj.object_name
        for obj in _client.list_objects(settings.MINIO_BUCKET, recursive=True)
    ]


def young_object_keys(min_age: timedelta) -> set[str]:
    """`min_age` dan YOSH obyektlar (yoshi noma'lum ham) — yetim tozalashda
    tegilmaydi: yuklashda fayl qator commit bo'lishidan OLDIN yoziladi."""
    from datetime import UTC, datetime

    cutoff = datetime.now(UTC) - min_age
    return {
        o.object_name
        for o in _client.list_objects(settings.MINIO_BUCKET, recursive=True)
        if o.last_modified is None or o.last_modified > cutoff
    }


def remove_document(object_name: str) -> None:
    """Obyektni o'chiradi.

    DIQQAT: bucket'da VERSIONING yoqilgan (`ensure_bucket`), ya'ni bu
    "o'chirish belgisi" qo'yadi va eski versiya saqlanib qoladi. To'liq
    yo'q qilish uchun bucket siyosati (lifecycle) kerak — bu ATAYLAB
    shunday: tasodifan o'chirilgan hujjatni qaytarib bo'ladi.
    """
    _client.remove_object(settings.MINIO_BUCKET, object_name)


def put_document(object_name: str, data: bytes, content_type: str) -> str:
    """Faylni yuklaydi, obyekt yo'lini qaytaradi."""
    _client.put_object(
        settings.MINIO_BUCKET,
        object_name,
        io.BytesIO(data),
        length=len(data),
        content_type=content_type,
        sse=SseS3(),
    )
    return f"{settings.MINIO_BUCKET}/{object_name}"


def get_document_bytes(object_name: str) -> bytes:
    resp = _client.get_object(settings.MINIO_BUCKET, object_name)
    try:
        return resp.read()
    finally:
        resp.close()
        resp.release_conn()


def presigned_get_url(object_name: str, expires_minutes: int = 15) -> str:
    return _presign_client.presigned_get_object(
        settings.MINIO_BUCKET, object_name, expires=timedelta(minutes=expires_minutes)
    )
