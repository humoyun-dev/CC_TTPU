"""Dev/test uchun boshlang'ich ma'lumot: 2 xodim + 3 muhandis talaba.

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

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.security import hash_password
from app.models.enums import CEFRLevel, DepartmentType, UserLanguage, UserRole
from app.models.student import Student
from app.models.user import User

_DEV_DEFAULT = "ttpu-dev-parol"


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
        "department": DepartmentType.AUTOMOTIVE_ENGINEERING,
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
        "department": DepartmentType.MECHANICAL_ENGINEERING,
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
        "department": DepartmentType.COMPUTER_ENGINEERING,
        "current_gpa": 3.4,
        "graduation_year": 2027,
        "language_level": CEFRLevel.B2,
    },
]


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
            db.add(
                Student(
                    user_id=user.id,
                    student_id_number=row["student_id_number"],
                    first_name=row["first_name"],
                    last_name=row["last_name"],
                    phone_number=row["phone_number"],
                    department=row["department"],
                    current_gpa=row["current_gpa"],
                    graduation_year=row["graduation_year"],
                    language_level=row["language_level"],
                )
            )
            created += 1

        await db.commit()

    print(f"seed: {created} ta yaratildi, {repaired} ta to'ldirildi, {skipped} ta o'tkazib yuborildi")
    if STAFF_PASSWORD == _DEV_DEFAULT or STUDENT_PASSWORD == _DEV_DEFAULT:
        print(
            f"  DIQQAT: standart dev paroli ishlatildi ('{_DEV_DEFAULT}').\n"
            "  Prodda SEED_STAFF_PASSWORD / SEED_STUDENT_PASSWORD bering."
        )
    print("  xodim: admin / super (username)   talaba: <pochta>@turin.uz")


if __name__ == "__main__":
    asyncio.run(main())
