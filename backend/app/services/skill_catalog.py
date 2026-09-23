"""Ko'nikmalar katalogi — nomlarni kanonik shaklga keltirish (reja 3-bosqich).

MUAMMO: talaba "python3", vakansiya "Python", CV esa "PYTHON" yozardi va
saralash ularni UCH XIL ko'nikma deb hisoblardi (kichik harfga keltirish
faqat oxirgisini qutqarardi). Natijada mos nomzod "ko'nikmasi yo'q" bo'lib
chiqardi.

YECHIM: `catalog_items` (`type = SKILL`) — nom, uch tildagi yozilish va
sinonimlar. Har tomon (talaba, CV, sertifikat, vakansiya) YOZISH paytida
kanonik nomga keltiriladi, ya'ni solishtirish oddiy tenglik bo'lib qoladi.

Katalogda yo'q nom RAD ETILMAYDI: katalog hech qachon to'liq bo'lmaydi va
noyob ko'nikmani yozolmaslik undan yomonroq. U bo'shliqlari tozalangan
holda o'z matni bilan qoladi.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import CatalogItem
from app.models.enums import CatalogItemType


def key(name: str) -> str:
    """Solishtirish kaliti: kichik harf, bitta bo'shliq."""
    return " ".join(name.lower().split())


async def alias_map(db: AsyncSession) -> dict[str, str]:
    """{kalit -> kanonik nom}. Kanonik — inglizcha nom (xalqaro atama).

    ponytail: har chaqiruvda bitta kichik so'rov (o'nlab qator). Katalog
    minglab qatorga yetsa jarayon ichida kesh qo'yiladi.
    """
    rows = (
        await db.execute(
            select(
                CatalogItem.code, CatalogItem.name_uz, CatalogItem.name_ru,
                CatalogItem.name_en, CatalogItem.aliases,
            ).where(
                CatalogItem.type == CatalogItemType.SKILL,
                CatalogItem.is_active.is_(True),
            )
        )
    ).all()
    out: dict[str, str] = {}
    for code, uz, ru, en, aliases in rows:
        canon = en or uz
        for name in (code, uz, ru, en, *(aliases or [])):
            if name:
                out[key(name)] = canon
    return out


def canonical(name: str, amap: dict[str, str]) -> str:
    return amap.get(key(name), " ".join(name.split()))


def normalize_list(names: list[str], amap: dict[str, str]) -> list[str]:
    """Kanonik nomlar, TARTIB saqlanadi, takrorlar (kalit bo'yicha) olib tashlanadi."""
    seen: set[str] = set()
    out: list[str] = []
    for raw in names:
        if not raw or not raw.strip():
            continue
        canon = canonical(raw, amap)
        k = key(canon)
        if k not in seen:
            seen.add(k)
            out.append(canon)
    return out


async def normalize(db: AsyncSession, names: list[str]) -> list[str]:
    return normalize_list(names, await alias_map(db))
