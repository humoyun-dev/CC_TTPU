"""Hujjatlar ombori — yuklash (MinIO), dedup, AI verifikatsiyaga navbat, ro'yxat.

To'liq verifikatsiya oqimi (PII mask -> Gemini -> confidence -> status) M2 da
`workers/verification_tasks.py` ichida yoziladi. Bu yerda faqat yozuvni PENDING
holatда yaratib navbatga qo'yamiz.
"""
from __future__ import annotations

import hashlib
import logging
import re
import uuid
from datetime import UTC, datetime

import filetype
from fastapi import HTTPException
from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.core import notifications, storage
from app.core.i18n import t
from app.core.config import settings
from app.models.document import StudentDocument
from app.models.enums import DocStatus, DocType
from app.models.student import Student
from app.models.user import User
from app.schemas.document import DocumentReviewIn, ReviewQueueRow
from app.services import skill_catalog

logger = logging.getLogger("ttpu.document")

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")
_ALLOWED_MIME = {"application/pdf", "image/png", "image/jpeg"}


def _object_name(student_id, doc_type: DocType, file_hash: str, filename: str) -> str:
    safe = _SAFE_NAME.sub("_", filename or "file")[-60:]
    return f"{student_id}/{doc_type.value}/{file_hash[:16]}_{safe}"


async def upload(
    db: AsyncSession,
    student_id,
    *,
    doc_type: DocType,
    data: bytes,
    filename: str,
    content_type: str | None,
) -> StudentDocument:
    if not data:
        raise HTTPException(status_code=400, detail=t("document.empty"))
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413, detail=t("document.too_large", mb=settings.MAX_UPLOAD_MB)
        )

    # #22: mijoz bergan content_type EMAS, haqiqiy magic-byte'ga qaraladi
    kind = filetype.guess(data)
    sniffed = kind.mime if kind else None
    if sniffed not in _ALLOWED_MIME:
        raise HTTPException(
            status_code=415, detail=t("document.bad_type")
        )
    content_type = sniffed

    file_hash = hashlib.sha256(data).hexdigest()
    dup = (
        await db.execute(
            select(StudentDocument).where(
                StudentDocument.student_id == student_id,
                StudentDocument.file_hash == file_hash,
                # Faqat SHU turdagi va rad ETILMAGAN nusxa: rad etilgan faylni
                # qayta yuborish (masalan xodim bilan gaplashib) yangi tekshiruv
                # bo'lishi kerak; ilgari eski REJECTED qator qaytardi.
                StudentDocument.doc_type == doc_type,
                StudentDocument.status != DocStatus.REJECTED,
            )
            .order_by(StudentDocument.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if dup is not None:
        return dup  # idempotent — aynan shu fayl allaqachon yuklangan

    object_name = _object_name(student_id, doc_type, file_hash, filename)
    file_path = await run_in_threadpool(
        storage.put_document, object_name, data, content_type or "application/octet-stream"
    )

    doc = StudentDocument(
        student_id=student_id,
        doc_type=doc_type,
        file_path=file_path,
        file_hash=file_hash,
        content_type=content_type,
    )
    db.add(doc)
    await db.flush()
    await db.refresh(doc)  # server-default: status, ai_extracted_data, vaqt maydonlari
    return doc  # navbatga qo'yish endpointда, tranzaksiya COMMIT bo'lgandan keyin (BackgroundTask)


def enqueue_verification(document_id: str) -> None:
    """verify_document.delay — FAQAT upload tranzaksiyasi commit bo'lgandan keyin
    chaqirилsin (aks holda worker yozuvni topa olmай `not_found` qaytaради)."""
    try:
        from app.workers.verification_tasks import verify_document

        verify_document.delay(document_id)
    except Exception as exc:  # noqa: BLE001 — yozuv PENDING holatда saqlandi, broker vaqtinchalik
        # Yo'qolmaydi: beat `requeue-stale-documents` osilib qolgan PENDING
        # hujjatni qayta navbatga qo'yadi (verification_tasks).
        logger.warning("verify_document navbatga qo'yilmadi (%s): %s", document_id, exc)


async def list_for_student(db: AsyncSession, student_id) -> list[StudentDocument]:
    return list(
        (
            await db.execute(
                select(StudentDocument)
                .where(StudentDocument.student_id == student_id)
                .order_by(StudentDocument.created_at.desc())
            )
        ).scalars()
    )


async def get_for_student(db: AsyncSession, student_id, document_id) -> StudentDocument:
    doc = (
        await db.execute(
            select(StudentDocument).where(StudentDocument.id == document_id)
        )
    ).scalar_one_or_none()
    if doc is None or doc.student_id != student_id:
        raise HTTPException(status_code=404, detail=t("document.not_found"))
    return doc


# ── Mas'ul xodim: Human-in-the-Loop ──────────────────────────────────────

# Xodim oldiga tushishi kerak bo'lgan hujjat: AI shubha qilgani (`NEEDS_REVIEW`)
# YOKI AI tasdiqlagan, lekin xodim hali ko'rmagani. Ikkinchisi ilgari navbatda
# yo'q edi — `is_shareable` esa xodim tasdig'ini (`verified_by`) talab qiladi,
# ya'ni AI ishonch bilan tasdiqlagan CV hech qachon korxonaga ochilmasdi
# (E2E sinovi, 2026-09-30). Ish joyidagi hujjat soni ham SHU shartdan.
AWAITING_STAFF = or_(
    StudentDocument.status == DocStatus.NEEDS_REVIEW,
    and_(
        StudentDocument.status == DocStatus.AI_VERIFIED,
        StudentDocument.verified_by.is_(None),
    ),
)


async def review_queue(
    db: AsyncSession, *, limit: int = 50, offset: int = 0
) -> list[ReviewQueueRow]:
    docs = (
        await db.execute(
            select(StudentDocument)
            .options(selectinload(StudentDocument.student))
            .where(AWAITING_STAFF)
            # AI shubha qilganlari birinchi, keyin eng eskisi.
            .order_by(
                (StudentDocument.status == DocStatus.NEEDS_REVIEW).desc(),
                StudentDocument.created_at,
            )
            .limit(limit)
            .offset(offset)
        )
    ).scalars()
    return [
        ReviewQueueRow(
            id=d.id,
            student_id=d.student_id,
            student_name=f"{d.student.first_name} {d.student.last_name}",
            student_id_number=d.student.student_id_number,
            doc_type=d.doc_type,
            status=d.status,
            ai_confidence_score=float(d.ai_confidence_score)
            if d.ai_confidence_score is not None
            else None,
            ai_extracted_data=d.ai_extracted_data,
            ai_anomaly_detected=d.ai_anomaly_detected,
            review_notes=d.review_notes,
            checks=d.checks,
            download_url=storage.presigned_get_url(storage.object_key(d.file_path)),
            created_at=d.created_at,
        )
        for d in docs
    ]


async def for_staff_view(db: AsyncSession, student_id: uuid.UUID) -> list[dict]:
    """Xodim ko'rinishi uchun talabaning hujjatlari (presigned havola bilan).

    Havola yasash SAQLASH XIZMATIGA boradi. U javob bermasa `None`
    qaytariladi va qolgan ma'lumot baribir ko'rinadi: hujjat havolasi
    butun ariza sahifasini yiqitmasligi kerak (`review_queue` da bu
    xavf yo'q — u sahifaning O'ZI hujjat haqida).
    """
    docs = (
        await db.execute(
            select(StudentDocument)
            .where(StudentDocument.student_id == student_id)
            .order_by(StudentDocument.created_at.desc())
        )
    ).scalars()
    out = []
    for d in docs:
        try:
            url = storage.presigned_get_url(storage.object_key(d.file_path))
        except Exception:  # noqa: BLE001 — saqlash xizmati o'chgan bo'lishi mumkin
            logger.warning("hujjat %s: presigned havola yasalmadi", d.id)
            url = None
        out.append(
            {
                "id": d.id,
                "doc_type": d.doc_type,
                "status": d.status,
                "is_shareable": d.is_shareable,
                "download_url": url,
                "created_at": d.created_at,
                # Admin profili (0022): to'rt holat va AI o'qigan asosiy qiymatlar.
                "checks": d.checks,
                "summary": {
                    k: (d.ai_extracted_data or {}).get(k)
                    for k in ("certificate_type", "score_or_grade", "cefr_level",
                              "language_code", "organization", "position", "extracted_name")
                    if (d.ai_extracted_data or {}).get(k)
                },
                "review_notes": d.review_notes,
            }
        )
    return out


async def apply_review(
    db: AsyncSession, officer: User, document_id, payload: DocumentReviewIn, *, ip: str | None = None
) -> StudentDocument:
    if payload.status not in (DocStatus.AI_VERIFIED, DocStatus.REJECTED, DocStatus.NEEDS_REVIEW):
        raise HTTPException(status_code=400, detail="status faqat AI_VERIFIED / REJECTED / NEEDS_REVIEW")
    doc = (
        await db.execute(
            select(StudentDocument)
            .options(
                selectinload(StudentDocument.student).selectinload(Student.user),
                selectinload(StudentDocument.student).selectinload(Student.skills),
                selectinload(StudentDocument.student).selectinload(Student.languages),
            )
            .where(StudentDocument.id == document_id)
        )
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=404, detail=t("document.not_found"))

    doc.status = payload.status
    doc.review_notes = payload.review_notes
    doc.verified_by = officer.id
    # "Xodim ko'rdi" — qaror qanday bo'lmasin (3-bosqich, to'rt holat).
    doc.reviewed_at = datetime.now(UTC)
    # Officer tasdiqласа — AI yo'lиdаgi nojo'ya ta'sирлар (CEFR daraja, verified
    # ko'nikma, CV ko'nikmalari) shu yerда ham qo'llаnади (aks holда review
    # navbатининг asosий maqsади bekor bo'lади).
    if payload.status == DocStatus.AI_VERIFIED:
        _apply_verified_effects(doc, await skill_catalog.alias_map(db))

    from app.core import audit

    audit.record(
        db, action="document.review", actor=officer, target_type="document",
        target_id=document_id, meta={"status": payload.status.value}, ip=ip,
    )
    # Hujjat + audit + bildirishnoma navbati BIR tranzaksiyada: saqlanmasa
    # xabar ham ketmaydi, saqlansa — navbatdan yetkaziladi (qayta urinish bilan).
    await notifications.notify_document_result(db, doc.student.user, doc)
    await db.commit()
    await db.refresh(doc)
    return doc


def _apply_verified_effects(doc: StudentDocument, amap: dict) -> None:
    """`doc.ai_extracted_data` dan CEFR / verified ko'nikma / CV ko'nikmalari."""
    from types import SimpleNamespace

    from app.workers.verification_tasks import _Outcome, _apply_side_effects, language_result

    x = doc.ai_extracted_data or {}
    out = _Outcome(status=doc.status, reason=None, extracted=x)
    if doc.doc_type == DocType.ENGINEERING_CERTIFICATE and x.get("certificate_type"):
        out.verified_skill = str(x["certificate_type"]).strip()[:100]
    elif doc.doc_type == DocType.LANGUAGE_CERTIFICATE:
        fields = ("certificate_type", "score_or_grade", "cefr_level", "language_code")
        out.cefr, out.language_code = language_result(SimpleNamespace(**{k: x.get(k) for k in fields}))
    elif doc.doc_type == DocType.RESUME_CV:
        out.new_skills = [
            s for s in (x.get("skills") or []) if isinstance(s, str) and s.strip()
        ][:30]
    _apply_side_effects(doc.student, out, document_id=doc.id, amap=amap)


_CERTIFICATES = (DocType.LANGUAGE_CERTIFICATE, DocType.ENGINEERING_CERTIFICATE)


async def source_verify(
    db: AsyncSession, officer: User, document_id, reference: str, *, ip: str | None = None
) -> StudentDocument:
    """Sertifikat rasmiy manbada tekshirildi (3-bosqich, to'rtinchi holat).

    Faqat SERTIFIKAT va faqat TASDIQLANGAN hujjat: CV'ning "manbasi" yo'q,
    rad etilgan hujjatni esa avval ko'rib chiqish yo'li bilan qaytarish
    kerak — aks holda "rad etilgan, lekin manbadan tasdiqlangan" degan
    ma'nosiz holat paydo bo'lardi.
    """
    doc = (
        await db.execute(select(StudentDocument).where(StudentDocument.id == document_id))
    ).scalar_one_or_none()
    if doc is None:
        raise HTTPException(status_code=404, detail=t("document.not_found"))
    if doc.doc_type not in _CERTIFICATES:
        raise HTTPException(status_code=409, detail=t("document.source_only_cert"))
    if doc.status != DocStatus.AI_VERIFIED:
        raise HTTPException(status_code=409, detail=t("document.review_first"))
    doc.source_verified_at = datetime.now(UTC)
    doc.source_verified_by = officer.id
    doc.source_reference = reference.strip()
    from app.core import audit

    audit.record(
        db, action="document.source_verify", actor=officer, target_type="document",
        target_id=doc.id, meta={"reference": doc.source_reference}, ip=ip,
    )
    await db.flush()
    await db.refresh(doc)
    return doc
