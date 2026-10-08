"""M57 — bilim bazasi (RAG, qaror LE).

    docker compose exec -T api python -m pytest -q tests/test_m57.py
"""
from __future__ import annotations

import io
import os
import sys
import uuid
import zipfile
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.knowledge import (  # noqa: E402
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


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


async def _purge(tag: str) -> None:
    async with AsyncSessionLocal() as db:
        await db.execute(
            text("DELETE FROM knowledge_documents WHERE title LIKE :t OR guide_path LIKE :t"),
            {"t": f"%{tag}%"},
        )
        await db.execute(
            text("DELETE FROM audit_log WHERE actor_email LIKE :u"), {"u": f"m57.{tag}%"}
        )
        await db.execute(text("DELETE FROM users WHERE corporate_email LIKE :u"), {"u": f"m57.{tag}%"})
        await db.commit()


async def _doc(tag: str, *, audience: str = STUDENT, status: str = READY, name: str = "a.txt",
               title: str | None = None) -> uuid.UUID:
    async with AsyncSessionLocal() as db:
        d = KnowledgeDocument(
            title=title or f"m57 {tag}", audience=audience, source=UPLOAD,
            file_key=f"student-documents/knowledge/{tag}/{name}", version=1, status=status,
        )
        db.add(d)
        await db.commit()
        return d.id


async def test_chunk_tsv_is_generated_and_cascades() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        doc_id = await _doc(tag)
        async with AsyncSessionLocal() as db:
            db.add(KnowledgeChunk(document_id=doc_id, ord=0, text="Amaliyot arizasi muddati",
                                  text_hash="x"))
            await db.commit()
        async with AsyncSessionLocal() as db:
            n = (await db.execute(text(
                "SELECT count(*) FROM knowledge_chunks WHERE document_id = :d"
                " AND tsv @@ to_tsquery('simple', 'arizasi')"), {"d": doc_id})).scalar_one()
            assert n == 1, "tsvector ustuni avtomatik to'lmadi"
            await db.delete(await db.get(KnowledgeDocument, doc_id))
            await db.commit()
            left = (await db.execute(text(
                "SELECT count(*) FROM knowledge_chunks WHERE document_id = :d"), {"d": doc_id})).scalar_one()
            assert left == 0, "hujjat o'chganda bo'laklari qoldi"
    finally:
        await _purge(tag)


async def test_upload_without_file_key_is_rejected() -> None:
    tag = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        db.add(KnowledgeDocument(title=f"m57 {tag}", audience=STUDENT, source=UPLOAD, version=1))
        with pytest.raises(IntegrityError):
            await db.commit()
