"""Hujjatlar ombori — yuklash (MinIO) + AI verifikatsiya navbatga qo'yish."""
from __future__ import annotations

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.core.security import CurrentUser
from app.models.enums import DocType
from app.schemas.document import DocumentOut

router = APIRouter()


@router.post("", response_model=DocumentOut, status_code=202)
async def upload_document(
    user: CurrentUser,
    doc_type: DocType,
    file: UploadFile = File(...),
):
    # TODO (Path A):
    #  1. SHA-256 hash, dedup tekshiruvi
    #  2. storage.put_document(...)
    #  3. student_documents ga PENDING yozuv
    #  4. verification_tasks.verify_document.delay(doc_id)
    raise HTTPException(status_code=501, detail="TODO: Path A — upload + enqueue")


@router.get("/me", response_model=list[DocumentOut])
async def my_documents(user: CurrentUser):
    raise HTTPException(status_code=501, detail="TODO: document_service.list_for_student")
