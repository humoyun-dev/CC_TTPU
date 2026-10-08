"""24/7 karyera yordamchisi — chat, mock interview, skill-gap tahlili.

Barchasi `AIProvider.chat` ustidan (alohida holat mashinasi yo'q — kontekst
mijozdan keladi). AI yo'q/ishlamasa 503.
"""
from __future__ import annotations

import logging

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai_pipeline.factory import get_ai_provider
from app.ai_pipeline.pii_masker import mask_job_context
from app.ai_pipeline.prompts.assistant import (
    CAREER_SYSTEM,
    INTERVIEW_SYSTEM,
    interview_system,
    knowledge_block,
    memory_block,
    profile_block,
    skill_gap_prompt,
)
from app.ai_pipeline.schemas import ChatMessage
from app.core.config import settings
from app.core.i18n import t
from app.models.user import User
from app.schemas.assistant import ChatTurn, SkillGapOut
from app.services import job_service, knowledge_search, memory_service, student_service

logger = logging.getLogger("ttpu.assistant")

_SYSTEM = {"career": CAREER_SYSTEM, "interview": INTERVIEW_SYSTEM}
_TEMPERATURE = {
    "career": settings.AI_CHAT_TEMPERATURE,
    "interview": settings.AI_INTERVIEW_TEMPERATURE,
}


async def _chat(messages: list[ChatMessage], system: str, lang: str, temperature: float) -> str:
    try:
        return await get_ai_provider().chat(
            messages=messages, system=system, language=lang, temperature=temperature
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("assistant chat xatosi: %s", exc)
        raise HTTPException(status_code=503, detail=t("assistant.unavailable", lang)) from exc


async def chat(
    user: User, turns: list[ChatTurn], mode: str, *, db: AsyncSession | None = None,
    job_id=None,
) -> tuple[str, list[knowledge_search.Hit]]:
    # Talaba xotirasi (qaror LF): faqat career rejimi va talaba profili bo'lsa.
    student = memory = None
    if mode == "career" and db is not None:
        student = await student_service.get_by_user(db, user.id, required=False)
        if student is not None:
            memory = await memory_service.get(db, student.id)
    # Server tomonда kontekst oynasi cheklovi (mijozga ishonilmaydi). Xulosa bor
    # bo'lsa oyna qisqa — eskisini xulosa qamraydi.
    # Faqat xulosa YANGI bo'lsa (buferda MEMORY_EVERY dan kam xabar): xulosa ortda
    # qolsa qisqa oyna xabarlarni xulosadan ham, oynadan ham tushirib qo'yardi.
    fresh = (memory_service.has_summary(memory)
             and memory.pending_turns < memory_service.MEMORY_EVERY)
    window = memory_service.MEMORY_WINDOW if fresh else settings.CHAT_HISTORY_LIMIT * 2
    # Xotira faqat career suhbatidan: pastdagi intervyu tarmog'i `student` ni qayta
    # o'rnatadi — vakansiyali sinov suhbati xulosaga tushmasin (review, 2026-10-08).
    remember = student is not None
    msgs = [ChatMessage(role=x.role, content=x.content) for x in turns[-window:]]
    system = _SYSTEM[mode]
    if mode == "interview" and job_id is not None and db is not None:
        # Sinov suhbati TANLANGAN vakansiya uchun (5-bosqich). Ko'rinish
        # qoidasi `skill_gap` bilan bir xil: yopiq vakansiya faqat taklif
        # qilingan talabaga; korxona nomi modelga ketmaydi.
        student = await student_service.get_by_user(db, user.id)
        job = await job_service.get_or_404(db, job_id, viewer=user, student=student)
        ctx = mask_job_context(
            {"title": job.title, "company": job.company_name, "description": job.description}
        )
        system = interview_system(
            job_title=ctx["title"],
            requirements=[*job.required_skills, *job.preferred_skills],
            program=student.program.name_uz if student.program else None,
        )
    hits: list[knowledge_search.Hit] = []
    if mode == "career" and db is not None:
        if student is not None:
            system = system + profile_block(await memory_service.build_profile(db, student))
            system = system + memory_block(memory.summary if memory else {})
        # Bilim bazasi (qaror LE): tartib savollariga faqat manbadan.
        hits = await knowledge_search.search(db, knowledge_search.search_query(msgs), staff=False)
        system = system + knowledge_block(hits)
    reply = await _chat(msgs, system, user.language.value, _TEMPERATURE[mode])
    if remember and msgs and msgs[-1].role == "user":
        await memory_service.note_turn(db, student.id, msgs[-1].content, reply)
    return reply, knowledge_search.cited(reply, hits)


async def skill_gap(db: AsyncSession, user: User, job_id) -> SkillGapOut:
    student = await student_service.get_by_user(db, user.id)
    # `viewer` VA `student` ikkalasi ham uzatiladi: bu yo'l faqat talabaga
    # ochiq (yuqorida profil topilmasa 404), ya'ni yopiq vakansiya FAQAT xodim
    # yuborgan taklif bo'lsa ko'rinadi. Ilgari bu yerda hech qanday filtr yo'q
    # edi — bitta UUID bilan yopiq vakansiyaning nomi, kompaniyasi, talablari
    # va TO'LIQ TAVSIFI tashqi AI'ga yuborilib, javobda talabaga qaytarilardi.
    job = await job_service.get_or_404(db, job_id, viewer=user, student=student)

    # 3-bosqich izohi: ko'nikmalar KATALOG orqali solishtiriladi ("python3" =
    # Python) va loyihadagi ko'nikma ham hisobga olinadi. "Yetishmaydi" —
    # majburiy ko'nikma profilda umuman yo'q (UNKNOWN); tasdiqlanmagan
    # ("ustida ishlanmoqda") yetishmayotgan hisoblanmaydi.
    from app.services import career_service, skill_catalog

    full = await career_service._student(db, user)
    explanation = career_service.student_explanation(
        job, full, await skill_catalog.alias_map(db)
    )
    required = list(job.required_skills)
    missing = sorted(
        it["label"] for it in explanation["skills"]
        if it["kind"] == "REQUIRED" and it["status"] == "UNKNOWN"
    )
    verified = {s.skill_name for s in student.skills if s.is_verified}

    # Reja §9: korxona KIMLIGI tashqi modelga ketmaydi (`mask_job_context`).
    # Yo'l qo'riqchisi (yuqoridagi `get_or_404`) yopiq vakansiyani to'sadi, lekin
    # OCHIQ vakansiyaning ham korxona nomi shu promptda tashqariga chiqardi —
    # qo'riqchi buni qoplamaydi, siyosat alohida qatlam.
    job_ctx = mask_job_context(
        {"title": job.title, "company": job.company_name, "description": job.description}
    )
    prompt = skill_gap_prompt(
        # `get_by_user` `program` ni selectinload bilan yuklaydi.
        program=student.program.name_uz,
        verified_skills=sorted(verified),
        job_title=job_ctx["title"],
        company=job_ctx["company"],
        required_skills=required,
        job_description=job_ctx["description"],
    )
    # missing_skills deterministik — AI yo'q bo'lsa ham foydali; roadmap best-effort
    try:
        roadmap = await get_ai_provider().chat(
            messages=[ChatMessage(role="user", content=prompt)],
            system=CAREER_SYSTEM,
            language=user.language.value,
            temperature=settings.AI_SKILLGAP_TEMPERATURE,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("skill_gap roadmap xatosi: %s", exc)
        roadmap = t("assistant.unavailable", user.language.value)
    return SkillGapOut(missing_skills=missing, roadmap=roadmap)
