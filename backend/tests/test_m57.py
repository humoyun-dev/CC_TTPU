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


# ── 3. Indekslash va qo'llanma ────────────────────────────────────────────

def _bytes_for(monkeypatch, payload: bytes) -> list[str]:
    from app.services import knowledge_service

    asked: list[str] = []

    def fake_get(key):
        asked.append(key)
        return payload

    monkeypatch.setattr(knowledge_service.storage, "get_document_bytes", fake_get)
    return asked


async def _chunks(doc_id) -> list[KnowledgeChunk]:
    async with AsyncSessionLocal() as db:
        return list((await db.execute(
            select(KnowledgeChunk).where(KnowledgeChunk.document_id == doc_id)
            .order_by(KnowledgeChunk.ord))).scalars())


async def test_index_builds_chunks_and_queues_vectors(monkeypatch) -> None:
    from app.services import knowledge_service

    tag = uuid.uuid4().hex[:8]
    try:
        doc_id = await _doc(tag, status=PENDING)
        _bytes_for(monkeypatch, "Amaliyot arizasi 1-iyungacha topshiriladi.".encode())
        assert await knowledge_service.index_document(doc_id, 1) == "ok"
        async with AsyncSessionLocal() as db:
            d = await db.get(KnowledgeDocument, doc_id)
            assert (d.status, d.error, d.chunk_count) == (READY, None, 1)
            assert d.content_hash and d.indexed_at
        (c,) = await _chunks(doc_id)
        assert c.embedding is None and c.embedding_stale_at is not None, "vektor navbatiga tushmadi"
    finally:
        await _purge(tag)


async def test_reindex_reuses_unchanged_vectors(monkeypatch) -> None:
    """Hujjat qayta yuklanganda o'zgarmagan bo'lak uchun AI'ga qayta pul to'lanmaydi."""
    from app.services import knowledge_service

    tag = uuid.uuid4().hex[:8]
    a = "Birinchi bo'lim. " + "Talaba hujjatni yuklaydi. " * 45
    b = "Ikkinchi bo'lim. " + "Xodim tekshiradi. " * 60
    try:
        doc_id = await _doc(tag, status=PENDING)
        _bytes_for(monkeypatch, f"{a}\n\n{b}".encode())
        assert await knowledge_service.index_document(doc_id, 1) == "ok"
        async with AsyncSessionLocal() as db:   # worker vektorlagandek
            await db.execute(text(
                "UPDATE knowledge_chunks SET embedding = CAST(:v AS vector), embedding_hash = text_hash,"
                " embedding_stale_at = NULL WHERE document_id = :d"),
                {"v": str([0.1] * 768), "d": doc_id})
            d = await db.get(KnowledgeDocument, doc_id)
            d.version, d.status = 2, PENDING
            await db.commit()
        _bytes_for(monkeypatch, f"{a}\n\nIkkinchi bo'lim butunlay yangilandi.".encode())
        assert await knowledge_service.index_document(doc_id, 2) == "ok"
        first, *rest = await _chunks(doc_id)
        assert first.embedding is not None and first.embedding_stale_at is None, "vektor qayta ishlatilmadi"
        assert rest and all(c.embedding is None and c.embedding_stale_at for c in rest)
    finally:
        await _purge(tag)


async def test_stale_version_is_not_written(monkeypatch) -> None:
    from app.services import knowledge_service

    tag = uuid.uuid4().hex[:8]
    try:
        doc_id = await _doc(tag, status=PENDING)
        _bytes_for(monkeypatch, b"Eski matn.")
        assert await knowledge_service.index_document(doc_id, 0) == "stale"
        assert await knowledge_service.store_chunks(doc_id, 0, "Eski matn.") == "stale"
        assert await _chunks(doc_id) == []
    finally:
        await _purge(tag)


async def test_failures_are_reported_with_reason(monkeypatch) -> None:
    from app.services import knowledge_service

    tag = uuid.uuid4().hex[:8]
    try:
        empty = await _doc(tag, status=PENDING, name="bo'sh.txt")
        bad = await _doc(tag, status=PENDING, name="dastur.exe")
        big = await _doc(tag, status=PENDING, name="katta.txt")
        _bytes_for(monkeypatch, b"   \n ")
        assert await knowledge_service.index_document(empty, 1) == "failed"
        assert await knowledge_service.index_document(bad, 1) == "failed"
        monkeypatch.setattr(knowledge_service.settings, "KNOWLEDGE_MAX_CHUNKS", 1)
        _bytes_for(monkeypatch, ("Uzun gap. " * 300).encode())
        assert await knowledge_service.index_document(big, 1) == "failed"
        async with AsyncSessionLocal() as db:
            got = {d.id: (d.status, d.error) for d in (await db.execute(
                select(KnowledgeDocument).where(KnowledgeDocument.id.in_([empty, bad, big])))).scalars()}
        assert got == {empty: (FAILED, "empty"), bad: (FAILED, "unsupported"), big: (FAILED, "too_large")}
    finally:
        await _purge(tag)


async def test_storage_error_keeps_pending_and_moves_to_back(monkeypatch) -> None:
    from app.services import knowledge_service

    tag = uuid.uuid4().hex[:8]
    try:
        doc_id = await _doc(tag, status=PENDING)
        async with AsyncSessionLocal() as db:
            before = (await db.get(KnowledgeDocument, doc_id)).updated_at

        def boom(key):
            raise ConnectionError("minio yo'q")

        monkeypatch.setattr(knowledge_service.storage, "get_document_bytes", boom)
        assert await knowledge_service.index_document(doc_id, 1) == "retry"
        async with AsyncSessionLocal() as db:
            d = await db.get(KnowledgeDocument, doc_id)
            assert d.status == PENDING and d.updated_at > before
    finally:
        await _purge(tag)


async def test_guide_sync_follows_files(tmp_path) -> None:
    from app.services import knowledge_service

    tag = uuid.uuid4().hex[:8]
    (tmp_path / "talaba").mkdir()
    (tmp_path / "xodim").mkdir()
    a = tmp_path / "talaba" / f"{tag}-a.md"
    b = tmp_path / "xodim" / f"{tag}-b.md"
    a.write_text(f"# Talaba qo'llanmasi {tag}\n\nHujjat yuklash tartibi.", "utf-8")
    b.write_text("# Xodim qo'llanmasi\n\n2FA yoqish.", "utf-8")

    async def ours() -> dict:
        async with AsyncSessionLocal() as db:
            return {d.guide_path: d for d in (await db.execute(select(KnowledgeDocument).where(
                KnowledgeDocument.guide_path.like(f"%{tag}%")))).scalars()}

    try:
        await knowledge_service.sync_guide(tmp_path)
        docs = await ours()
        da, db_ = docs[f"talaba/{tag}-a.md"], docs[f"xodim/{tag}-b.md"]
        assert (da.audience, da.source, da.status, da.title) == (STUDENT, GUIDE, READY, f"Talaba qo'llanmasi {tag}")
        assert (db_.audience, db_.status) == (STAFF, READY)

        await knowledge_service.sync_guide(tmp_path)            # o'zgarmadi -> ish yo'q
        assert {p: d.version for p, d in (await ours()).items()} == {da.guide_path: 1, db_.guide_path: 1}

        b.write_text("# Xodim qo'llanmasi\n\n2FA va parol.", "utf-8")
        a.unlink()
        await knowledge_service.sync_guide(tmp_path)
        docs = await ours()
        assert list(docs) == [db_.guide_path] and docs[db_.guide_path].version == 2
        assert "parol" in (await _chunks(docs[db_.guide_path].id))[0].text
    finally:
        await knowledge_service.sync_guide()                  # haqiqiy qo'llanmani tiklaymiz
        await _purge(tag)


async def test_real_guide_is_indexed() -> None:
    from app.services import knowledge_service

    await knowledge_service.sync_guide()
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(KnowledgeDocument.audience, KnowledgeDocument.status)
                                 .where(KnowledgeDocument.source == GUIDE))).all()
    assert {a for a, _ in rows} == {STUDENT, STAFF}
    assert all(s == READY for _, s in rows), rows


async def test_tick_indexes_and_embeds(monkeypatch) -> None:
    from app.services import ops_service
    from app.workers import embedding_tasks

    tag = uuid.uuid4().hex[:8]
    try:
        doc_id = await _doc(tag, status=PENDING)
        _bytes_for(monkeypatch, f"Stajirovka tartibi {tag}.".encode())
        await embedding_tasks._tick_once()
        (c,) = await _chunks(doc_id)
        assert c.embedding is not None and c.embedding_stale_at is None
        async with AsyncSessionLocal() as db:
            assert "knowledge" in await ops_service.embedding_health(db)
    finally:
        await _purge(tag)


# ── 4. Qidiruv ────────────────────────────────────────────────────────────

class _Topics:
    """`amaliyot`/`internship` -> e0, qolgani -> e1 (bir-biriga perpendikulyar)."""

    async def embed_text(self, text_: str):
        v = [0.0] * 768
        low = text_.lower()
        v[0 if ("amaliyot" in low or "internship" in low) else 1] = 1.0
        return v


async def _chunk(doc_id, ord_: int, body: str, vec=None) -> uuid.UUID:
    async with AsyncSessionLocal() as db:
        c = KnowledgeChunk(document_id=doc_id, ord=ord_, text=body, text_hash=f"h{ord_}",
                           embedding=vec)
        db.add(c)
        await db.commit()
        return c.id


def test_fts_query_prefixes_words() -> None:
    from app.services.knowledge_search import fts_query

    # "qanday" — yordamchi so'z, qidiruvga kirmaydi (review, 2026-10-08).
    assert fts_query("Hujjatni qanday yuklayman?") == "hujjat:* | yuklay:*"
    assert fts_query("o'qish") == "qish:*"         # apostrof — so'z chegarasi (tsvector ham shunday)
    assert fts_query("a, b!") is None


def test_short_follow_up_includes_previous_question() -> None:
    from types import SimpleNamespace as T

    from app.services.knowledge_search import search_query

    turns = [T(role="user", content="Amaliyot arizasi qachongacha topshiriladi?"),
             T(role="assistant", content="..."), T(role="user", content="ha, qanday?")]
    assert search_query(turns) == "Amaliyot arizasi qachongacha topshiriladi? ha, qanday?"
    assert search_query(turns[:1]) == "Amaliyot arizasi qachongacha topshiriladi?"


def test_cited_returns_each_document_once() -> None:
    from app.services.knowledge_search import Hit, cited

    d1, d2 = uuid.uuid4(), uuid.uuid4()
    hits = [Hit(1, uuid.uuid4(), d1, "Nizom", "a"), Hit(2, uuid.uuid4(), d1, "Nizom", "b"),
            Hit(3, uuid.uuid4(), d2, "Qo'llanma", "c")]
    assert [h.n for h in cited("Javob [2] va [1].", hits)] == [1]
    assert cited("Manbasiz javob", hits) == []


async def test_student_never_gets_staff_chunks(monkeypatch) -> None:
    from app.services import knowledge_search

    tag = uuid.uuid4().hex[:8]
    try:
        stu = await _doc(tag, audience=STUDENT)
        stf = await _doc(tag, audience=STAFF)
        await _chunk(stu, 0, f"maxfiy{tag} talaba uchun", [0.1] * 768)
        await _chunk(stf, 0, f"maxfiy{tag} faqat xodim", [0.1] * 768)
        async with AsyncSessionLocal() as db:
            staff_docs = set((await db.execute(select(KnowledgeDocument.id).where(
                KnowledgeDocument.audience == STAFF))).scalars())
            # Vektor yo'li (soxta provayder — hamma vektor bir yo'nalishda) va matn yo'li.
            student_hits = await knowledge_search.search(db, f"maxfiy{tag}", staff=False)
            staff_hits = await knowledge_search.search(db, f"maxfiy{tag}", staff=True)
        assert stu in {h.document_id for h in student_hits}
        assert not {h.document_id for h in student_hits} & staff_docs, "xodim hujjati talabaga chiqdi"
        assert stf in {h.document_id for h in staff_hits}
    finally:
        await _purge(tag)


async def test_hybrid_finds_by_meaning_and_by_word_and_fuses(monkeypatch) -> None:
    from app.services import knowledge_search

    monkeypatch.setattr(knowledge_search, "get_ai_provider", lambda: _Topics())
    tag = uuid.uuid4().hex[:8]
    e0, e1 = await _Topics().embed_text("amaliyot"), await _Topics().embed_text("boshqa")
    try:
        doc_id = await _doc(tag)
        both = await _chunk(doc_id, 0, f"Amaliyot muddati {tag} 1-iyun", e0)
        word = await _chunk(doc_id, 1, f"Muddati {tag} boshqa narsa", e1)
        novec = await _chunk(doc_id, 2, f"Vektorsiz {tag} bo'lak", None)
        async with AsyncSessionLocal() as db:
            # Inglizcha savol o'zbekcha bo'lakni MA'NO bo'yicha topadi.
            meaning = await knowledge_search.search(db, f"internship deadline zz{tag}", staff=False)
            assert both in {h.chunk_id for h in meaning}
            # Ikkala ro'yxatda ham bor bo'lak birinchi (RRF).
            fused = await knowledge_search.search(db, f"amaliyot muddati {tag}", staff=False)
            assert fused[0].chunk_id == both and word in {h.chunk_id for h in fused}
            # Vektori hali yo'q bo'lak matn orqali topiladi.
            assert novec in {h.chunk_id for h in await knowledge_search.search(
                db, f"vektorsiz {tag}", staff=False)}
            assert [h.n for h in fused] == list(range(1, len(fused) + 1))
    finally:
        await _purge(tag)


async def test_nothing_relevant_returns_nothing(monkeypatch) -> None:
    from app.services import knowledge_search

    monkeypatch.setattr(knowledge_search, "get_ai_provider", lambda: _Topics())
    tag = uuid.uuid4().hex[:8]
    try:
        doc_id = await _doc(tag)
        await _chunk(doc_id, 0, "Amaliyot muddati", await _Topics().embed_text("amaliyot"))
        async with AsyncSessionLocal() as db:
            assert await knowledge_search.search(db, f"qwzx{tag} plmk{tag}", staff=False) == []
    finally:
        await _purge(tag)


async def test_embedding_failure_falls_back_to_words(monkeypatch) -> None:
    from app.services import knowledge_search

    class _Down:
        async def embed_text(self, text_):
            raise RuntimeError("429 RESOURCE_EXHAUSTED")

    monkeypatch.setattr(knowledge_search, "get_ai_provider", lambda: _Down())
    tag = uuid.uuid4().hex[:8]
    try:
        doc_id = await _doc(tag)
        cid = await _chunk(doc_id, 0, f"Stajirovka {tag} tartibi", [0.1] * 768)
        async with AsyncSessionLocal() as db:
            hits = await knowledge_search.search(db, f"stajirovka {tag} pq{uuid.uuid4().hex[:6]}", staff=False)
        assert cid in {h.chunk_id for h in hits}
    finally:
        await _purge(tag)


# ── 5. Talaba yordamchisi ─────────────────────────────────────────────────

async def _student(tag: str):
    from app.models.enums import UserRole
    from app.models.user import User

    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m57.{tag}.stu@turin.uz", email_verified=True, role=UserRole.STUDENT)
        db.add(u)
        await db.commit()
        return u


class _Rec:
    def __init__(self, reply):
        self.reply, self.system = reply, ""

    async def chat(self, *, messages, system=None, language="uz", temperature=None):
        self.system = system or ""
        return self.reply(self.system) if callable(self.reply) else self.reply


async def test_career_chat_grounds_on_sources_and_returns_cited(monkeypatch) -> None:
    import re

    from app.schemas.assistant import ChatTurn
    from app.services import assistant_service

    tag = uuid.uuid4().hex[:8]
    title = f"Amaliyot nizomi {tag}"

    def reply(system: str) -> str:
        n = re.search(rf"\[(\d+)\] {re.escape(title)}", system).group(1)
        return f"Ariza 1-iyungacha topshiriladi [{n}]."

    rec = _Rec(reply)
    monkeypatch.setattr(assistant_service, "get_ai_provider", lambda: rec)
    try:
        doc_id = await _doc(tag, title=title)
        await _chunk(doc_id, 0, f"Amaliyot arizasi {tag} 1-iyungacha topshiriladi.", [0.1] * 768)
        user = await _student(tag)
        async with AsyncSessionLocal() as db:
            text_, sources = await assistant_service.chat(
                user, [ChatTurn(role="user", content=f"Amaliyot arizasi {tag} qachongacha?")],
                "career", db=db)
        assert "MANBALAR:" in rec.system and "1-iyungacha" in rec.system
        assert "<<<" in rec.system and ">>>" in rec.system      # manba ajratilgan (injection)
        assert "AMAL QILMANG" in rec.system
        assert [s.title for s in sources] == [title]
    finally:
        await _purge(tag)


async def test_no_sources_is_said_explicitly(monkeypatch) -> None:
    from app.schemas.assistant import ChatTurn
    from app.services import assistant_service, knowledge_search

    async def nothing(db, query, *, staff):
        return []

    rec = _Rec("Bu haqda ma'lumotim yo'q")
    monkeypatch.setattr(assistant_service, "get_ai_provider", lambda: rec)
    monkeypatch.setattr(knowledge_search, "search", nothing)
    tag = uuid.uuid4().hex[:8]
    try:
        user = await _student(tag)
        async with AsyncSessionLocal() as db:
            _, sources = await assistant_service.chat(
                user, [ChatTurn(role="user", content="Yotoqxona narxi qancha?")], "career", db=db)
        assert "MANBALAR: yo'q" in rec.system and sources == []
    finally:
        await _purge(tag)


async def test_interview_mode_does_not_search(monkeypatch) -> None:
    from app.schemas.assistant import ChatTurn
    from app.services import assistant_service, knowledge_search

    async def boom(*a, **kw):
        raise AssertionError("sinov suhbatida qidiruv bo'lmasligi kerak")

    monkeypatch.setattr(knowledge_search, "search", boom)
    tag = uuid.uuid4().hex[:8]
    try:
        user = await _student(tag)
        async with AsyncSessionLocal() as db:
            reply, sources = await assistant_service.chat(
                user, [ChatTurn(role="user", content="Boshladik")], "interview", db=db)
        assert reply and sources == []
    finally:
        await _purge(tag)


async def test_bot_shows_sources_escaped(monkeypatch) -> None:
    from app.bot import api_client
    from app.bot.handlers.actions import ChatFlow
    from tests.test_m43 import _feed

    async def fake_chat(tg, history):
        return {"reply": "Javob [1]", "sources": [{"n": 1, "title": "Nizom <2026> & tartib"}]}

    monkeypatch.setattr(api_client, "assistant_chat", fake_chat)
    sent, _ = await _feed(monkeypatch, ChatFlow.active, {"history": []}, "Amaliyot qachon?")
    body = "\n".join(getattr(m, "text", "") or "" for m in sent)
    assert "Manbalar" in body and "Nizom &lt;2026&gt; &amp; tartib" in body


# ── 6. Admin API ──────────────────────────────────────────────────────────

def _client():
    import httpx

    from main import app

    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t/api/v1")


async def _token(tag: str, role) -> dict:
    from app.core.security import create_access_token
    from app.models.user import User

    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m57.{tag}.{role.value.lower()}@turin.uz", email_verified=True,
                 role=role, full_name=f"Xodim {tag}")
        db.add(u)
        await db.commit()
        return {"Authorization": f"Bearer {create_access_token(str(u.id), u.role.value)}"}


def _no_minio(monkeypatch) -> dict:
    from app.services import knowledge_service

    seen = {"put": [], "removed": []}
    monkeypatch.setattr(knowledge_service.storage, "put_document",
                        lambda name, data, ct: seen["put"].append(name) or f"student-documents/{name}")
    monkeypatch.setattr(knowledge_service.storage, "remove_document",
                        lambda name: seen["removed"].append(name))
    return seen


async def test_permissions() -> None:
    from app.models.enums import UserRole

    tag = uuid.uuid4().hex[:8]
    try:
        async with _client() as c:
            for role, code in ((UserRole.STUDENT, 403), (UserRole.SUPER_ADMIN, 403),
                               (UserRole.PLACEMENT_OFFICER, 200), (UserRole.DEPARTMENT_HEAD, 200)):
                r = await c.get("/admin/knowledge/documents", headers=await _token(tag, role))
                assert r.status_code == code, (role, r.text)
    finally:
        await _purge(tag)


async def test_upload_replace_delete_flow(monkeypatch) -> None:
    from app.models.enums import UserRole

    seen = _no_minio(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    try:
        h = await _token(tag, UserRole.PLACEMENT_OFFICER)
        async with _client() as c:
            r = await c.post("/admin/knowledge/documents", headers=h,
                             data={"title": f"Nizom {tag}", "audience": "STUDENT"},
                             files={"file": ("nizom.txt", b"Amaliyot tartibi.", "text/plain")})
            assert r.status_code == 201, r.text
            doc = r.json()
            assert (doc["status"], doc["source"], doc["created_by_name"]) == ("PENDING", "UPLOAD", f"Xodim {tag}")
            assert seen["put"][0].startswith("knowledge/") and seen["put"][0].endswith("nizom.txt")

            r = await c.put(f"/admin/knowledge/documents/{doc['id']}", headers=h,
                            data={"audience": "STAFF"},
                            files={"file": ("yangi.txt", b"Yangi matn.", "text/plain")})
            assert r.status_code == 200 and r.json()["audience"] == "STAFF"
            assert r.json()["status"] == "PENDING"
            assert seen["removed"] == [seen["put"][0]], "eski fayl o'chirilmadi"

            r = await c.delete(f"/admin/knowledge/documents/{doc['id']}", headers=h)
            assert r.status_code == 204
            assert seen["removed"][-1] == seen["put"][1]
        async with AsyncSessionLocal() as db:
            assert await db.get(KnowledgeDocument, uuid.UUID(doc["id"])) is None
            actions = set((await db.execute(text(
                "SELECT action FROM audit_log WHERE target_id = :i"), {"i": doc["id"]})).scalars())
        assert {"knowledge.upload", "knowledge.update", "knowledge.delete"} <= actions
    finally:
        await _purge(tag)


async def test_upload_rejects_bad_type_and_size(monkeypatch) -> None:
    from app.core.config import settings
    from app.models.enums import UserRole

    _no_minio(monkeypatch)
    tag = uuid.uuid4().hex[:8]
    try:
        h = await _token(tag, UserRole.PLACEMENT_OFFICER)
        async with _client() as c:
            r = await c.post("/admin/knowledge/documents", headers=h,
                             data={"title": f"X {tag}", "audience": "STUDENT"},
                             files={"file": ("dastur.exe", b"MZ", "application/octet-stream")})
            assert r.status_code == 422 and ".docx" in r.json()["detail"]
            monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 0)
            r = await c.post("/admin/knowledge/documents", headers=h,
                             data={"title": f"X {tag}", "audience": "STUDENT"},
                             files={"file": ("a.txt", b"x", "text/plain")})
            assert r.status_code == 413
    finally:
        await _purge(tag)


async def test_guide_is_read_only() -> None:
    from app.models.enums import UserRole

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            g = KnowledgeDocument(title=f"Qo'llanma {tag}", audience=STUDENT, source=GUIDE,
                                  guide_path=f"talaba/{tag}.md", version=1, status=READY)
            db.add(g)
            await db.commit()
        h = await _token(tag, UserRole.PLACEMENT_OFFICER)
        async with _client() as c:
            assert (await c.put(f"/admin/knowledge/documents/{g.id}", headers=h,
                                data={"title": "x"})).status_code == 409
            assert (await c.delete(f"/admin/knowledge/documents/{g.id}", headers=h)).status_code == 409
            assert (await c.post(f"/admin/knowledge/documents/{g.id}/reindex", headers=h)).status_code == 409
    finally:
        await _purge(tag)


async def test_reindex_bumps_version() -> None:
    from app.models.enums import UserRole

    tag = uuid.uuid4().hex[:8]
    try:
        doc_id = await _doc(tag, status=FAILED)
        h = await _token(tag, UserRole.PLACEMENT_OFFICER)
        async with _client() as c:
            r = await c.post(f"/admin/knowledge/documents/{doc_id}/reindex", headers=h)
        assert r.status_code == 200 and r.json()["status"] == "PENDING"
        async with AsyncSessionLocal() as db:
            assert (await db.get(KnowledgeDocument, doc_id)).version == 2
    finally:
        await _purge(tag)


async def test_staff_ask_sees_staff_documents(monkeypatch) -> None:
    from app.models.enums import UserRole
    from app.services import knowledge_search

    rec = _Rec("Xodim javobi [1]")
    monkeypatch.setattr(knowledge_search, "get_ai_provider", lambda: rec)
    tag = uuid.uuid4().hex[:8]
    try:
        doc_id = await _doc(tag, audience=STAFF, title=f"Ichki tartib {tag}")
        await _chunk(doc_id, 0, f"ichki{tag} 2FA tiklash tartibi", None)
        h = await _token(tag, UserRole.DEPARTMENT_HEAD)
        async with _client() as c:
            r = await c.post("/admin/knowledge/ask", headers=h,
                             json={"question": f"ichki{tag} qanday?", "history": []})
        assert r.status_code == 200, r.text
        body = r.json()
        assert "Ichki tartib" in rec.system
        if body["sources"]:
            assert {"n", "title", "document_id", "text"} <= set(body["sources"][0])
    finally:
        await _purge(tag)


async def test_prune_keeps_knowledge_files(monkeypatch, capsys) -> None:
    from app.core import storage
    from scripts import prune

    tag = uuid.uuid4().hex[:8]
    try:
        await _doc(tag, name="nizom.pdf")
        ours = f"knowledge/{tag}/nizom.pdf"
        monkeypatch.setattr(storage, "iter_object_keys", lambda: [ours, f"junk/{tag}"])
        await prune._orphan_objects(apply=False)
        out = capsys.readouterr().out
        assert f"junk/{tag}" in out and ours not in out, "bilim bazasi fayli yetim deb topildi"
    finally:
        await _purge(tag)


# ── Yakuniy review tuzatishlari (2026-10-08) ──────────────────────────────

async def test_nul_bytes_are_stripped(monkeypatch) -> None:
    """UTF-16 .txt yoki ba'zi PDF shriftlari matnga NUL beradi — Postgres uni rad etadi."""
    from app.services import knowledge_service

    tag = uuid.uuid4().hex[:8]
    try:
        doc_id = await _doc(tag, status=PENDING, name="utf16.txt")
        _bytes_for(monkeypatch, "Ariza tartibi".encode("utf-16-le"))
        assert await knowledge_service.index_document(doc_id, 1) == "ok"
        (c,) = await _chunks(doc_id)
        assert "\x00" not in c.text and "Ariza" in c.text
    finally:
        await _purge(tag)


async def test_bad_document_does_not_block_the_queue(monkeypatch) -> None:
    """Kutilmagan xato (buzuq DOCX, zlib) bitta hujjatni FAILED qiladi — navbat to'xtamaydi.

    Ilgari xato `index_pending` siklidan chiqib ketardi; hujjat PENDING va eng
    eski bo'lib qolar, har tikda birinchi olinib, keyingi yuklanganlar hech
    qachon indekslanmasdi.
    """
    from app.services import knowledge_service

    tag = uuid.uuid4().hex[:8]
    try:
        bad = await _doc(tag, status=PENDING, name="buzuq.txt")
        good = await _doc(tag, status=PENDING, name="yaxshi.txt")
        async with AsyncSessionLocal() as db:   # yomoni navbatda birinchi
            await db.execute(text("UPDATE knowledge_documents SET updated_at = '2000-01-01'"
                                  " WHERE id = :i"), {"i": bad})
            await db.commit()
        _bytes_for(monkeypatch, b"Stajirovka tartibi.")
        real = knowledge_service.extract_text

        def flaky(data, key):
            if key.endswith("buzuq.txt"):
                raise RuntimeError("zlib.error: invalid stored block lengths")
            return real(data, key)

        monkeypatch.setattr(knowledge_service, "extract_text", flaky)
        await knowledge_service.index_pending()
        async with AsyncSessionLocal() as db:
            got = {d.id: (d.status, d.error) for d in (await db.execute(
                select(KnowledgeDocument).where(KnowledgeDocument.id.in_([bad, good])))).scalars()}
        assert got == {bad: (FAILED, "unreadable"), good: (READY, None)}
    finally:
        await _purge(tag)


async def test_common_words_do_not_pull_sources(monkeypatch) -> None:
    """"haqida", "ma'lumot", "bering" hamma hujjatda bor — ular manba topmasin."""
    from app.services import knowledge_search

    monkeypatch.setattr(knowledge_search, "get_ai_provider", lambda: _Topics())
    tag = uuid.uuid4().hex[:8]
    try:
        doc_id = await _doc(tag)
        await _chunk(doc_id, 0, "Hujjat haqida ma'lumot bering: qachon va qanday topshiriladi.", None)
        async with AsyncSessionLocal() as db:
            off = await knowledge_search.search(db, "Yotoqxona haqida ma'lumot bering", staff=False)
            on = await knowledge_search.search(db, "Hujjat qachon topshiriladi?", staff=False)
        assert doc_id not in {h.document_id for h in off}, "yordamchi so'zlar manba topdi"
        assert doc_id in {h.document_id for h in on}, "mazmunli so'z endi topilmayapti"
    finally:
        await _purge(tag)


async def test_delete_survives_storage_failure(monkeypatch) -> None:
    """Baza o'zgargach MinIO xatosi DELETE ni 500 qilmasin (fayl prune bilan tozalanadi)."""
    from app.models.enums import UserRole
    from app.services import knowledge_service

    _no_minio(monkeypatch)

    def boom(name):
        raise ConnectionError("minio yo'q")

    monkeypatch.setattr(knowledge_service.storage, "remove_document", boom)
    tag = uuid.uuid4().hex[:8]
    try:
        h = await _token(tag, UserRole.PLACEMENT_OFFICER)
        async with _client() as c:
            r = await c.post("/admin/knowledge/documents", headers=h,
                             data={"title": f"Nizom {tag}", "audience": "STUDENT"},
                             files={"file": ("nizom.txt", b"Matn.", "text/plain")})
            doc_id = r.json()["id"]
            r = await c.delete(f"/admin/knowledge/documents/{doc_id}", headers=h)
        assert r.status_code == 204
        async with AsyncSessionLocal() as db:
            assert await db.get(KnowledgeDocument, uuid.UUID(doc_id)) is None
    finally:
        await _purge(tag)


async def test_one_incidental_word_is_not_a_source(monkeypatch) -> None:
    """Jonli tekshiruv: "Futbol natijalari" faqat "natija" so'zi bilan manba topardi.

    Savolda 2+ mazmunli so'z bo'lsa, matnli moslik kamida ikkitasini topishi shart.
    """
    from app.services import knowledge_search

    monkeypatch.setattr(knowledge_search, "get_ai_provider", lambda: _Topics())
    tag = uuid.uuid4().hex[:8]
    try:
        doc_id = await _doc(tag)
        await _chunk(doc_id, 0, "Natija botga va portaldagi bildirishnomalarga keladi.", None)
        async with AsyncSessionLocal() as db:
            off = await knowledge_search.search(db, "Futbol natijalari", staff=False)
            two = await knowledge_search.search(db, "Natija botga qachon keladi?", staff=False)
            one = await knowledge_search.search(db, "natijalar", staff=False)
        assert doc_id not in {h.document_id for h in off}, "bitta tasodifiy so'z manba topdi"
        assert doc_id in {h.document_id for h in two}
        assert doc_id in {h.document_id for h in one}, "bir so'zli savol topilmay qoldi"
    finally:
        await _purge(tag)
