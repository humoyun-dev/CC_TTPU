"""Korxonalar — FAQAT xodim tomoni (reja §7).

Talabaga korxona ro'yxati KERAK EMAS va berilmaydi: u vakansiya kartochkasida
korxona nomini ko'radi, xolos. Ichki izoh, hamkorlik holati va kontaktlar
bandlik markazining ichki ma'lumoti.

Korxonaning O'ZI uchun ko'rinish Bosqich 6 da, maxsus havola orqali —
`CompanyPublicOut` sxemasi shu uchun allaqachon ajratilgan.

O'CHIRISH endpointi YO'Q: korxonaga tarixiy nomzodliklar havola qiladi
(`RESTRICT`), faqat arxivlash mumkin.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.pagination import Paginate
from app.core.permissions import Perm, require_perm
from app.models.user import User
from app.schemas.company import (
    CompanyContactIn,
    CompanyContactOut,
    CompanyIn,
    CompanyInteractionIn,
    CompanyInteractionOut,
    CompanyOut,
    CompanyUpdate,
)
from app.services import company_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
CompanyWriter = Annotated[User, Depends(require_perm(Perm.COMPANY_WRITE))]
# O'qish uchun ham ruxsat kerak: kontaktlar va ichki izohlar PII/maxfiy.
CompanyReader = Annotated[User, Depends(require_perm(Perm.CANDIDATE_READ))]


@router.get("", response_model=list[CompanyOut])
async def list_companies(
    reader: CompanyReader,
    db: DB,
    pg: Paginate,
    q: Annotated[str | None, Query(description="nom bo'yicha qidiruv")] = None,
    include_archived: Annotated[bool, Query()] = False,
) -> list[CompanyOut]:
    return list(
        await company_service.list_companies(
            db, query=q, include_archived=include_archived,
            limit=pg.limit, offset=pg.offset,
        )
    )


@router.get("/{company_id}", response_model=CompanyOut)
async def get_company(company_id: uuid.UUID, reader: CompanyReader, db: DB) -> CompanyOut:
    return await company_service.get_or_404(db, company_id)


@router.post("", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
async def create_company(
    payload: CompanyIn, officer: CompanyWriter, db: DB, ip: ClientIP
) -> CompanyOut:
    company = await company_service.create(db, payload, actor=officer)
    audit.record(
        db, action="company.create", actor=officer, target_type="company",
        target_id=company.id, meta={"name": company.name}, ip=ip,
    )
    return company


@router.patch("/{company_id}", response_model=CompanyOut)
async def update_company(
    company_id: uuid.UUID,
    payload: CompanyUpdate,
    officer: CompanyWriter,
    db: DB,
    ip: ClientIP,
) -> CompanyOut:
    company = await company_service.get_or_404(db, company_id)
    company = await company_service.update(db, company, payload)
    audit.record(
        db, action="company.update", actor=officer, target_type="company",
        target_id=company_id,
        meta={"fields": sorted(payload.model_dump(exclude_unset=True))}, ip=ip,
    )
    return company


@router.post("/{company_id}/archive", response_model=CompanyOut)
async def archive_company(
    company_id: uuid.UUID, officer: CompanyWriter, db: DB, ip: ClientIP
) -> CompanyOut:
    """Arxivlash — o'chirish O'RNIGA. Faol vakansiyasi bo'lsa 409."""
    company = await company_service.get_or_404(db, company_id)
    company = await company_service.archive(db, company)
    audit.record(
        db, action="company.archive", actor=officer, target_type="company",
        target_id=company_id, ip=ip,
    )
    return company


@router.post("/{company_id}/restore", response_model=CompanyOut)
async def restore_company(
    company_id: uuid.UUID, officer: CompanyWriter, db: DB, ip: ClientIP
) -> CompanyOut:
    company = await company_service.get_or_404(db, company_id)
    company = await company_service.restore(db, company)
    audit.record(
        db, action="company.restore", actor=officer, target_type="company",
        target_id=company_id, ip=ip,
    )
    return company


# ── Kontaktlar ─────────────────────────────────────────────────────────────

@router.post(
    "/{company_id}/contacts",
    response_model=CompanyContactOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_contact(
    company_id: uuid.UUID,
    payload: CompanyContactIn,
    officer: CompanyWriter,
    db: DB,
    ip: ClientIP,
) -> CompanyContactOut:
    company = await company_service.get_or_404(db, company_id)
    contact = await company_service.add_contact(db, company, payload)
    audit.record(
        db, action="company.contact_add", actor=officer, target_type="company",
        target_id=company_id, ip=ip,
    )
    return contact


@router.delete(
    "/{company_id}/contacts/{contact_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    # `response_model=None` SHART, va sabab nozik: fayl boshida
    # `from __future__ import annotations` bor, ya'ni `-> None` annotatsiyasi
    # MATN ("None") bo'lib qoladi. FastAPI uni `NoneType` ga hal qila olmaydi va
    # "javob modeli bor" deb hisoblab, 204 uchun ishga tushishdan BOSH TORTADI
    # ("Status code 204 must not have a response body"). `response_class` bu
    # holatni TUZATMAYDI — sinab ko'rilgan.
    response_model=None,
)
async def delete_contact(
    company_id: uuid.UUID,
    contact_id: uuid.UUID,
    officer: CompanyWriter,
    db: DB,
    ip: ClientIP,
) -> None:
    # Kontakt AYNAN shu korxonaga tegishli bo'lishi tekshiriladi — faqat
    # `contact_id` bo'yicha izlash boshqa korxonaning kontaktini o'chirish
    # imkonini berardi (IDOR).
    contact = await company_service.get_contact_or_404(db, company_id, contact_id)
    await company_service.delete_contact(db, contact)
    audit.record(
        db, action="company.contact_delete", actor=officer, target_type="company",
        target_id=company_id, meta={"contact_id": str(contact_id)}, ip=ip,
    )


# ── Aloqa tarixi (reja 2-bosqich, migratsiya 0018) ─────────────────────────

@router.get("/{company_id}/interactions", response_model=list[CompanyInteractionOut])
async def list_interactions(
    company_id: uuid.UUID, reader: CompanyReader, db: DB, pg: Paginate
) -> list[CompanyInteractionOut]:
    await company_service.get_or_404(db, company_id)
    rows = await company_service.list_interactions(
        db, company_id, limit=pg.limit, offset=pg.offset
    )
    return [company_service.interaction_out(i) for i in rows]


@router.post(
    "/{company_id}/interactions",
    response_model=CompanyInteractionOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_interaction(
    company_id: uuid.UUID,
    payload: CompanyInteractionIn,
    officer: CompanyWriter,
    db: DB,
    ip: ClientIP,
) -> CompanyInteractionOut:
    company = await company_service.get_or_404(db, company_id)
    interaction = await company_service.add_interaction(db, company, payload, actor=officer)
    audit.record(
        db, action="company.interaction_add", actor=officer, target_type="company",
        target_id=company_id,
        meta={"interaction_id": str(interaction.id), "kind": payload.kind.value}, ip=ip,
    )
    return company_service.interaction_out(interaction)


@router.post(
    "/{company_id}/interactions/{interaction_id}/done",
    response_model=CompanyInteractionOut,
)
async def complete_interaction_step(
    company_id: uuid.UUID,
    interaction_id: uuid.UUID,
    officer: CompanyWriter,
    db: DB,
    ip: ClientIP,
) -> CompanyInteractionOut:
    interaction = await company_service.complete_step(db, company_id, interaction_id)
    audit.record(
        db, action="company.interaction_step_done", actor=officer, target_type="company",
        target_id=company_id, meta={"interaction_id": str(interaction_id)}, ip=ip,
    )
    return company_service.interaction_out(interaction)
