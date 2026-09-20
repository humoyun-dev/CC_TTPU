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
from app.ai_pipeline.prompts.assistant import CAREER_SYSTEM, INTERVIEW_SYSTEM, skill_gap_prompt
from app.ai_pipeline.schemas import ChatMessage
from app.core.config import settings
from app.core.i18n import t
from app.models.user import User
from app.schemas.assistant import ChatTurn, SkillGapOut
from app.services import job_service, student_service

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


async def chat(user: User, turns: list[ChatTurn], mode: str) -> str:
    # Server tomonда kontekst oynasi cheklovi (mijozga ishonilmaydi)
    window = settings.CHAT_HISTORY_LIMIT * 2
    msgs = [ChatMessage(role=x.role, content=x.content) for x in turns[-window:]]
    return await _chat(msgs, _SYSTEM[mode], user.language.value, _TEMPERATURE[mode])


async def skill_gap(db: AsyncSession, user: User, job_id) -> SkillGapOut:
    student = await student_service.get_by_user(db, user.id)
    # `viewer` VA `student` ikkalasi ham uzatiladi: bu yo'l faqat talabaga
    # ochiq (yuqorida profil topilmasa 404), ya'ni yopiq vakansiya FAQAT xodim
    # yuborgan taklif bo'lsa ko'rinadi. Ilgari bu yerda hech qanday filtr yo'q
    # edi — bitta UUID bilan yopiq vakansiyaning nomi, kompaniyasi, talablari
    # va TO'LIQ TAVSIFI tashqi AI'ga yuborilib, javobda talabaga qaytarilardi.
    job = await job_service.get_or_404(db, job_id, viewer=user, student=student)

    have_any = {s.skill_name.lower() for s in student.skills}
    verified = {s.skill_name for s in student.skills if s.is_verified}
    required = list(job.required_skills)
    # "missing" = umuman ro'yxatда yo'q (tasdiqlanmagan ham "ustida ishlanmoqda" deb hisoblanadi)
    missing = sorted({s for s in required if s.lower() not in have_any})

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
