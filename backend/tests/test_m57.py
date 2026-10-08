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


# ── 2. Matn ajratish va bo'laklash ────────────────────────────────────────

def _docx(paragraphs: list[str]) -> bytes:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = f'<?xml version="1.0"?><w:document xmlns:w="{ns}"><w:body>{body}</w:body></w:document>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def _pdf(lines: list[str]) -> bytes:
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 800
    for line in lines:
        c.drawString(72, y, line)
        y -= 20
    c.showPage()
    c.save()
    return buf.getvalue()


def test_extract_docx_pdf_and_text() -> None:
    from app.services.knowledge_text import extract_text

    assert extract_text(_docx(["Birinchi band", "Ikkinchi band"]), "nizom.docx") == (
        "Birinchi band\n\nIkkinchi band"
    )
    assert "Amaliyot muddati" in extract_text(_pdf(["Amaliyot muddati 1-iyun"]), "a.PDF")
    assert extract_text("Salom\nDunyo".encode(), "eslatma.md") == "Salom\nDunyo"


def test_extract_reports_reasons() -> None:
    from app.services import knowledge_text
    from app.services.knowledge_text import ExtractError, extract_text

    # Skan qilingan PDF — matn yo'q: xato emas, bo'sh satr (chaqiruvchi "empty" deydi).
    assert extract_text(_pdf([]), "skan.pdf").strip() == ""
    with pytest.raises(ExtractError) as e:
        extract_text(b"not a pdf", "a.pdf")
    assert e.value.code == "unreadable"
    with pytest.raises(ExtractError) as e:
        extract_text(b"MZ", "dastur.exe")
    assert e.value.code == "unsupported"
    with pytest.raises(ExtractError) as e:
        extract_text(b"PK\x03\x04 buzuq", "a.docx")
    assert e.value.code == "unreadable"


def test_docx_bomb_is_refused(monkeypatch) -> None:
    """Siqilgan 1 MB fayl ochilganda gigabayt bo'lishi mumkin — o'qishdan OLDIN tekshiriladi."""
    from app.services import knowledge_text
    from app.services.knowledge_text import ExtractError, extract_text

    monkeypatch.setattr(knowledge_text, "_DOCX_XML_MAX", 50)
    with pytest.raises(ExtractError) as e:
        extract_text(_docx(["x" * 200]), "a.docx")
    assert e.value.code == "too_large"


def test_chunks_are_bounded_overlapping_and_complete() -> None:
    from app.services.knowledge_text import CHUNK_CHARS, CHUNK_OVERLAP, chunk_text

    assert chunk_text("   \n\n ") == []
    assert chunk_text("Qisqa matn.") == ["Qisqa matn."]

    paras = [f"{i}-band. " + ("Talaba hujjatni yuklaydi va xodim tekshiradi. " * 9) for i in range(12)]
    chunks = chunk_text("\n\n".join(paras))
    assert len(chunks) > 1
    assert all(c.strip() for c in chunks)
    assert all(len(c) <= CHUNK_CHARS + CHUNK_OVERLAP + 4 for c in chunks)
    joined = " ".join(" ".join(c.split()) for c in chunks)
    for p in paras:   # hech bir paragraf yo'qolmadi
        assert " ".join(p.split())[:40] in joined
    norm = [" ".join(c.split()) for c in chunks]
    for a, b in zip(norm, norm[1:]):   # qo'shni bo'laklar ustma-ust
        assert a[-50:] in b


def test_long_text_without_sentences_is_split() -> None:
    from app.services.knowledge_text import CHUNK_CHARS, CHUNK_OVERLAP, chunk_text

    chunks = chunk_text("a" * 5000)
    assert len(chunks) >= 4
    assert all(len(c) <= CHUNK_CHARS + CHUNK_OVERLAP + 4 for c in chunks)
