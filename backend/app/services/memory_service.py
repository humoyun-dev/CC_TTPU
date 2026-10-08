"""Talaba xotirasi (qaror LF): suhbatning ixcham tuzilgan xulosasi.

To'liq suhbat SAQLANMAYDI. Har `career` chat so'rovi hisoblagichni oshiradi;
har `MEMORY_EVERY` talaba xabarida commit'dan keyin fon vazifasi oxirgi
`SUMMARY_TURNS` xabar bilan xulosani yangilaydi (yengil zanjir, qaror LD).
Xulosa bor bo'lsa chat faqat oxirgi `MEMORY_WINDOW` xabarni yuboradi —
eskisini xulosa qamraydi (arzonroq).
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import update as sql_update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_pipeline.factory import get_ai_provider
from app.ai_pipeline.pii_masker import scrub_text
from app.ai_pipeline.prompts.assistant import MEMORY_SYSTEM, memory_update_prompt
from app.ai_pipeline.schemas import ChatMessage
from app.core.database import AsyncSessionLocal, run_after_commit
from app.models.memory import StudentMemory

logger = logging.getLogger("ttpu.memory")

FIELDS = ("goals", "interests", "concerns", "advice_given", "next_steps")
MEMORY_EVERY = 3     # har shuncha talaba xabarida xulosa yangilanadi
# Xulosa bor bo'lsa yuboriladigan oxirgi xabarlar. >= 2 * MEMORY_EVERY bo'lishi SHART:
# aks holda xulosaga hali kirmagan xabar oynadan ham tushib qoladi.
MEMORY_WINDOW = 6
SUMMARY_TURNS = 8    # xulosaga beriladigan oxirgi xabarlar (oyna + bitta juft ustma-ust)
ITEM_MAX = 160
ITEMS_MAX = 5


def clean_summary(data: object) -> dict[str, list[str]]:
    """Faqat ma'lum maydonlar; PII tozalanadi; band uzunligi va soni chegaralanadi."""
    src = data if isinstance(data, dict) else {}
    out: dict[str, list[str]] = {}
    for f in FIELDS:
        raw = src.get(f) or []
        items = raw if isinstance(raw, list) else [raw]
        seen: set[str] = set()
        clean: list[str] = []
        for x in items:
            s = " ".join(scrub_text(str(x)).split())[:ITEM_MAX]
            if s and s.lower() not in seen:
                seen.add(s.lower())
                clean.append(s)
        out[f] = clean[:ITEMS_MAX]
    return out


def parse_summary(raw: str) -> dict[str, list[str]] | None:
    """Model javobidagi JSON; topilmasa yoki maydon yo'q bo'lsa — None (eski xulosa qoladi)."""
    try:
        data = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict) or not any(f in data for f in FIELDS):
        return None
    return clean_summary(data)


def has_summary(memory: StudentMemory | None) -> bool:
    return bool(memory and any((memory.summary or {}).get(f) for f in FIELDS))


async def get(db: AsyncSession, student_id: uuid.UUID) -> StudentMemory | None:
    return await db.get(StudentMemory, student_id)


async def note_turn(db: AsyncSession, student_id: uuid.UUID, turns: list[ChatMessage]) -> bool:
    """Hisoblagichni so'rov tranzaksiyasida oshiradi; har MEMORY_EVERY da navbatga qo'yadi."""
    stmt = (
        insert(StudentMemory)
        .values(student_id=student_id, pending_turns=1, summary={})
        .on_conflict_do_update(
            index_elements=[StudentMemory.student_id],
            set_={"pending_turns": StudentMemory.pending_turns + 1, "updated_at": datetime.now(UTC)},
        )
        .returning(StudentMemory.pending_turns)
    )
    if (await db.execute(stmt)).scalar_one() < MEMORY_EVERY:
        return False
    await db.execute(sql_update(StudentMemory)
                     .where(StudentMemory.student_id == student_id).values(pending_turns=0))
    payload = [{"role": t.role, "content": t.content} for t in turns[-SUMMARY_TURNS:]]
    sid = str(student_id)
    run_after_commit(db, lambda: enqueue_update(sid, payload))
    return True


def enqueue_update(student_id: str, turns: list[dict]) -> None:
    try:
        from app.workers.memory_tasks import update_memory

        update_memory.delay(student_id, turns)
    except Exception as exc:  # noqa: BLE001 — chat javobi allaqachon tayyor; keyingi 3 xabarda qayta
        logger.warning("xotira yangilanishi navbatga qo'yilmadi (%s): %s", student_id, exc)


async def update(student_id: uuid.UUID, turns: list[dict]) -> str:
    """Eski xulosa + yangi xabarlar -> yangilangan xulosa. Xatoda eski xulosa qoladi."""
    async with AsyncSessionLocal() as db:
        row = await db.get(StudentMemory, student_id)
        if row is None:
            return "missing"
        old = clean_summary(row.summary)
    try:
        raw = await get_ai_provider().chat(
            messages=[ChatMessage(role="user", content=memory_update_prompt(old, turns))],
            system=MEMORY_SYSTEM, language="uz", temperature=0.2,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("xotira: AI javob bermadi (%s): %s", student_id, exc)
        return "kept"
    new = parse_summary(raw)
    if new is None:
        logger.warning("xotira: model JSON qaytarmadi (%s)", student_id)
        return "kept"
    # Qator faqat YOZISH paytida bloklanadi: AI chaqiruvi davomida bloklansa
    # talabaning keyingi chat so'rovi kutib qolardi.
    async with AsyncSessionLocal() as db:
        row = await db.get(StudentMemory, student_id, with_for_update=True)
        if row is None:
            return "missing"
        row.summary, row.summarized_at = new, datetime.now(UTC)
        await db.commit()
    return "ok"
