"""Korxona — biznes mantiq qatlami (reja §7).

O'CHIRISH YO'Q: korxonaga tarixiy nomzodliklar va vakansiyalar havola qiladi
(DB'da `RESTRICT`), shuning uchun `archived_at` ishlatiladi. Arxivlangan korxona
yangi ro'yxat/vakansiya uchun tanlanmaydi, lekin eski yozuvlar buzilmaydi
(reja §5: auditni kaskad bilan yo'qotma).
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.catalog import CatalogItem
from app.models.company import Company, CompanyContact, CompanyInteraction
from app.models.enums import CatalogItemType
from app.models.job import Job
from app.models.user import User
from app.schemas.company import (
    CompanyContactIn,
    CompanyIn,
    CompanyInteractionIn,
    CompanyInteractionOut,
    CompanyUpdate,
)

logger = logging.getLogger("ttpu.company")

_LOADS = (selectinload(Company.contacts), selectinload(Company.industry),
          selectinload(Company.region))


async def _validate_catalog(
    db: AsyncSession, item_id: uuid.UUID | None, expected: CatalogItemType
) -> None:
    """Katalog yozuvi mavjud, FAOL va TO'G'RI TURDA bo'lishini tekshiradi.

    FK o'zi turni tekshirmaydi — yo'nalish ID'si soha maydoniga sig'ib ketardi.
    """
    if item_id is None:
        return
    ok = (
        await db.execute(
            select(CatalogItem.id).where(
                CatalogItem.id == item_id,
                CatalogItem.type == expected,
                CatalogItem.is_active.is_(True),
            )
        )
    ).scalar_one_or_none()
    if ok is None:
        raise HTTPException(
            status_code=422,
            detail=f"Katalogda bunday faol {expected.value.lower()} yozuvi yo'q",
        )


async def get_or_404(db: AsyncSession, company_id: uuid.UUID) -> Company:
    company = (
        await db.execute(
            select(Company).options(*_LOADS).where(Company.id == company_id)
        )
    ).scalar_one_or_none()
    if company is None:
        raise HTTPException(status_code=404, detail="Korxona topilmadi")
    return company


async def list_companies(
    db: AsyncSession,
    *,
    query: str | None = None,
    include_archived: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> list[Company]:
    q = select(Company).options(*_LOADS)
    if not include_archived:
        q = q.where(Company.archived_at.is_(None))
    if query:
        # Nom va yuridik nom bo'yicha qidiruv — registrga sezgir emas.
        pattern = f"%{query.strip()}%"
        q = q.where(or_(
            Company.name.ilike(pattern), Company.legal_name.ilike(pattern), Company.stir == query.strip(),
        ))
    q = q.order_by(Company.name).limit(limit).offset(offset)
    return list((await db.execute(q)).scalars())


async def create(db: AsyncSession, payload: CompanyIn, *, actor: User) -> Company:
    await _validate_catalog(db, payload.industry_id, CatalogItemType.INDUSTRY)
    await _validate_catalog(db, payload.region_id, CatalogItemType.REGION)

    company = Company(**payload.model_dump(), created_by=actor.id)
    db.add(company)
    try:
        await db.flush()
    except IntegrityError as exc:
        # `uq_companies_name_active` — faol korxonalar orasida nom UNIQUE.
        # Xom 500 emas, tushunarli 409: xodim mavjudini topib ishlatadi.
        await db.rollback()
        raise HTTPException(
            status_code=409, detail="Shu nomli faol korxona allaqachon mavjud"
        ) from exc
    await db.refresh(company, ["created_at", "updated_at"])
    return await get_or_404(db, company.id)


async def update(
    db: AsyncSession, company: Company, payload: CompanyUpdate
) -> Company:
    data = payload.model_dump(exclude_unset=True)
    if "industry_id" in data:
        await _validate_catalog(db, data["industry_id"], CatalogItemType.INDUSTRY)
    if "region_id" in data:
        await _validate_catalog(db, data["region_id"], CatalogItemType.REGION)

    for field, value in data.items():
        setattr(company, field, value)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409, detail="Shu nomli faol korxona allaqachon mavjud"
        ) from exc
    return await get_or_404(db, company.id)


async def archive(db: AsyncSession, company: Company) -> Company:
    """Korxonani arxivlaydi. FAOL vakansiyasi bo'lsa RAD ETILADI.

    Aks holda arxivlangan korxonaning vakansiyasi lentada turib, talaba unga
    ariza topshirar edi — va buni hech kim ko'rmasdi.
    """
    active_jobs = (
        await db.execute(
            select(func.count())
            .select_from(Job)
            .where(Job.company_id == company.id, Job.status == "ACTIVE")
        )
    ).scalar_one()
    if active_jobs:
        raise HTTPException(
            status_code=409,
            detail=f"Korxonada {active_jobs} ta faol vakansiya bor — avval "
                   "ularni yoping",
        )
    company.archived_at = datetime.now(UTC)
    await db.flush()
    return company


async def restore(db: AsyncSession, company: Company) -> Company:
    """Arxivdan qaytaradi. Nom band bo'lsa 409 — qismli UNIQUE indeks tufayli."""
    company.archived_at = None
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Shu nomli faol korxona mavjud — avval nomni o'zgartiring",
        ) from exc
    return company


# ── Kontaktlar ─────────────────────────────────────────────────────────────

async def add_contact(
    db: AsyncSession, company: Company, payload: CompanyContactIn
) -> CompanyContact:
    """Kontakt qo'shadi. `is_primary=True` bo'lsa avvalgi asosiy bekor qilinadi.

    Aks holda ikkita "asosiy" kontakt bo'lib qolardi va UI qaysi birini
    ko'rsatishini o'zi tanlardi — ya'ni ikki xodim boshqa-boshqa telefonni
    ko'rardi.
    """
    if payload.is_primary:
        for existing in company.contacts:
            existing.is_primary = False
    contact = CompanyContact(company_id=company.id, **payload.model_dump())
    db.add(contact)
    await db.flush()
    await db.refresh(contact, ["created_at", "updated_at"])
    return contact


async def get_contact_or_404(
    db: AsyncSession, company_id: uuid.UUID, contact_id: uuid.UUID
) -> CompanyContact:
    """Kontakt AYNAN shu korxonaga tegishli bo'lishi tekshiriladi.

    Faqat `contact_id` bo'yicha qidirish boshqa korxonaning kontaktini
    tahrirlash imkonini berardi (IDOR).
    """
    contact = (
        await db.execute(
            select(CompanyContact).where(
                CompanyContact.id == contact_id,
                CompanyContact.company_id == company_id,
            )
        )
    ).scalar_one_or_none()
    if contact is None:
        raise HTTPException(status_code=404, detail="Kontakt topilmadi")
    return contact


async def delete_contact(db: AsyncSession, contact: CompanyContact) -> None:
    """Kontaktni o'chiradi — u mustaqil tarixga ega emas (korxona bilan kaskad)."""
    await db.delete(contact)
    await db.flush()


# ── Aloqa tarixi (migratsiya 0018) ─────────────────────────────────────────

async def list_interactions(
    db: AsyncSession, company_id: uuid.UUID, *, limit: int, offset: int
) -> list[CompanyInteraction]:
    """Eng yangisi birinchi — koordinator avval "oxirgi gap nima edi"ni ko'radi."""
    return list(
        (
            await db.execute(
                select(CompanyInteraction)
                .options(
                    selectinload(CompanyInteraction.contact),
                    selectinload(CompanyInteraction.author),
                )
                .where(CompanyInteraction.company_id == company_id)
                .order_by(CompanyInteraction.occurred_at.desc())
                .limit(limit)
                .offset(offset)
            )
        ).scalars()
    )


async def add_interaction(
    db: AsyncSession, company: Company, payload: CompanyInteractionIn, *, actor: User
) -> CompanyInteraction:
    """Aloqa qaydi. Kontakt AYNAN shu korxonaniki bo'lishi shart (IDOR)."""
    if payload.contact_id is not None:
        await get_contact_or_404(db, company.id, payload.contact_id)
    data = payload.model_dump(exclude={"occurred_at"})
    data["summary"] = data["summary"].strip()
    if data["next_step"] is not None:
        data["next_step"] = data["next_step"].strip() or None
    interaction = CompanyInteraction(company_id=company.id, created_by=actor.id, **data)
    if payload.occurred_at is not None:
        interaction.occurred_at = payload.occurred_at
    db.add(interaction)
    await db.flush()
    return await _load_interaction(db, interaction.id)


async def complete_step(
    db: AsyncSession, company_id: uuid.UUID, interaction_id: uuid.UUID
) -> CompanyInteraction:
    """Keyingi qadamni bajarildi deb belgilaydi. Takroriy chaqiruv zararsiz."""
    interaction = await _load_interaction(db, interaction_id)
    if interaction is None or interaction.company_id != company_id:
        raise HTTPException(status_code=404, detail="Aloqa qaydi topilmadi")
    if interaction.next_step is None:
        raise HTTPException(status_code=409, detail="Bu qaydda keyingi qadam yo'q")
    if interaction.next_step_done_at is None:
        interaction.next_step_done_at = datetime.now(UTC)
        await db.flush()
    return interaction


async def _load_interaction(
    db: AsyncSession, interaction_id: uuid.UUID
) -> CompanyInteraction | None:
    return (
        await db.execute(
            select(CompanyInteraction)
            .options(
                selectinload(CompanyInteraction.contact),
                selectinload(CompanyInteraction.author),
            )
            .where(CompanyInteraction.id == interaction_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()


def interaction_out(i: CompanyInteraction) -> CompanyInteractionOut:
    return CompanyInteractionOut(
        id=i.id,
        kind=i.kind,
        occurred_at=i.occurred_at,
        summary=i.summary,
        contact_id=i.contact_id,
        contact_name=i.contact.full_name if i.contact else None,
        next_step=i.next_step,
        next_step_due=i.next_step_due,
        next_step_done_at=i.next_step_done_at,
        author=(i.author.username or i.author.corporate_email) if i.author else None,
        created_at=i.created_at,
    )
