"""MinIO (on-premise S3) klienti — talaba hujjatlari uchun obyektlar ombori.

Fayllar MinIO'da AES-256 (SSE-S3) bilan shifrlanadi; bazada faqat yo'l va SHA-256
hash saqlanadi.
"""
from __future__ import annotations

import io
from datetime import timedelta

from minio import Minio
from minio.commonconfig import ENABLED
from minio.sse import SseS3
from minio.versioningconfig import VersioningConfig

from app.core.config import settings

_client = Minio(
    settings.MINIO_ENDPOINT,
    access_key=settings.MINIO_ACCESS_KEY,
    secret_key=settings.MINIO_SECRET_KEY,
    secure=settings.MINIO_SECURE,
)

# Presigned URL'lar brauzerdan ochilishi kerak — cluster ichidagi "minio:9000"
# emas, tashqi manzil (dev: localhost:9000). `region` berilgani uchun SDK region
# aniqlash uchun tarmoqqa chiqmaydi (imzo boshidanoq tashqi host bilan quriladi).
_presign_client = (
    Minio(
        settings.MINIO_PUBLIC_ENDPOINT,
        access_key=settings.MINIO_ACCESS_KEY,
        secret_key=settings.MINIO_SECRET_KEY,
        secure=settings.MINIO_SECURE,
        region="us-east-1",
    )
    if settings.MINIO_PUBLIC_ENDPOINT
    else _client
)


def ensure_bucket() -> None:
    """Bucket mavjudligini ta'minlaydi (startup'da chaqiriladi)."""
    if not _client.bucket_exists(settings.MINIO_BUCKET):
        _client.make_bucket(settings.MINIO_BUCKET)
        _client.set_bucket_versioning(
            settings.MINIO_BUCKET, VersioningConfig(ENABLED)
        )


def object_key(file_path: str) -> str:
    """DB'dagi `bucket/key` yo'lidan MinIO obyekt kalitini ajratadi."""
    return file_path.split("/", 1)[1] if "/" in file_path else file_path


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
