"""Dev/test uchun boshlang'ich ma'lumot: 1 Placement Officer + 3 muhandis talaba.

Ishga tushirish (backend/ ichida, migratsiyadan keyin):
    python -m scripts.seed

Idempotent — mavjud yozuvlar corporate_email / student_id_number bo'yicha
o'tkazib yuboriladi.
"""
from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.enums import CEFRLevel, DepartmentType, UserLanguage, UserRole
from app.models.student import Student
from app.models.user import User

STAFF = [
    {"corporate_email": "admin@turin.uz", "language": UserLanguage.UZ, "role": UserRole.PLACEMENT_OFFICER},
    {"corporate_email": "super@turin.uz", "language": UserLanguage.UZ, "role": UserRole.SUPER_ADMIN},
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
    created, skipped = 0, 0
    async with AsyncSessionLocal() as db:
        for row in STAFF:
            if await _get_user(db, row["corporate_email"]) is None:
                db.add(User(is_active=True, **row))
                created += 1
            else:
                skipped += 1

        for row in STUDENTS:
            if await _get_user(db, row["corporate_email"]) is not None:
                skipped += 1
                continue
            user = User(
                corporate_email=row["corporate_email"],
                role=UserRole.STUDENT,
                language=row["language"],
                is_active=True,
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
    print(f"seed: {created} ta yaratildi, {skipped} ta o'tkazib yuborildi")


if __name__ == "__main__":
    asyncio.run(main())
