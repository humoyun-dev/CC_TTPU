"""Katalog — yo'nalish / viloyat / soha ro'yxatlari.

O'QISH hammaga (autentifikatsiyalangan foydalanuvchiga) ochiq: talaba anketani
to'ldirishda yo'nalishni shu ro'yxatdan tanlaydi, bot esa tugmalarni shundan
quradi.

YOZISH faqat `CATALOG_WRITE` ruxsatiga ega rolda (texnik administrator). Bu
ataylab texnik ruxsat: ro'yxat tuzilmasi — konfiguratsiya, biznes qarori emas.

O'CHIRISH endpointi YO'Q. Yozuvni faqat `is_active=false` qilish mumkin: unga
talabalar va vakansiyalar bog'langan bo'lishi mumkin va DB'da RESTRICT turadi
(reja §5 — auditni/tarixni kaskad bilan yo'qotma).
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.i18n import normalize_lang
from app.core.permissions import Perm, require_perm
from app.core.security import ActingUser
from app.models.enums import CatalogItemType
from app.models.user import User
from app.schemas.catalog import (
    CatalogItemIn,
    CatalogItemOut,
    CatalogItemUpdate,
    CatalogOption,
)
from app.services import catalog_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
CatalogAdmin = Annotated[User, Depends(require_perm(Perm.CATALOG_WRITE))]


@router.get("/{item_type}/options", response_model=list[CatalogOption])
async def list_options(
    item_type: CatalogItemType,
    user: ActingUser,
    db: DB,
    accept_language: Annotated[str | None, Header()] = None,
) -> list[CatalogOption]:
    """Tanlov ro'yxati — faqat faol yozuvlar, foydalanuvchi tilidagi nom bilan."""
    lang = (user.language.value if user.language else None) or normalize_lang(
        accept_language
    )
    return await catalog_service.options(db, item_type, lang)


@router.get("/{item_type}", response_model=list[CatalogItemOut])
async def list_items(
    item_type: CatalogItemType,
    admin: CatalogAdmin,
    db: DB,
    include_inactive: Annotated[bool, Query()] = False,
) -> list[CatalogItemOut]:
    """To'liq ko'rinish (3 til, kod, tartib, faollik) — boshqarish uchun."""
    return list(await catalog_service.list_items(
        db, item_type, include_inactive=include_inactive
    ))


@router.post("", response_model=CatalogItemOut, status_code=201)
async def create_item(
    payload: CatalogItemIn, admin: CatalogAdmin, db: DB, ip: ClientIP
) -> CatalogItemOut:
    item = await catalog_service.create(db, payload)
    audit.record(
        db, action="catalog.create", actor=admin, target_type="catalog_item",
        target_id=item.id, meta={"type": item.type.value, "code": item.code}, ip=ip,
    )
    return item


@router.patch("/{item_id}", response_model=CatalogItemOut)
async def update_item(
    item_id: uuid.UUID,
    payload: CatalogItemUpdate,
    admin: CatalogAdmin,
    db: DB,
    ip: ClientIP,
) -> CatalogItemOut:
    item = await catalog_service.update(db, item_id, payload)
    audit.record(
        db, action="catalog.update", actor=admin, target_type="catalog_item",
        target_id=item.id,
        meta={"fields": sorted(payload.model_dump(exclude_unset=True))}, ip=ip,
    )
    return item
