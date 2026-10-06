"""Birinchi texnik admin (SUPER_ADMIN) — yangi o'rnatishda bir marta.

    python -m scripts.create_superadmin --username super --full-name "Ism Familiya"

Parol SO'RALMAYDI va yozilmaydi: parol o'rnatish havolasi chiqadi (72 soat),
parolni egasi o'zi qo'yadi, birinchi kirishda 2FA majburiy. Hisob bor bo'lsa —
yangi havola beriladi (eskisi bekor bo'ladi). Qolgan xodimlar "Xodimlar"
bo'limida shu admin tomonidan yaratiladi yoki faollashtiriladi.
"""
from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import select

from app.core import audit
from app.core.database import AsyncSessionLocal
from app.models.enums import UserLanguage, UserRole
from app.models.user import User
from app.services import staff_service


async def run(username: str, full_name: str, email: str | None) -> tuple[User, str]:
    async with AsyncSessionLocal() as db:
        user = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
        if user is None:
            user = User(
                username=username, full_name=full_name, corporate_email=email,
                # `staff_service.create` kabi: hisobni admin ochdi — tasdiq shart emas.
                # Busiz login "hisob tasdiqlanmagan" (403) berardi (prodda topildi).
                role=UserRole.SUPER_ADMIN, language=UserLanguage.UZ, email_verified=True,
            )
            db.add(user)
            await db.flush()
            audit.record(db, action="staff.create", actor=None, target_type="user",
                         target_id=user.id, meta={"role": user.role.value, "bootstrap": True})
        elif user.role is not UserRole.SUPER_ADMIN or not user.is_active:
            raise SystemExit(f"'{username}' bor, lekin faol SUPER_ADMIN emas — boshqa nom tanlang")
        else:
            user.email_verified = True  # eski versiya bilan yaratilgan hisobni tuzatadi
        link = await staff_service.setup_link(user)
        await db.commit()
        return user, link.setup_link


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--username", required=True)
    ap.add_argument("--full-name", required=True)
    ap.add_argument("--email")
    args = ap.parse_args()
    user, link = asyncio.run(run(args.username.strip().lower(), args.full_name.strip(), args.email))
    print(f"SUPER_ADMIN: {user.username}")
    print(f"Parol o'rnatish havolasi (72 soat): {link}")


if __name__ == "__main__":
    main()
