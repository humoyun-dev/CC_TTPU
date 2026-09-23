from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, Enum, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import UserLanguage, UserRole

if TYPE_CHECKING:
    from app.models.student import Student


class User(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "users"

    # IXTIYORIY (migratsiya 0017): botdan ro'yxatdan o'tgan talabada pochta
    # YO'Q. Shaxsni Telegram tasdiqlaydi, pochta esa keyin profildan
    # qo'shiladigan ZAXIRA kanal (parol tiklash).
    corporate_email: Mapped[str | None] = mapped_column(String(255), unique=True)
    # LOGIN NOMI. Xodimda — qo'lda berilgan nom; TALABADA — normallashtirilgan
    # talaba ID (`u14088`), migratsiya 0017 dan keyin. Ya'ni web'ga kirish
    # identifikatori shu ustunda va `classify_identifier` uni taniydi.
    username: Mapped[str | None] = mapped_column(String(50), unique=True)
    # Argon2id xesh. NULL = parol o'rnatilmagan -> KIRISH MUMKIN EMAS.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    email_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    telegram_id: Mapped[int | None] = mapped_column(BigInteger, unique=True)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", create_type=False,
             values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=UserRole.STUDENT,
        server_default=UserRole.STUDENT.value,
    )
    language: Mapped[UserLanguage] = mapped_column(
        Enum(UserLanguage, name="user_language", create_type=False,
             values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=UserLanguage.UZ,
        server_default=UserLanguage.UZ.value,
    )
    # Sessiya bekor qilish (reja §13). Token o'zi berilgan paytdagi
    # versiyani `tv` da'vosida olib yuradi; server DB bilan solishtiradi.
    # Versiya oshirilsa foydalanuvchining BARCHA eski tokenlari yaroqsiz.
    #
    # Qurilma bo'yicha bekor qilish EMAS: har token uchun ID saqlash kerak
    # bo'lardi. Bu chegara ataylab — "parolni o'zgartirdim, hamma joydan
    # chiqdim" holatini qoplaydi, aynan shu kerak edi.
    token_version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0"
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    student: Mapped["Student | None"] = relationship(
        back_populates="user", uselist=False, foreign_keys="Student.user_id"
    )
