"""Dev/test uchun boshlang'ich ma'lumot: 2 xodim + 3 muhandis talaba + hududlar (demo).

Ishga tushirish (backend/ ichida, migratsiyadan keyin):
    python -m scripts.seed

Idempotent:
  - mavjud yozuvlar corporate_email bo'yicha o'tkazib yuboriladi;
  - lekin PAROLI YO'Q mavjud hisobga parol qo'yiladi (OTP -> parol migratsiyasidan
    keyin eski hisoblar kirolmay qolmasin).

Parollar muhitdan olinadi. Standart qiymat FAQAT dev uchun — prodda
SEED_STAFF_PASSWORD / SEED_STUDENT_PASSWORD berilishi shart.
"""
from __future__ import annotations

import asyncio
import os

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.security import hash_password
from app.models.catalog import CatalogItem
from app.models.enums import (
    CatalogItemType,
    CEFRLevel,
    EmploymentStatus,
    SurveySource,
    UserLanguage,
    UserRole,
)
from app.models.student import Student
from app.models.user import User
from app.schemas.survey import SurveyIn
from app.services import survey_service

_DEV_DEFAULT = "ttpu-dev-parol"

# DEMO hududlar — ro'yxatdan o'tishdagi "yashash hududi" savoli (0022) uchun.
# Katalog bo'sh bo'lsa bot savolni o'tkazib yuboradi. Prodda administrator
# katalogdan tahrirlaydi. (kod, uz, ru, en)
REGIONS = [
    ("TASHKENT_CITY", "Toshkent shahri", "город Ташкент", "Tashkent city"),
    ("TASHKENT", "Toshkent viloyati", "Ташкентская область", "Tashkent region"),
    ("ANDIJAN", "Andijon viloyati", "Андижанская область", "Andijan region"),
    ("BUKHARA", "Buxoro viloyati", "Бухарская область", "Bukhara region"),
    ("FERGANA", "Farg'ona viloyati", "Ферганская область", "Fergana region"),
    ("JIZZAKH", "Jizzax viloyati", "Джизакская область", "Jizzakh region"),
    ("KASHKADARYA", "Qashqadaryo viloyati", "Кашкадарьинская область", "Kashkadarya region"),
    ("KHOREZM", "Xorazm viloyati", "Хорезмская область", "Khorezm region"),
    ("NAMANGAN", "Namangan viloyati", "Наманганская область", "Namangan region"),
    ("NAVOI", "Navoiy viloyati", "Навоийская область", "Navoi region"),
    ("SAMARKAND", "Samarqand viloyati", "Самаркандская область", "Samarkand region"),
    ("SURKHANDARYA", "Surxondaryo viloyati", "Сурхандарьинская область", "Surkhandarya region"),
    ("SYRDARYA", "Sirdaryo viloyati", "Сырдарьинская область", "Syrdarya region"),
    ("KARAKALPAKSTAN", "Qoraqalpog'iston Respublikasi", "Республика Каракалпакстан",
     "Republic of Karakalpakstan"),
]


def _password(env_name: str) -> str:
    """Seed paroli. Ikki tuzoq yopilgan:

    1. `os.getenv(name, default)` YETARLI EMAS — `.env` da `SEED_STAFF_PASSWORD=`
       ko'rinishida BO'SH qiymat berilgan bo'lsa u bo'sh satr qaytaradi va bo'sh
       parol xeshlanadi (hisob umuman kira olmaydi).
    2. Dev standartiga JIM tushish — o'lik xavfli. `admin`/`super` hisoblari
       SUPER_ADMIN va PLACEMENT_OFFICER; repoda e'lon qilingan parol bilan
       ular istalgan odamga ochiq bo'lardi. Shuning uchun development'dan
       tashqarida qiymat MAJBURIY.
    """
    value = (os.getenv(env_name) or "").strip()
    if not value:
        if not settings.is_dev:
            raise SystemExit(
                f"{env_name} majburiy (ENVIRONMENT={settings.ENVIRONMENT}). "
                "Dev standart paroli faqat development'da ishlatiladi."
            )
        value = _DEV_DEFAULT
    if len(value) < settings.PASSWORD_MIN_LENGTH:
        raise SystemExit(
            f"{env_name}: parol kamida {settings.PASSWORD_MIN_LENGTH} belgi bo'lishi kerak"
        )
    return value


STAFF_PASSWORD = _password("SEED_STAFF_PASSWORD")
STUDENT_PASSWORD = _password("SEED_STUDENT_PASSWORD")

STAFF = [
    {
        "corporate_email": "admin@turin.uz",
        "username": "admin",
        "language": UserLanguage.UZ,
        "role": UserRole.PLACEMENT_OFFICER,
    },
    {
        # Bo'lim rahbari (0005): hisobotlar va yopish tasdiqlari. Vakansiya
        # yaratish/saralash huquqi YO'Q — app/core/permissions.py ga qarang.
        "corporate_email": "rahbar@turin.uz",
        "username": "rahbar",
        "language": UserLanguage.UZ,
        "role": UserRole.DEPARTMENT_HEAD,
    },
    {
        # TEXNIK administrator. Biznes amallarini BAJARA OLMAYDI (reja §5).
        "corporate_email": "super@turin.uz",
        "username": "super",
        "language": UserLanguage.UZ,
        "role": UserRole.SUPER_ADMIN,
    },
]

STUDENTS = [
    {
        "corporate_email": "alisher.karimov@turin.uz",
        "language": UserLanguage.UZ,
        "student_id_number": "AUT2100101",
        "first_name": "Alisher",
        "last_name": "Karimov",
        "phone_number": "+998901112233",
        "program_code": "AUTOMOTIVE_ENGINEERING",
        "current_gpa": 3.6,
        "graduation_year": 2026,
        "language_level": CEFRLevel.B2,
    },
    {
        "corporate_email": "dilnoza.yusupova@turin.uz",
        "language": UserLanguage.EN,
        "student_id_number": "MEC2100102",
        "first_name": "Dilnoza",
        "last_name": "Yusupova",
        "phone_number": "+998901112244",
        "program_code": "MECHANICAL_ENGINEERING",
        "current_gpa": 3.9,
        "graduation_year": 2026,
        "language_level": CEFRLevel.C1,
    },
    {
        "corporate_email": "sardor.rakhimov@turin.uz",
        "language": UserLanguage.RU,
        "student_id_number": "CMP2100103",
        "first_name": "Sardor",
        "last_name": "Rakhimov",
        "phone_number": "+998901112255",
        "program_code": "COMPUTER_ENGINEERING",
        "current_gpa": 3.4,
        "graduation_year": 2027,
        "language_level": CEFRLevel.B2,
    },
]


def _program_id(programs: dict[str, object], code: str):
    """Katalogdagi yo'nalish ID'si — topilmasa BALAND OVOZDA to'xtaydi.

    `.get()` ishlatilmaydi: u `None` qaytarib, `program_id` NOT NULL bo'lgani
    uchun xom `NotNullViolation` berardi. TTPU'ning haqiqiy ro'yxati
    joylashtirilganda namunadagi kodlar mos kelmasligi ANIQ, shuning uchun
    xabar nima qilish kerakligini aytadi.
    """
    try:
        return programs[code]
    except KeyError:
        # Qiymat f-string DAN TASHQARIDA tayyorlanadi: Python 3.11 f-string
        # ifodasida teskari chiziqqa ruxsat bermaydi (PEP 701 faqat 3.12 dan).
        available = ", ".join(sorted(programs)) or "(bo'sh)"
        raise SystemExit(
            f"seed: '{code}' kodli faol yo'nalish katalogda yo'q.\n"
            f"Mavjud kodlar: {available}\n"
            "scripts/seed.py dagi STUDENTS[*]['program_code'] ni katalogdagi "
            "kodlarga moslang."
        ) from None


async def _ensure_survey(db, user: User, row: dict) -> bool:
    """Talabada ro'yxatdan o'tish so'rovnomasi bo'lishini KAFOLATLAYDI.

    `True` qaytarsa — yaratildi (ya'ni oldin yo'q edi).
    """
    student = (
        await db.execute(select(Student).where(Student.user_id == user.id))
    ).scalar_one_or_none()
    if student is None:
        return False
    if await survey_service.latest(db, student.id) is not None:
        return False
    await survey_service.record(
        db,
        student.id,
        SurveyIn(
            status=row.get("employment_status", EmploymentStatus.SEEKING),
            seeking_goal=row.get("seeking_goal"),
            idempotency_key=f"{student.id}:reg",
        ),
        source=SurveySource.REGISTRATION,
    )
    return True


async def _get_user(db, email: str) -> User | None:
    return (
        await db.execute(select(User).where(User.corporate_email == email))
    ).scalar_one_or_none()


async def main() -> None:
    created, skipped, repaired = 0, 0, 0
    staff_hash = hash_password(STAFF_PASSWORD)
    student_hash = hash_password(STUDENT_PASSWORD)

    async with AsyncSessionLocal() as db:
        for row in STAFF:
            user = await _get_user(db, row["corporate_email"])
            if user is None:
                db.add(
                    User(is_active=True, email_verified=True, password_hash=staff_hash, **row)
                )
                created += 1
                continue
            # Eski (OTP davridagi) hisob — yetishmayotgan maydonlarni to'ldiramiz.
            changed = False
            if not user.password_hash:
                user.password_hash = staff_hash
                changed = True
            if not user.username:
                user.username = row["username"]
                changed = True
            if not user.email_verified:
                user.email_verified = True
                changed = True
            repaired += changed
            skipped += not changed

        # Hududlar (demo) — mavjudi tegilmaydi (`ON CONFLICT DO NOTHING`).
        await db.execute(
            pg_insert(CatalogItem)
            .values([
                {"type": CatalogItemType.REGION, "code": c, "name_uz": uz, "name_ru": ru,
                 "name_en": en, "sort_order": i}
                for i, (c, uz, ru, en) in enumerate(REGIONS)
            ])
            .on_conflict_do_nothing(index_elements=["type", "code"])
        )

        # Yo'nalish katalogi: kod -> id. FAQAT FAOL yozuvlar — nofaol (o'tgan
        # yildagi) yo'nalishga yangi talaba biriktirilmasin.
        programs = {
            code: cid
            for code, cid in (
                await db.execute(
                    select(CatalogItem.code, CatalogItem.id).where(
                        CatalogItem.type == CatalogItemType.PROGRAM,
                        CatalogItem.is_active.is_(True),
                    )
                )
            ).all()
        }
        if not programs:
            raise SystemExit(
                "seed: catalog_items ichida faol PROGRAM yozuvi yo'q.\n"
                "Avval yo'nalish katalogini to'ldiring "
                "(POST /api/v1/catalog yoki alembic upgrade head)."
            )

        for row in STUDENTS:
            user = await _get_user(db, row["corporate_email"])
            if user is not None:
                changed = False
                if not user.password_hash:
                    user.password_hash = student_hash
                    changed = True
                if not user.email_verified:
                    user.email_verified = True
                    changed = True
                # So'rovnomasi yo'q talabani TUZATAMIZ.
                #
                # Nega kerak: `tests/test_m9.py` dagi migratsiya testi sxemani
                # 0004 ga tushiradi va `employment_surveys` jadvalini
                # O'CHIRADI. Ya'ni seed qilingan bazada testlar ishlatilsa,
                # talabalar so'rovnomasiz qolib ketadi va hech qaysi
                # "ish izlovchi" filtriga tushmaydi. Seed ISHLASHNI DAVOM
                # ETTIRISH uchun holatni to'g'ri holatga keltiradi.
                changed |= await _ensure_survey(db, user, row)
                repaired += changed
                skipped += not changed
                continue
            user = User(
                corporate_email=row["corporate_email"],
                role=UserRole.STUDENT,
                language=row["language"],
                is_active=True,
                email_verified=True,   # seed hisoblari tasdiqlangan deb hisoblanadi
                password_hash=student_hash,
            )
            db.add(user)
            await db.flush()  # user.id
            student = Student(
                user_id=user.id,
                student_id_number=row["student_id_number"],
                first_name=row["first_name"],
                last_name=row["last_name"],
                phone_number=row["phone_number"],
                # `department` ATAYLAB yozilmaydi: 0006 dan keyin u muzlatilgan
                # tarixiy snapshot — faqat 0006 dan OLDINGI qatorlarda qiymat
                # bo'lishi kerak.
                program_id=_program_id(programs, row["program_code"]),
                current_gpa=row["current_gpa"],
                graduation_year=row["graduation_year"],
                language_level=row["language_level"],
            )
            db.add(student)
            await db.flush()  # student.id

            # Qaror K: ro'yxatdan o'tgan talabada so'rovnoma HAR DOIM bo'ladi.
            # Seed `onboard()` ni chetlab o'tadi, shuning uchun so'rovnoma shu
            # yerda aniq yaratiladi — aks holda seed talabalari hech qaysi
            # "ish izlovchi" filtriga tushmasdi va bandlik hisoboti bo'sh
            # ko'rinardi.
            await survey_service.record(
                db,
                student.id,
                SurveyIn(
                    status=row.get("employment_status", EmploymentStatus.SEEKING),
                    seeking_goal=row.get("seeking_goal"),
                    idempotency_key=f"{student.id}:reg",
                ),
                source=SurveySource.REGISTRATION,
            )
            created += 1

        await db.commit()

    print(f"seed: {created} ta yaratildi, {repaired} ta to'ldirildi, {skipped} ta o'tkazib yuborildi")
    if STAFF_PASSWORD == _DEV_DEFAULT or STUDENT_PASSWORD == _DEV_DEFAULT:
        print(
            f"  DIQQAT: standart dev paroli ishlatildi ('{_DEV_DEFAULT}').\n"
            "  Prodda SEED_STAFF_PASSWORD / SEED_STUDENT_PASSWORD bering."
        )
    print("  xodim: admin / rahbar / super (username)   talaba: <pochta>@turin.uz")


if __name__ == "__main__":
    asyncio.run(main())
