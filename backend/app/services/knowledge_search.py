"""Bilim bazasidan gibrid qidiruv (qaror LE).

Ikki ro'yxat Reciprocal Rank Fusion bilan birlashadi:
  - vektor (kosinus, `KNOWLEDGE_MIN_SIMILARITY` dan past tashlanadi) —
    ma'no bo'yicha va tillararo ("internship" -> "amaliyot");
  - to'liq matnli (`simple`, so'z prefiksi) — aniq atama, raqam, nom;
    vektori hali tayyor bo'lmagan bo'lakni ham topadi.
Auditoriya SQL'da: talabaga faqat `STUDENT` hujjatlari.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from dataclasses import dataclass

from fastapi import HTTPException
from sqlalchemy import Integer, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_pipeline.factory import get_ai_provider
from app.ai_pipeline.prompts.assistant import STAFF_KNOWLEDGE_SYSTEM, knowledge_block
from app.ai_pipeline.schemas import ChatMessage
from app.core import tokens
from app.core.config import settings
from app.core.i18n import t
from app.models.knowledge import READY, STAFF, STUDENT, KnowledgeChunk, KnowledgeDocument

logger = logging.getLogger("ttpu.knowledge")

_TOP_K = 5
_CANDIDATES = 20
_RRF_K = 60
_QCACHE_TTL = 24 * 3600
_WORD = re.compile(r"\w+")
_CITE = re.compile(r"\[(\d{1,2})\]")
# Yordamchi so'zlar (6 harfli prefiks shaklida): `simple` lug'atida to'xtash
# so'zlari yo'q, OR esa ularni hamma hujjatga moslab, manbasiz savolni ham
# "manbali" qilardi ("Yotoqxona haqida ma'lumot bering" -> 4 ta qo'llanma).
# ponytail: qo'lda ro'yxat; yetmasa ts_rank_cd chegarasi yoki IDF.
_STOP = frozenset({
    # uz
    "haqida", "qanday", "qachon", "nima", "nimaga", "nega", "kerak", "mumkin", "uchun",
    "bilan", "bering", "beradi", "lumot", "iltimo", "qayerd", "qaysi", "qancha", "qilish",
    "qilama", "qilsam", "qilay", "bormi", "yoki", "edi", "menga", "sizga", "mening",
    "siznin", "shu", "men", "siz", "biz", "kim", "bor",
    # ru
    "как", "что", "где", "когда", "для", "или", "это", "при", "мне", "нужно", "можно",
    "какой", "какие", "какая", "пожалу", "подска", "расска", "есть", "если", "чтобы",
    # en
    "the", "and", "for", "how", "what", "when", "where", "can", "please", "about", "with",
    "does", "need", "tell", "have", "you", "your", "this", "that", "there", "which", "who",
    "why",
})


@dataclass
class Hit:
    n: int                 # promptdagi raqam, 1 dan
    chunk_id: uuid.UUID
    document_id: uuid.UUID
    title: str
    text: str


def fts_query(q: str) -> str | None:
    """`Hujjatni qanday yuklayman` -> `hujjat:* | qanday:* | yuklay:*`.

    ponytail: 6 harfli prefiks — o'zbekcha qo'shimchalar (-ni, -lar, -ga) uchun
    sodda "o'zak"; yetmay qolsa lug'at yoki pg_trgm.
    """
    return " | ".join(f"{t}:*" for t in _terms(q)) or None


def _terms(q: str) -> list[str]:
    stems = (w[:6] for w in _WORD.findall(q.lower()) if len(w) >= 3)
    return list(dict.fromkeys(t for t in stems if t not in _STOP))


def search_query(turns: list) -> str:
    """Oxirgi talaba xabari; juda qisqa bo'lsa ("ha", "qanday?") oldingisi ham."""
    users = [t.content for t in turns if t.role == "user"]
    if not users:
        return ""
    if len(users[-1].split()) < 4 and len(users) > 1:
        return f"{users[-2]} {users[-1]}"
    return users[-1]


def cited(reply: str, hits: list[Hit]) -> list[Hit]:
    """Javobda `[n]` bilan iqtibos keltirilgan manbalar, har hujjat bir marta."""
    nums = {int(n) for n in _CITE.findall(reply)}
    seen: set[uuid.UUID] = set()
    out: list[Hit] = []
    for h in hits:
        if h.n in nums and h.document_id not in seen:
            seen.add(h.document_id)
            out.append(h)
    return out


async def _query_vector(query: str) -> list[float] | None:
    """Savol vektori — 24 soat keshda: takroriy savol AI'ga qayta ketmaydi."""
    norm = " ".join(query.lower().split())
    key = "knowledge:q:" + hashlib.sha256(norm.encode()).hexdigest()[:32]
    r = tokens.client()
    hit = await r.get(key)
    if hit:
        return json.loads(hit)
    try:
        vec = await get_ai_provider().embed_text(norm)
    except Exception as exc:  # noqa: BLE001 — qidiruv matn bilan davom etadi
        logger.warning("bilim bazasi: savol vektori qurilmadi: %s", exc)
        return None
    await r.set(key, json.dumps(vec), ex=_QCACHE_TTL)
    return vec


async def search(db: AsyncSession, query: str, *, staff: bool) -> list[Hit]:
    if not query.strip():
        return []
    audiences = [STUDENT, STAFF] if staff else [STUDENT]
    base = (
        select(KnowledgeChunk.id, KnowledgeChunk.document_id, KnowledgeDocument.title,
               KnowledgeChunk.text)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(KnowledgeDocument.status == READY, KnowledgeDocument.audience.in_(audiences))
    )
    ranked: list[list] = []
    vec = await _query_vector(query)
    if vec is not None:
        dist = KnowledgeChunk.embedding.cosine_distance(vec)
        ranked.append((await db.execute(
            base.where(KnowledgeChunk.embedding.is_not(None),
                       dist <= 1 - settings.KNOWLEDGE_MIN_SIMILARITY)
            .order_by(dist).limit(_CANDIDATES)
        )).all())
    terms = _terms(query)
    if terms:
        q = func.to_tsquery("simple", " | ".join(f"{t}:*" for t in terms))
        # 2+ mazmunli so'zli savolda bitta tasodifiy moslik manba emas
        # ("Futbol natijalari" -> faqat "natija").
        matched = sum(
            KnowledgeChunk.tsv.op("@@")(func.to_tsquery("simple", f"{t}:*")).cast(Integer)
            for t in terms
        )
        ranked.append((await db.execute(
            base.where(KnowledgeChunk.tsv.op("@@")(q), matched >= min(2, len(terms)))
            .order_by(func.ts_rank_cd(KnowledgeChunk.tsv, q).desc()).limit(_CANDIDATES)
        )).all())
    score: dict[uuid.UUID, float] = {}
    row_of: dict[uuid.UUID, object] = {}
    for rows in ranked:
        for pos, r in enumerate(rows):
            score[r.id] = score.get(r.id, 0.0) + 1 / (_RRF_K + pos + 1)
            row_of[r.id] = r
    best = sorted(score, key=score.__getitem__, reverse=True)[:_TOP_K]
    return [
        Hit(n=i + 1, chunk_id=c, document_id=row_of[c].document_id, title=row_of[c].title,
            text=row_of[c].text)
        for i, c in enumerate(best)
    ]


async def ask(db: AsyncSession, user, question: str, history: list) -> tuple[str, list[Hit]]:
    """Xodim savoli — xodim doirasida qidiruv (STUDENT + STAFF), bir xil manba qoidalari."""
    window = settings.CHAT_HISTORY_LIMIT * 2
    msgs = [ChatMessage(role=h.role, content=h.content) for h in history[-window:]]
    msgs.append(ChatMessage(role="user", content=question))
    hits = await search(db, search_query(msgs), staff=True)
    lang = user.language.value
    try:
        reply = await get_ai_provider().chat(
            messages=msgs, system=STAFF_KNOWLEDGE_SYSTEM + knowledge_block(hits),
            language=lang, temperature=settings.AI_CHAT_TEMPERATURE,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("bilim bazasi: xodim savoliga javob yo'q: %s", exc)
        raise HTTPException(status_code=503, detail=t("assistant.unavailable", lang)) from exc
    return reply, cited(reply, hits)
