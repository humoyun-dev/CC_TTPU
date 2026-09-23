"""Katalog sxemalari — yo'nalish, viloyat, soha ro'yxatlari.

Nomlar 3 tilda saqlanadi. `label` — so'rovchining tiliga mos nom; tarjima
bo'lmasa UZ ga qaytadi (tarjima kalitlari bilan bir xil mantiq).
"""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field, field_validator

from app.models.enums import CatalogItemType
from app.schemas.common import ORMModel, TimestampedOut


def _clean_aliases(v: list[str] | None) -> list[str] | None:
    """Sinonimlar kichik harfda, takrorsiz (solishtirish shunday qilinadi)."""
    if v is None:
        return None
    out: list[str] = []
    for a in v:
        k = " ".join(a.lower().split())
        if k and k not in out:
            out.append(k)
    return out


class CatalogItemIn(BaseModel):
    """Yangi yozuv. `code` — barqaror mashina kaliti, nom o'zgarsa ham o'zgarmaydi."""

    type: CatalogItemType
    code: str = Field(min_length=1, max_length=64, pattern=r"^[A-Z0-9_]+$")
    name_uz: str = Field(min_length=1, max_length=255)
    name_ru: str | None = Field(default=None, max_length=255)
    name_en: str | None = Field(default=None, max_length=255)
    parent_id: uuid.UUID | None = None
    sort_order: int = 0
    # Sinonimlar — hozircha `SKILL` uchun ("python3", "py" -> Python).
    aliases: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("code")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("aliases")
    @classmethod
    def _aliases(cls, v: list[str]) -> list[str]:
        return _clean_aliases(v) or []


class CatalogItemUpdate(BaseModel):
    """`type` va `code` O'ZGARMAYDI — ularga mavjud qatorlar bog'langan.

    Nomni o'zgartirish TARIXGA ham ta'sir qiladi: eski yozuvlar yangi nom bilan
    ko'rinadi. Yo'nalish butunlay boshqasiga aylansa, nom tahrirlash emas,
    eskisini `is_active=false` qilib yangisini qo'shish to'g'ri yo'l.
    """

    name_uz: str | None = Field(default=None, min_length=1, max_length=255)
    name_ru: str | None = Field(default=None, max_length=255)
    name_en: str | None = Field(default=None, max_length=255)
    parent_id: uuid.UUID | None = None
    sort_order: int | None = None
    # O'chirish EMAS — nofaol qilish. Mavjud talabalar/vakansiyalar havolasi
    # buzilmasin (DB'da RESTRICT turadi).
    is_active: bool | None = None
    aliases: list[str] | None = Field(default=None, max_length=30)

    @field_validator("aliases")
    @classmethod
    def _aliases(cls, v: list[str] | None) -> list[str] | None:
        return _clean_aliases(v)


class CatalogItemOut(TimestampedOut):
    type: CatalogItemType
    code: str
    name_uz: str
    name_ru: str | None = None
    name_en: str | None = None
    parent_id: uuid.UUID | None = None
    sort_order: int
    is_active: bool
    aliases: list[str] = []


class CatalogOption(ORMModel):
    """Tanlov ro'yxati — server FOYDALANUVCHI TILIDA tayyorlab beradi.

    Faqat `GET /catalog/{type}/options` javobida ishlatiladi: o'sha endpoint
    so'rovchining tilini biladi, shuning uchun bitta `label` yetadi.
    """

    id: uuid.UUID
    code: str
    label: str


class CatalogRef(ORMModel):
    """Boshqa obyekt ichiga joylanadigan havola (masalan `StudentOut.program`).

    Bu yerda `label` YO'Q, uchta nom bor: ichki joylashgan javob ORM obyektidan
    to'g'ridan-to'g'ri validatsiya qilinadi (`from_attributes`), `CatalogItem.label`
    esa metod — atribut emas, ya'ni undan `label` maydoni chiqmaydi. Tilni mijoz
    tanlaydi (u o'z i18n tilini biladi); `name_uz` — zaxira qiymat.
    """

    id: uuid.UUID
    code: str
    name_uz: str
    name_ru: str | None = None
    name_en: str | None = None
