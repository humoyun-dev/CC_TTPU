from __future__ import annotations

from typing import TYPE_CHECKING

from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, Boolean, DateTime, Enum, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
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

    # ── Xodim hisobi (migratsiya 0025) ──────────────────────────────────
    # Xodim ismi — ro'yxatda login o'rniga. Talabada ism `students` da.
    full_name: Mapped[str | None] = mapped_column(String(150))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # 2FA (TOTP). Sir SHIFRLANGAN (`core/totp.py`); NULL = yoqilmagan.
    totp_secret: Mapped[str | None] = mapped_column(String(255))
    totp_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Oxirgi qabul qilingan 30 soniyalik qadam — bir kod ikki marta o'tmasin.
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)
    # Bir martalik tiklash kodlarining SHA-256 xeshlari (ochiq matn emas).
    recovery_codes: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )

    @property
    def is_staff(self) -> bool:
        return self.role is not UserRole.STUDENT

    student: Mapped["Student | None"] = relationship(
        back_populates="user", uselist=False, foreign_keys="Student.user_id"
    )
