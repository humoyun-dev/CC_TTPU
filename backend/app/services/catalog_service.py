"""Katalog biznes mantiq qatlami.

Nega katalog: TTPU'ning yo'nalishlar ro'yxati NOMA'LUM va HAR YILI o'zgarishi
mumkin (2026-09-18 foydalanuvchi qarori). PostgreSQL ENUM bunga yaramaydi — har
yangi yo'nalish migratsiya talab qilardi va `ALTER TYPE` dan qiymat o'chirib
bo'lmaydi. Shu sababli ro'yxat DB qatorlarida turadi va administrator uni
migratsiyasiz to'ldiradi.

Hozir `PROGRAM` turida 0005 migratsiyasi eski enumdan ko'chirgan 4 yozuv bor.
Bu TO'LIQ ro'yxat DEB HISOBLANMAYDI — haqiqiy ro'yxat keyinchalik to'ldiriladi.
"""
from __future__ import annotations

import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import CatalogItem
from app.models.enums import CatalogItemType
from app.schemas.catalog import CatalogItemIn, CatalogItemUpdate, CatalogOption


async def get_or_404(db: AsyncSession, item_id: uuid.UUID) -> CatalogItem:
    item = (
        await db.execute(select(CatalogItem).where(CatalogItem.id == item_id))
    ).scalar_one_or_none()
    if item is None:
        raise HTTPException(status_code=404, detail="Katalog yozuvi topilmadi")
    return item


async def list_items(
    db: AsyncSession,
    item_type: CatalogItemType,
    *,
    include_inactive: bool = False,
) -> list[CatalogItem]:
    q = select(CatalogItem).where(CatalogItem.type == item_type)
    if not include_inactive:
        q = q.where(CatalogItem.is_active.is_(True))
    q = q.order_by(CatalogItem.sort_order, CatalogItem.name_uz)
    return list((await db.execute(q)).scalars())


async def options(
    db: AsyncSession, item_type: CatalogItemType, lang: str = "UZ"
) -> list[CatalogOption]:
    """Tanlov ro'yxati — faqat FAOL yozuvlar.

    Nofaol yozuv ro'yxatga CHIQMAYDI (yangi talaba uni tanlay olmaydi), lekin
    unga allaqachon bog'langan qatorlar buzilmaydi.
    """
    return [
        CatalogOption(id=i.id, code=i.code, label=i.label(lang))
        for i in await list_items(db, item_type)
    ]


async def create(db: AsyncSession, payload: CatalogItemIn) -> CatalogItem:
    if payload.parent_id is not None:
        parent = await get_or_404(db, payload.parent_id)
        if parent.type != payload.type:
            raise HTTPException(
                status_code=422, detail="Ota yozuv boshqa turga tegishli"
            )
    item = CatalogItem(**payload.model_dump())
    db.add(item)
    try:
        await db.flush()
    except IntegrityError as exc:
        # uq_catalog_type_code — shu turda bu kod allaqachon bor.
        await db.rollback()
        raise HTTPException(
            status_code=409, detail="Bu turda shunday kod allaqachon mavjud"
        ) from exc
    await db.refresh(item)
    return item


async def update(
    db: AsyncSession, item_id: uuid.UUID, payload: CatalogItemUpdate
) -> CatalogItem:
    item = await get_or_404(db, item_id)
    data = payload.model_dump(exclude_unset=True)

    if "parent_id" in data and data["parent_id"] is not None:
        if data["parent_id"] == item.id:
            raise HTTPException(status_code=422, detail="Yozuv o'ziga ota bo'la olmaydi")
        parent = await get_or_404(db, data["parent_id"])
        if parent.type != item.type:
            raise HTTPException(
                status_code=422, detail="Ota yozuv boshqa turga tegishli"
            )
        # Halqa bo'lmasin: ota zanjirida o'zi uchramasligi kerak.
        seen, cur = {item.id}, parent
        while cur is not None:
            if cur.id in seen:
                raise HTTPException(status_code=422, detail="Ota zanjirida halqa")
            seen.add(cur.id)
            cur = (
                await get_or_404(db, cur.parent_id) if cur.parent_id is not None else None
            )

    for key, value in data.items():
        setattr(item, key, value)
    await db.flush()
    await db.refresh(item)
    return item
