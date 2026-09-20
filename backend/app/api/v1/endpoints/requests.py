"""Bandlik arizasi — talaba tomoni.

Bot va web SHU endpointlarni ishlatadi (`ActingUser` ikkalasini ham qabul
qiladi) — kanalga qarab alohida biznes qoidasi yo'q (reja §6).

Xodim tomoni `endpoints/admin.py` da, `REQUEST_REVIEW` ruxsati bilan.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.pagination import Paginate
from app.core.security import ActingChannel, ActingUser
from app.models.enums import RequestType
from app.schemas.request import (
    DraftOut,
    RequestDraftPatch,
    RequestOut,
    RequestSubmitIn,
)
from app.services import request_service, student_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]


def _draft_out(request) -> DraftOut:
    draft = request.draft_data or {}
    return DraftOut(
        request_id=request.id,
        type=request.type,
        status=request.status,
        draft_data=draft,
        # Keyingi savolni SERVER aytadi: bot FSM'i faqat kursorni saqlaydi va
        # web'da to'ldirilgan maydon qayta so'ralmaydi (reja §6).
        next_field=request_service.next_field(draft),
        missing=request_service.missing_required(draft),
    )


@router.get("/me", response_model=list[RequestOut])
async def list_my_requests(user: ActingUser, db: DB, pg: Paginate) -> list[RequestOut]:
    student = await student_service.get_by_user(db, user.id)
    return list(
        await request_service.list_mine(db, student, limit=pg.limit, offset=pg.offset)
    )


@router.get("/me/draft/{req_type}", response_model=DraftOut | None)
async def peek_draft(
    req_type: RequestType, user: ActingUser, db: DB
) -> DraftOut | None:
    """Mavjud qoralamani qaytaradi. HECH NARSA YARATMAYDI.

    WEB shu yo'ldan foydalanadi: forma ochilishi DB'ga yozmasligi kerak.
    Botda boshlangan qoralama shu yerda ham QAYTADI, ya'ni reja §6 qabul
    mezoni ("botda boshlangan qoralamani web'da davom ettirish") saqlanadi.

    Qoralama bo'lmasa `null` — forma bo'sh ochiladi va qator ARIZA
    YUBORILGANDA yaratiladi (`POST /requests/me` o'zi `get_or_create`
    qiladi).
    """
    student = await student_service.get_by_user(db, user.id)
    request = await request_service.find_open_draft(db, student, req_type)
    return _draft_out(request) if request is not None else None


# DIQQAT: "/me/{request_id}" marshruti SHUNDAN KEYIN e'lon qilinadi.
# FastAPI marshrutlarni E'LON TARTIBIDA solishtiradi, ya'ni u yuqorida
# bo'lsa "/me/draft/JOB" ni ham tutib olib "draft" ni UUID deb o'qishga
# urinardi va 422 qaytarardi.
@router.get("/me/{request_id}", response_model=RequestOut)
async def get_my_request(request_id: uuid.UUID, user: ActingUser, db: DB) -> RequestOut:
    student = await student_service.get_by_user(db, user.id)
    return await request_service.get_for_student(db, student, request_id)


@router.post("/me/draft/{req_type}", response_model=DraftOut)
async def open_draft(req_type: RequestType, user: ActingUser, db: DB) -> DraftOut:
    """Qoralamani ochadi yoki MAVJUDINI davom ettiradi (GET-OR-CREATE).

    BOT shu yo'ldan foydalanadi (`app/bot/api_client.py`): botda talaba
    anketani ATAYLAB boshlaydi ("yozishni boshlash"), ya'ni yaratish
    to'g'ri. Web esa yuqoridagi `GET` ni ishlatadi.
    """
    student = await student_service.get_by_user(db, user.id)
    request = await request_service.get_or_create_draft(
        db, student, req_type, created_by=user.id
    )
    return _draft_out(request)


@router.patch("/me/draft/{request_id}", response_model=DraftOut)
async def save_draft(
    request_id: uuid.UUID, payload: RequestDraftPatch, user: ActingUser, db: DB
) -> DraftOut:
    """Qoralamaga qism-qism yozadi — bot har qadamdan keyin chaqiradi.

    Bot restart bo'lsa ham javoblar YO'QOLMAYDI: ular FSM'da emas, DB'da
    (reja §6, kamchilik #2).
    """
    student = await student_service.get_by_user(db, user.id)
    request = await request_service.get_for_student(db, student, request_id)
    request = await request_service.save_draft(db, request, payload.patch)
    return _draft_out(request)


@router.post("/me", response_model=RequestOut, status_code=status.HTTP_201_CREATED)
async def submit_request(
    payload: RequestSubmitIn,
    user: ActingUser,
    db: DB,
    ip: ClientIP,
    channel: ActingChannel,
) -> RequestOut:
    """Arizani yuboradi. Takroriy yuborish DUBLIKAT yaratmaydi.

    `channel` FAQAT auditga yoziladi (`status_events.source`) — biznes qoidasi
    bot va web uchun BIR XIL (reja §6).
    """
    student = await student_service.get_by_user(db, user.id)
    return await request_service.submit(
        db, student, payload, actor=user, source=channel
    )
