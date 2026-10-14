"""Talabalar reestri — izlash va normallashtirish (migratsiya 0016).

Reestr universitet ro'yxatining nusxasi. Bu yerda BITTA savol hal
qilinadi: "ro'yxatdan o'tayotgan odam shu ro'yxatda bormi?".

TO'SIQ EMAS. Topilmagan talaba ham ro'yxatdan o'tadi — unga xabar ketadi
va u shaxsan kelib tasdiqlaydi. Sababi manba faylning o'zida: unda ismsiz
qatorlar, guruhsiz (chetlatilgan/tiklanayotgan) talabalar bor, keyingi
yil qabuli alohida varaqda. Qattiq to'siq haqiqiy talabani butun tizimdan
chiqarib tashlardi.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.i18n import t
from app.models.registry import StudentRegistryEntry
from app.models.student import Student

# Talaba ID: harflar + raqamlar. Manba faylda ular turli registrda
# (`ba16008` va `BA16008`), ba'zan bo'sh joy va ko'rinmas belgilar bilan
# keladi — solishtirish ULARNING HECH BIRIGA bog'liq bo'lmasligi kerak.
_NOT_ALNUM = re.compile(r"[^A-Za-z0-9]+")


def same_id(column, value: str | None):
    """SQL: ustundagi talaba ID `normalize_id(value)` bilan BIR XILmi.

    Dublikat tekshiruvi xom satrni solishtirardi: `BA16008` va `ba-16008`
    ikki talaba bo'lib o'tar va bitta reestr qatori ikkalasini tasdiqlardi.
    """
    return func.upper(func.regexp_replace(column, "[^A-Za-z0-9]+", "", "g")) == normalize_id(value)


def normalize_id(value: str | None) -> str:
    """Solishtirish uchun yagona shakl: faqat harf/raqam, KATTA harfda.

    `" ba16008 "`, `"BA-16008"` va `"BA16008"` — bitta talaba. Import ham,
    izlash ham SHU funksiyadan o'tadi, aks holda ular jimgina turli
    kalitlar yasab, reestr hech qachon mos kelmasdi.
    """
    return _NOT_ALNUM.sub("", (value or "")).upper()


# Talaba ID SHAKLI: bo'shliqsiz, harf/raqam/chiziqcha, 4–20 belgi, kamida
# bitta raqam (TTPU ID'lari: `U13045`, `BA16008`, `AUT2100101`). Bo'shliq —
# eng ishonchli belgi: botda talaba ID o'rniga ismini yozsa ("Ali Valiyev")
# ilgari u talaba ID bo'lib saqlanardi va web login shu bo'lib qolardi.
_STUDENT_ID = re.compile(r"^(?=.*\d)[A-Za-z0-9-]{4,20}$")


def is_valid_student_id(value: str | None) -> bool:
    return bool(_STUDENT_ID.match((value or "").strip()))


def normalize_name(value: str | None) -> str:
    """Ketma-ket bo'sh joylarni siqadi va chetlarini tozalaydi."""
    return re.sub(r"\s+", " ", (value or "")).strip()


_WORD_RE = re.compile(r"[^\W\d_]+", re.UNICODE)
_APOSTROPHES = str.maketrans("", "", "'’ʼʻ`'-")  # o' g' G'ulomov -> gulomov


def _tokens(text: str) -> set[str]:
    return set(_WORD_RE.findall(text.translate(_APOSTROPHES).lower()))


def name_matches(full_name: str | None, first_name: str, last_name: str) -> bool:
    """To'liq ismda (hujjat yoki reestr qatori) profildagi ism VA familiya bormi.

    Tartibdan qat'i nazar: reestrda "FAMILIYA ISM OTASINING ISMI", hujjatda
    "Ism Familiya". Hujjat tekshiruvi ham, reestr ham SHU funksiyadan o'tadi.
    ponytail: kirill/lotin transliteratsiyasi yo'q — kirillda yozilgan ism
    lotin reestriga mos kelmaydi va xodimga tushadi; bot ismni lotinda so'raydi.
    """
    if not full_name:
        return False
    want = _tokens(first_name) | _tokens(last_name)
    return len(want) >= 2 and want.issubset(_tokens(full_name))


@dataclass(frozen=True)
class RegistryMatch:
    """Izlash natijasi.

    UCH holat, ikkitasi emas:
      `entry` bor        — aniq bitta qator topildi, tasdiqlandi;
      `ambiguous=True`   — BIR NECHTA qator mos keldi (manba faylda bitta
                           ID ikki xil odamda uchraydi) — tasdiqlab
                           BO'LMAYDI, chunki qaysi biri ekani noma'lum;
      ikkalasi ham yo'q  — topilmadi.

    Ikkinchi holatni "topilmadi" bilan qo'shib yuborish mumkin edi, lekin
    xodim uchun farq muhim: birinchisida REESTRNI tuzatish kerak,
    ikkinchisida talabani qo'shish kerak.
    """

    entry: StudentRegistryEntry | None = None
    ambiguous: bool = False
    # ID topildi, lekin ism yoki sana mos emas (0022): "name" | "birth_date".
    # Bu begona ID bilan ro'yxatdan o'tish urinishi bo'lishi mumkin — xodim ko'radi.
    mismatch: str | None = None

    @property
    def verified(self) -> bool:
        return self.entry is not None and not self.ambiguous and self.mismatch is None

    @property
    def reason(self) -> str:
        """`ok` | `not_found` | `ambiguous` | `name_mismatch` | `birth_date_mismatch`."""
        if self.verified:
            return "ok"
        if self.ambiguous:
            return "ambiguous"
        if self.entry is None:
            return "not_found"
        return f"{self.mismatch}_mismatch"


def match(
    rows: Sequence[StudentRegistryEntry],
    *,
    first_name: str | None = None,
    last_name: str | None = None,
    birth_date: date | None = None,
) -> RegistryMatch:
    """Bitta ID'ning faol qatorlari bo'yicha qaror (ID + ism + sana, qaror KG).

    SOF funksiya: `lookup` ham, reestr importining ko'rib chiqishi ham (qaror LH)
    SHU qoidadan o'tadi — xodimga "tasdiqlanadi" deb ko'rsatilgan talaba importda
    aynan tasdiqlanadi, ikki joyda yozilgan qoida vaqt o'tib ajralib ketmaydi.
    """
    if not rows:
        return RegistryMatch()
    if len(rows) > 1:
        return RegistryMatch(ambiguous=True)
    entry = rows[0]
    if first_name and last_name and not name_matches(entry.full_name, first_name, last_name):
        return RegistryMatch(entry=entry, mismatch="name")
    # Reestrda sana BOR bo'lsa, u BERILISHI shart. Ilgari `birth_date and ...`
    # edi: sanasiz chaqiruv (web ro'yxatdan o'tish) sanani umuman
    # tekshirmasdi va ID + ism — ikkisi ham oson topiladi — yetib qolardi.
    if entry.birth_date and entry.birth_date != birth_date:
        return RegistryMatch(entry=entry, mismatch="birth_date")
    return RegistryMatch(entry=entry)


async def lookup(
    db: AsyncSession,
    student_id_number: str | None,
    *,
    first_name: str | None = None,
    last_name: str | None = None,
    birth_date: date | None = None,
) -> RegistryMatch:
    """Talaba ID bo'yicha FAOL reestr qatorini izlaydi va shaxsni solishtiradi.

    Egasi qarori (0022): tasdiqlash ID + ism-familiya + tug'ilgan sana bo'yicha.
    ID sir emas — faqat ID bilan kim bo'lsa o'sha tasdiqlanib qolardi. Sana
    reestrda bo'lmasa (asosiy varaqdan boshqasi) solishtirilmaydi.
    """
    key = normalize_id(student_id_number)
    if not key:
        return RegistryMatch()
    rows = list(
        (
            await db.execute(
                select(StudentRegistryEntry).where(
                    StudentRegistryEntry.student_id_number == key,
                    StudentRegistryEntry.is_active.is_(True),
                )
                # Ikkitadan ortig'i kerak emas: bizga faqat "bittami yoki
                # ko'pmi" degan javob kerak.
                .limit(2)
            )
        ).scalars()
    )
    return match(rows, first_name=first_name, last_name=last_name, birth_date=birth_date)


async def stats(db: AsyncSession) -> dict:
    """Reestr holati — `ops/health` va import xulosasi uchun."""
    total = (
        await db.execute(
            select(func.count())
            .select_from(StudentRegistryEntry)
            .where(StudentRegistryEntry.is_active.is_(True))
        )
    ).scalar_one()
    archived = (
        await db.execute(
            select(func.count())
            .select_from(StudentRegistryEntry)
            .where(StudentRegistryEntry.is_active.is_(False))
        )
    ).scalar_one()
    # Takroriy ID — manba faylning xatosi. Uni KO'RSATAMIZ: shu qatorlarga
    # tushgan talabalarni hech qachon avtomatik tasdiqlab bo'lmaydi.
    dup = (
        await db.execute(
            select(func.count()).select_from(
                select(StudentRegistryEntry.student_id_number)
                .where(StudentRegistryEntry.is_active.is_(True))
                .group_by(StudentRegistryEntry.student_id_number)
                .having(func.count() > 1)
                .subquery()
            )
        )
    ).scalar_one()
    # Tasdiqlanmagan talabalar — XODIM ishi (chaqirib tasdiqlash), tizim
    # nosozligi emas, shuning uchun `needs_attention` ga KIRMAYDI.
    unverified = (
        await db.execute(
            select(func.count())
            .select_from(Student)
            .where(Student.registry_matched_at.is_(None), Student.archived_at.is_(None))
        )
    ).scalar_one()
    return {
        "active": total,
        "archived": archived,
        "duplicate_ids": dup,
        "unverified_students": unverified,
        # BO'SH reestr — haqiqiy nosozlik: import ishlamagan va bu holatda
        # HAR BIR yangi talaba "tasdiqlab bo'lmadi" xabarini oladi.
        "needs_attention": 1 if total == 0 else 0,
    }


async def has_data(db: AsyncSession) -> bool:
    """Reestrda umuman ma'lumot bormi.

    BO'SH reestr "hech kim talaba emas" DEGANI EMAS — u "ro'yxat hali
    yuklanmagan" degani. Farqi hal qiluvchi: bo'shni "hech kim" deb olsak,
    yangi o'rnatilgan tizim birinchi importgacha butunlay o'lik bo'lardi —
    hech kim ariza bera olmasdi va xodim ham hech kimni ro'yxatga qo'sha
    olmasdi. Pilot paytida ro'yxat kechikishi esa oddiy hol.

    Shuning uchun tekshiruv reestr TO'LDIRILGANDA yoqiladi. Bo'sh holat
    jimgina o'tmaydi: `stats()` uni `needs_attention` qilib ko'rsatadi.
    """
    return (
        await db.execute(
            select(StudentRegistryEntry.id)
            .where(StudentRegistryEntry.is_active.is_(True))
            .limit(1)
        )
    ).scalar_one_or_none() is not None


async def require_verified(
    db: AsyncSession, student: Student, *, detail_key: str
) -> None:
    """Tasdiqlanmagan talaba uchun YOZISH yo'lini to'sadi.

    Tasdiqlanmagan hisob tizimda QOLADI va o'qiy oladi: profilini to'ldiradi,
    vakansiyalarni ko'radi, botdan foydalanadi. To'silgani — o'zini
    KORXONAGA yetkazadigan uchta amal: ariza topshirish, bandlik arizasini
    yuborish va nomzodlar ro'yxatiga qo'shilish.

    NEGA AYNAN SHU UCHTASI: ro'yxatdan o'tishda pochta so'ralmaydi (0017),
    ya'ni talaba ID ni kiritgan har kim hisob ocha oladi va ID sir emas.
    Tekshiruvsiz odam korxonaga TTPU talabasi sifatida ketib qolardi —
    tuzatib bo'lmaydigan zarar universitetning obro'siga tegadi. Profilni
    to'ldirish esa hech kimga zarar bermaydi va tasdiqlashni osonlashtiradi.

    `detail_key` chaqiruvchida: talabaga va xodimga BOSHQA gap aytiladi —
    biri "kelib tasdiqlang", ikkinchisi "bu talaba tasdiqlanmagan".
    """
    if student.registry_matched_at is not None:
        return
    if not await has_data(db):
        # Reestr hali yuklanmagan — solishtiradigan narsa yo'q (`has_data`).
        return
    raise HTTPException(status_code=403, detail=t(detail_key))
