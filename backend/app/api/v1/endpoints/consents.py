"""Rozilik — TALABA tomoni (reja §8).

Rozilikni faqat talabaning O'ZI beradi va bekor qiladi. Xodim uchun yozish
endpointi YO'Q va bu ataylab: rozilik dalili talabaning o'z amali bo'lishi
kerak (kanal — web/bot — va IP ham saqlanadi, nizo chiqsa shu dalil).

BEKOR QILISH KAFOLATI CHEGARASI (reja §8): bekor qilish KEYINGI kirishni
to'xtatadi. Korxona allaqachon ko'rgan yoki yuklab olgan nusxani qaytarib
olish KAFOLATLANMAYDI — bu matn UI'da ham ko'rsatiladi, aks holda talaba
"o'chirildi" deb tushunardi.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import ClientIP
from app.core.i18n import t
from app.core.database import get_db
from app.core.security import ActingChannel, ActingUser
from app.models.company import Company
from app.models.job import Job
from app.models.placement import ConsentRecord
from app.schemas.candidate_list import ConsentOut, ConsentRespondIn
from app.schemas.job import ApplicationOut
from app.services import candidate_list_service, consent_service, student_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]


@router.post("/candidacies/{candidacy_id}/respond", response_model=ApplicationOut)
async def respond(
    candidacy_id: uuid.UUID,
    payload: ConsentRespondIn,
    user: ActingUser,
    channel: ActingChannel,
    db: DB,
    ip: ClientIP,
) -> ApplicationOut:
    """Taklifga javob: `accept=true` -> rozilik yoziladi va CONSENTED.

    `channel` sarlavhadan aniqlanadi (web yoki bot) — talaba botdan javob
    bergan bo'lsa rozilik dalilida shu yoziladi.
    """
    student = await student_service.get_by_user(db, user.id)
    return await candidate_list_service.student_respond(
        db,
        student,
        candidacy_id,
        accept=payload.accept,
        channel=channel,
        ip=ip,
        note=payload.note,
        document_ids=payload.document_ids,
    )


@router.get("", response_model=list[ConsentOut])
async def my_consents(user: ActingUser, db: DB) -> list[ConsentOut]:
    """Talabaning barcha roziliklari — bekor qilinganlari HAM ko'rinadi.

    Bekor qilinganini yashirmaymiz: talaba "qachon berdim, qachon bekor
    qildim" tarixini ko'rishi kerak.
    """
    student = await student_service.get_by_user(db, user.id)
    # Nomlar JOIN bilan bitta so'rovda: munosabat atributini o'qish (lazy load)
    # async sessiyada `MissingGreenlet` berardi, har qatorga alohida so'rov esa
    # N+1 bo'lardi.
    rows = (
        await db.execute(
            select(
                ConsentRecord,
                Company.name.label("company_name"),
                Job.title.label("job_title"),
            )
            .outerjoin(Company, Company.id == ConsentRecord.company_id)
            .outerjoin(Job, Job.id == ConsentRecord.job_id)
            .where(ConsentRecord.student_id == student.id)
            .order_by(ConsentRecord.granted_at.desc())
        )
    ).all()
    # `model_validate(obj, update=...)` YO'Q — `update` faqat `model_copy` da
    # (pydantic v2). Shu sababli avval validatsiya, keyin nusxa.
    return [
        ConsentOut.model_validate(r[0]).model_copy(
            update={"company_name": r[1], "job_title": r[2]}
        )
        for r in rows
    ]


@router.post("/{consent_id}/revoke", response_model=ConsentOut)
async def revoke(
    consent_id: uuid.UUID, user: ActingUser, db: DB
) -> ConsentOut:
    """Rozilikni bekor qiladi. Keyingi taqdim etish va dosye TO'XTAYDI."""
    student = await student_service.get_by_user(db, user.id)
    consent = (
        await db.execute(
            select(ConsentRecord).where(ConsentRecord.id == consent_id)
        )
    ).scalar_one_or_none()
    # Boshqa talabaning roziligi — mavjud bo'lmagani bilan BIR XIL javob.
    if consent is None or consent.student_id != student.id:
        raise HTTPException(status_code=404, detail=t("consent.not_found"))
    return await consent_service.revoke(db, consent, actor=user)
