"""Hujjatlar ombori — yuklash (MinIO) + AI verifikatsiya navbatga qo'yish.

Uch kanaldan ishlaydi (Web / TWA / bot): auth `ActingUser` orqali.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import ClientIP
from app.core.config import settings
from app.core.database import get_db, run_after_commit
from app.core.security import ActingUser
from app.models.enums import DocType
from app.schemas.document import DocumentOut
from app.services import document_service, student_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]


@router.post("", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    user: ActingUser,
    db: DB,
    ip: ClientIP,
    doc_type: Annotated[DocType, Form()],
    file: Annotated[UploadFile, File()],
) -> DocumentOut:
    student = await student_service.get_by_user(db, user.id)
    limit = settings.MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(limit + 1)  # ko'pi bilan limit+1 bayt RAM'ga
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"Fayl {settings.MAX_UPLOAD_MB} MB dan katta")
    doc = await document_service.upload(
        db,
        student.id,
        doc_type=doc_type,
        data=data,
        filename=file.filename or "file",
        content_type=file.content_type,
    )
    audit.record(
        db, action="document.upload", actor=user, target_type="document", target_id=doc.id,
        meta={"doc_type": doc_type.value, "bytes": len(data)}, ip=ip,
    )
    # navbatga faqat COMMIT'dan keyin — worker yozuvni topolmай "not_found" qaytarmasin
    doc_id = str(doc.id)
    run_after_commit(db, lambda: document_service.enqueue_verification(doc_id))
    return doc


@router.get("", response_model=list[DocumentOut])
async def my_documents(user: ActingUser, db: DB) -> list[DocumentOut]:
    student = await student_service.get_by_user(db, user.id)
    return await document_service.list_for_student(db, student.id)


@router.get("/{document_id}", response_model=DocumentOut)
async def get_document(document_id: uuid.UUID, user: ActingUser, db: DB) -> DocumentOut:
    student = await student_service.get_by_user(db, user.id)
    return await document_service.get_for_student(db, student.id, document_id)
