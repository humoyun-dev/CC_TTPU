"""Bilim bazasi — xodim hujjatlari va savol-javob (qaror LE)."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import ClientIP
from app.core.config import settings
from app.core.database import get_db
from app.core.i18n import t
from app.core.permissions import Perm, require_perm
from app.models.user import User
from app.schemas.knowledge import AskIn, AskOut, AskSourceOut, Audience, KnowledgeDocumentOut
from app.services import knowledge_search, knowledge_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
Manager = Annotated[User, Depends(require_perm(Perm.KNOWLEDGE_MANAGE))]
Asker = Annotated[User, Depends(require_perm(Perm.KNOWLEDGE_ASK))]


async def _read(file: UploadFile, lang: str) -> bytes:
    limit = settings.MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413,
                            detail=t("knowledge.too_big", lang, mb=settings.MAX_UPLOAD_MB))
    return data


@router.get("/documents", response_model=list[KnowledgeDocumentOut])
async def list_documents(_: Manager, db: DB) -> list[dict]:
    return await knowledge_service.list_documents(db)


@router.post("/documents", response_model=KnowledgeDocumentOut, status_code=status.HTTP_201_CREATED)
async def upload(
    user: Manager, db: DB, ip: ClientIP,
    title: Annotated[str, Form(min_length=1, max_length=200)],
    audience: Annotated[Audience, Form()],
    file: Annotated[UploadFile, File()],
) -> dict:
    data = await _read(file, user.language.value)
    doc = await knowledge_service.create_upload(
        db, title=title, audience=audience, filename=file.filename or "file", data=data,
        content_type=file.content_type, user=user,
    )
    audit.record(db, action="knowledge.upload", actor=user, target_type="knowledge_document",
                 target_id=doc.id, meta={"title": doc.title, "audience": audience, "bytes": len(data)},
                 ip=ip)
    return knowledge_service.doc_out(doc, user.full_name)


@router.put("/documents/{doc_id}", response_model=KnowledgeDocumentOut)
async def update(
    doc_id: uuid.UUID, user: Manager, db: DB, ip: ClientIP,
    title: Annotated[str | None, Form(min_length=1, max_length=200)] = None,
    audience: Annotated[Audience | None, Form()] = None,
    file: Annotated[UploadFile | None, File()] = None,
) -> dict:
    lang = user.language.value
    doc = await knowledge_service.get_upload(db, doc_id, lang)
    data = await _read(file, lang) if file is not None else None
    doc = await knowledge_service.update_document(
        db, doc, title=title, audience=audience, filename=file.filename if file else None,
        data=data, content_type=file.content_type if file else None, lang=lang,
    )
    audit.record(db, action="knowledge.update", actor=user, target_type="knowledge_document",
                 target_id=doc.id, meta={"title": title, "audience": audience,
                                         "file": file is not None}, ip=ip)
    return knowledge_service.doc_out(doc, None)


@router.post("/documents/{doc_id}/reindex", response_model=KnowledgeDocumentOut)
async def reindex(doc_id: uuid.UUID, user: Manager, db: DB) -> dict:
    doc = await knowledge_service.get_upload(db, doc_id, user.language.value)
    return knowledge_service.doc_out(await knowledge_service.reindex(db, doc), None)


@router.delete("/documents/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(doc_id: uuid.UUID, user: Manager, db: DB, ip: ClientIP) -> Response:
    doc = await knowledge_service.get_upload(db, doc_id, user.language.value)
    audit.record(db, action="knowledge.delete", actor=user, target_type="knowledge_document",
                 target_id=doc.id, meta={"title": doc.title}, ip=ip)
    await knowledge_service.delete_document(db, doc)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/ask", response_model=AskOut)
async def ask(payload: AskIn, user: Asker, db: DB) -> AskOut:
    reply, hits = await knowledge_search.ask(db, user, payload.question, payload.history)
    return AskOut(reply=reply, sources=[
        AskSourceOut(n=h.n, title=h.title, document_id=h.document_id, text=h.text) for h in hits
    ])
