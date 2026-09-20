"""Kuzatuv — TALABA tomoni (reja §11).

Bot inline tugma bilan javob beradi, web esa shu yo'llar orqali. Ikkisi ham
BIR XIL servis funksiyasini chaqiradi (`followup_service.answer`), ya'ni
tekshiruvlar bir joyda: bir martalik token, egalik, joriy savol.

Nega web ham kerak: Telegram bog'lanmagan talaba savolni POCHTADAN oladi va
pochtada tugma yo'q. Web yo'li bo'lmasa u javob bera olmasdi — bu Bosqich 3
va 6 da tuzatilgan "erishib bo'lmaydigan" xatoning aynan o'zi bo'lardi.
"""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.security import ActingChannel, ActingUser
from app.models.application import Application
from app.models.job import Job
from app.models.placement import FollowUpTask
from app.schemas.followup import AnswerIn, FollowUpOut, PendingQuestionOut
from app.services import followup_service, student_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("/pending", response_model=list[PendingQuestionOut])
async def pending(user: ActingUser, db: DB) -> list[PendingQuestionOut]:
    """Javob KUTILAYOTGAN savollar.

    Faqat `question_token` mavjud vazifalar: token ishlatilgach o'chiriladi,
    ya'ni javob berilgan savol bu ro'yxatda QOLMAYDI.
    """
    student = await student_service.get_by_user(db, user.id)
    rows = (
        await db.execute(
            select(FollowUpTask, Job.company_name, Job.title)
            .join(Application, Application.id == FollowUpTask.candidacy_id)
            .join(Job, Job.id == Application.job_id)
            .where(
                Application.student_id == student.id,
                FollowUpTask.question_token.is_not(None),
                FollowUpTask.stopped_at.is_(None),
                FollowUpTask.flagged_for_staff.is_(False),
            )
            .order_by(FollowUpTask.question_sent_at)
        )
    ).all()
    return [
        PendingQuestionOut(
            token=task.question_token,
            stage=task.stage,
            company=company,
            position=position,
            asked_at=task.question_sent_at,
            attempt=task.attempt,
        )
        for task, company, position in rows
    ]


@router.post("/{token}/answer", response_model=FollowUpOut)
async def answer(
    token: str,
    payload: AnswerIn,
    user: ActingUser,
    channel: ActingChannel,
    db: DB,
    ip: ClientIP,
) -> FollowUpOut:
    """Savolga javob. Eski/ishlatilgan token — 404 va bosqich O'ZGARMAYDI."""
    student = await student_service.get_by_user(db, user.id)
    return await followup_service.answer(
        db, token=token, yes=payload.yes, student=student, user=user, channel=channel
    )
