"""Vakansiyalar — talaba lentasi (faqat ACTIVE) + Quick Apply."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.pagination import Paginate
from app.core.security import ActingUser
from app.schemas.job import ApplicationOut, JobOut
from app.services import job_service, student_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("", response_model=list[JobOut])
async def list_active_jobs(user: ActingUser, db: DB, pg: Paginate) -> list[JobOut]:
    """Talaba lentasi. Har qatorda "ariza berilganmi" belgisi ham keladi.

    Belgisiz UI faqat brauzer xotirasiga tayanardi: sahifa yangilangandan
    keyin tugma yana faol bo'lib, talaba bosib 409 olardi.
    """
    jobs = await job_service.list_active(db, limit=pg.limit, offset=pg.offset)
    # `required=False`: xodim yoki profilsiz foydalanuvchi lentani ko'rsa
    # xato bermaydi — belgi shunchaki `false` bo'ladi.
    student = await student_service.get_by_user(db, user.id, required=False)
    applied = await job_service.applied_job_ids(db, student, [j.id for j in jobs])
    return [
        JobOut.model_validate(j).model_copy(update={"applied": j.id in applied})
        for j in jobs
    ]


@router.get("/{job_id}", response_model=JobOut)
async def get_job(job_id: uuid.UUID, user: ActingUser, db: DB) -> JobOut:
    """Bitta vakansiya — lenta kartochkasi va TAKLIF tafsiloti uchun.

    Lentada (`GET /jobs`) faqat `ACTIVE` + `PUBLIC` chiqadi. Bu yo'l esa
    `visible_jobs()` qo'riqchisidan o'tadi, ya'ni taklif qilingan talaba
    (`invited_at IS NOT NULL`) O'ZIGA taklif qilingan YOPIQ vakansiyani ham
    o'qiy oladi. Shu ruxsat servis qatlamida allaqachon bor edi, lekin HTTP
    yo'li yo'q edi — ya'ni "arizalarim"dagi taklifni ko'rgan talaba nima talab
    qilinayotganini bila olmasdi.

    Ko'rish huquqi yo'q bo'lsa javob mavjud bo'lmagan ID bilan BIR XIL (404,
    bir xil matn) — `JobOut` da `visibility` maydoni ham yo'q, aks holda
    talaba o'ziga ko'rsatilgan vakansiya yopiq ekanini bilib olardi.
    """
    # `student` ixtiyoriy: xodim (JOB_READ_PRIVATE) uchun profil shart emas,
    # talaba uchun esa taklif tekshiruvi aynan shu profil bo'yicha ketadi.
    student = await student_service.get_by_user(db, user.id, required=False)
    return await job_service.get_or_404(db, job_id, viewer=user, student=student)


@router.post("/{job_id}/apply", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
async def apply(job_id: uuid.UUID, user: ActingUser, db: DB) -> ApplicationOut:
    student = await student_service.get_by_user(db, user.id)
    return await job_service.apply(db, user, student, job_id)
