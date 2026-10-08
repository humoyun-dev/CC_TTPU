"""Bilim bazasi: hujjatlar, indekslash va qo'llanma sinxroni (qaror LE).

Indekslash SO'ROV ICHIDA EMAS — embedding worker tikida (`index_pending`):
yuklash darhol qaytadi, matn ajratish va bo'laklash fonda. Vektorlarni
mavjud `_drain` to'ldiradi (vaqt budjeti, xesh tekshiruvi, birinchi xatoda
to'xtash — qaror LD).

"Qayta o'qish" PULSIZ: hujjat yangilanganda o'zgarmagan bo'lak (`text_hash`)
eski vektorini saqlaydi; faqat yangi matn navbatga tushadi.
"""
from __future__ import annotations

import hashlib
import logging
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.ai_pipeline.factory import get_ai_provider
from app.core import storage
from app.core.config import settings
from app.core.database import AsyncSessionLocal, run_after_commit
from app.core.i18n import t
from app.models.knowledge import (
    FAILED,
    GUIDE,
    PENDING,
    READY,
    STAFF,
    STUDENT,
    UPLOAD,
    KnowledgeChunk,
    KnowledgeDocument,
)
from app.models.user import User
from app.services.knowledge_text import ExtractError, chunk_text, extract_text

logger = logging.getLogger("ttpu.knowledge")

GUIDE_DIR = Path(__file__).resolve().parents[1] / "knowledge" / "guide"
_GUIDE_AUDIENCE = {"talaba": STUDENT, "xodim": STAFF}


def text_hash(text: str) -> str:
    return hashlib.sha256(text.strip().encode()).hexdigest()


# ── Indekslash ──────────────────────────────────────────────────────────

async def index_pending(limit: int = 3) -> int:
    """Kutayotgan yuklangan hujjatlarni indekslaydi (har tikda ko'pi bilan `limit`).

    ponytail: tik ichida ketma-ket — katta PDF tikni cho'zadi; hujjatlar ko'payib
    navbat sezilsa alohida Celery navbatiga ko'chiriladi.
    """
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            select(KnowledgeDocument.id, KnowledgeDocument.version)
            .where(KnowledgeDocument.status == PENDING, KnowledgeDocument.source == UPLOAD)
            .order_by(KnowledgeDocument.updated_at).limit(limit)
        )).all()
    for doc_id, version in rows:
        try:
            await index_document(doc_id, version)
        except Exception:  # noqa: BLE001 — bitta hujjat navbatni abadiy to'smasin
            logger.exception("bilim bazasi: hujjat indekslanmadi (%s)", doc_id)
            await _fail(doc_id, version, "unreadable", None)
    return len(rows)


async def index_document(doc_id: uuid.UUID, version: int) -> str:
    async with AsyncSessionLocal() as db:
        doc = await db.get(KnowledgeDocument, doc_id)
        if doc is None or doc.version != version or doc.file_key is None:
            return "stale"
        key = doc.file_key
    try:
        data = await run_in_threadpool(storage.get_document_bytes, storage.object_key(key))
    except Exception as exc:  # noqa: BLE001 — ombor vaqtincha yo'q: keyingi tikda
        logger.warning("bilim bazasi: fayl o'qilmadi (%s): %s", doc_id, exc)
        async with AsyncSessionLocal() as db:   # navbat oxiriga — boshqalarni to'smasin
            await db.execute(update(KnowledgeDocument).where(KnowledgeDocument.id == doc_id)
                             .values(updated_at=datetime.now(UTC)))
            await db.commit()
        return "retry"
    try:
        text = extract_text(data, key)
    except ExtractError as exc:
        return await _fail(doc_id, version, exc.code, None)
    return await store_chunks(doc_id, version, text)


async def store_chunks(doc_id: uuid.UUID, version: int, text: str) -> str:
    chunks = chunk_text(text) if text.strip() else []
    digest = text_hash(text)
    if not chunks:
        return await _fail(doc_id, version, "empty", digest)
    if len(chunks) > settings.KNOWLEDGE_MAX_CHUNKS:
        return await _fail(doc_id, version, "too_large", digest)
    async with AsyncSessionLocal() as db:
        doc = await db.get(KnowledgeDocument, doc_id, with_for_update=True)
        if doc is None or doc.version != version:
            return "stale"
        old = {
            h: (emb, eh) for h, emb, eh in (await db.execute(
                select(KnowledgeChunk.text_hash, KnowledgeChunk.embedding,
                       KnowledgeChunk.embedding_hash)
                .where(KnowledgeChunk.document_id == doc_id)
            )).all() if emb is not None
        }
        await db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id))
        now = datetime.now(UTC)
        for i, body in enumerate(chunks):
            h = text_hash(body)
            emb, eh = old.get(h, (None, None))
            db.add(KnowledgeChunk(
                document_id=doc_id, ord=i, text=body, text_hash=h, embedding=emb,
                embedding_hash=eh, embedding_stale_at=None if emb is not None else now,
            ))
        doc.status, doc.error, doc.chunk_count = READY, None, len(chunks)
        doc.content_hash, doc.indexed_at = digest, now
        await db.commit()
    return "ok"


async def _fail(doc_id: uuid.UUID, version: int, code: str, digest: str | None) -> str:
    async with AsyncSessionLocal() as db:
        doc = await db.get(KnowledgeDocument, doc_id, with_for_update=True)
        if doc is None or doc.version != version:
            return "stale"
        # Eski bo'laklar ham ketadi: ular endi boshqa (almashtirilgan) faylniki.
        await db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id))
        doc.status, doc.error, doc.chunk_count = FAILED, code, 0
        # Xeshni yozamiz: buzuq qo'llanma fayli har tikda qayta ishlanmasin.
        doc.content_hash = digest or doc.content_hash
        await db.commit()
    return "failed"


# ── Qo'llanma (repodagi markdown) ───────────────────────────────────────

def _title(text: str, path: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()[:200]
    return Path(path).stem


async def sync_guide(root: Path = GUIDE_DIR) -> dict:
    """Repodagi qo'llanma fayllari bilan bazani tenglashtiradi (har tikda arzon).

    Yangi yoki o'zgargan fayl qayta indekslanadi, o'chirilgani bazadan ketadi,
    o'zgarmagani (`content_hash`) hech qanday ish chaqirmaydi. Prod'ga
    chiqarishda alohida qadam kerak emas.
    """
    files: dict[str, tuple[str, str]] = {}
    for sub, audience in _GUIDE_AUDIENCE.items():
        for p in sorted((root / sub).glob("*.md")):
            files[f"{sub}/{p.name}"] = (audience, p.read_text("utf-8"))
    done = {"added": 0, "updated": 0, "removed": 0}
    todo: list[tuple[uuid.UUID, int, str]] = []
    async with AsyncSessionLocal() as db:
        existing = {d.guide_path: d for d in (await db.execute(
            select(KnowledgeDocument).where(KnowledgeDocument.source == GUIDE))).scalars()}
        for path, doc in existing.items():
            if path not in files:
                await db.delete(doc)
                done["removed"] += 1
        for path, (audience, body) in files.items():
            doc = existing.get(path)
            if doc is not None and doc.content_hash == text_hash(body) and doc.audience == audience:
                continue
            if doc is None:
                doc = KnowledgeDocument(title=_title(body, path), audience=audience, source=GUIDE,
                                        guide_path=path, version=1, status=PENDING)
                db.add(doc)
                done["added"] += 1
            else:
                doc.title, doc.audience = _title(body, path), audience
                doc.version, doc.status = doc.version + 1, PENDING
                done["updated"] += 1
            await db.flush()
            todo.append((doc.id, doc.version, body))
        await db.commit()
    for doc_id, version, body in todo:
        await store_chunks(doc_id, version, body)
    return done


# ── Embedding worker uchun (`embedding_tasks._drain`) ───────────────────

async def embedding_text(db, chunk: KnowledgeChunk) -> str:
    return chunk.text


async def build_embedding(db, chunk: KnowledgeChunk) -> list[float] | None:
    try:
        return await get_ai_provider().embed_text(chunk.text)
    except Exception as exc:  # noqa: BLE001 — bo'lak navbatda qoladi, matnli qidiruv ishlaydi
        logger.warning("bilim bazasi: bo'lak vektori qurilmadi: %s", exc)
        return None


# ── Hujjat amallari (admin API) ─────────────────────────────────────────

ALLOWED_EXT = ("pdf", "docx", "txt", "md")


def _object_name(filename: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename)[-100:] or "file"
    return f"knowledge/{uuid.uuid4().hex}/{safe}"


def _check_ext(filename: str, lang: str) -> None:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXT:
        raise HTTPException(status_code=422, detail=t("knowledge.bad_type", lang))


async def _put(filename: str, data: bytes, content_type: str | None) -> str:
    return await run_in_threadpool(
        storage.put_document, _object_name(filename), data, content_type or "application/octet-stream"
    )


def _remove_later(db: AsyncSession, file_key: str | None) -> None:
    """MinIO obyekti COMMIT'dan keyin o'chadi — rollback bo'lsa qator eski faylga qaraydi."""
    if file_key:
        key = storage.object_key(file_key)
        run_after_commit(db, lambda: _remove_quietly(key))


def _remove_quietly(key: str) -> None:
    """Baza allaqachon o'zgargan — ombor xatosi so'rovni 500 qilmasin; qolgan
    fayl `scripts/prune.py` bilan tozalanadi.

    ponytail: sinxron (commit hook'ida) — MinIO sekinlashsa so'rov kutadi; sezilsa fonga.
    """
    try:
        storage.remove_document(key)
    except Exception as exc:  # noqa: BLE001
        logger.warning("bilim bazasi: eski fayl o'chirilmadi (%s): %s", key, exc)


async def get_upload(db: AsyncSession, doc_id: uuid.UUID, lang: str) -> KnowledgeDocument:
    doc = await db.get(KnowledgeDocument, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail=t("knowledge.not_found", lang))
    if doc.source == GUIDE:
        raise HTTPException(status_code=409, detail=t("knowledge.guide_readonly", lang))
    return doc


async def create_upload(db: AsyncSession, *, title: str, audience: str, filename: str,
                        data: bytes, content_type: str | None, user: User) -> KnowledgeDocument:
    _check_ext(filename, user.language.value)
    doc = KnowledgeDocument(
        title=title.strip(), audience=audience, source=UPLOAD,
        file_key=await _put(filename, data, content_type), mime_type=content_type,
        version=1, status=PENDING, created_by=user.id,
    )
    db.add(doc)
    await db.flush()
    await db.refresh(doc)
    return doc


async def update_document(db: AsyncSession, doc: KnowledgeDocument, *, title: str | None,
                          audience: str | None, filename: str | None, data: bytes | None,
                          content_type: str | None, lang: str) -> KnowledgeDocument:
    if title is not None:
        doc.title = title.strip()
    if audience is not None:
        doc.audience = audience
    if data is not None and filename:
        _check_ext(filename, lang)
        _remove_later(db, doc.file_key)
        doc.file_key, doc.mime_type = await _put(filename, data, content_type), content_type
        doc.version, doc.status, doc.error = doc.version + 1, PENDING, None
    await db.flush()
    await db.refresh(doc)
    return doc


async def reindex(db: AsyncSession, doc: KnowledgeDocument) -> KnowledgeDocument:
    doc.version, doc.status, doc.error = doc.version + 1, PENDING, None
    await db.flush()
    await db.refresh(doc)
    return doc


async def delete_document(db: AsyncSession, doc: KnowledgeDocument) -> None:
    _remove_later(db, doc.file_key)
    await db.delete(doc)        # bo'laklar ON DELETE CASCADE


async def list_documents(db: AsyncSession) -> list[dict]:
    rows = (await db.execute(
        select(KnowledgeDocument, User.full_name)
        .outerjoin(User, User.id == KnowledgeDocument.created_by)
        .order_by(KnowledgeDocument.source.desc(), KnowledgeDocument.updated_at.desc())
    )).all()
    return [doc_out(d, name) for d, name in rows]


def doc_out(d: KnowledgeDocument, created_by_name: str | None) -> dict:
    return {
        "id": d.id, "title": d.title, "audience": d.audience, "source": d.source,
        "status": d.status, "error": d.error, "chunk_count": d.chunk_count,
        "created_by_name": created_by_name, "created_at": d.created_at,
        "updated_at": d.updated_at, "indexed_at": d.indexed_at,
    }
