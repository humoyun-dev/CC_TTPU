from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, Enum, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDMixin
from app.models.enums import UserLanguage, UserRole

if TYPE_CHECKING:
    from app.models.student import Student


class User(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "users"

    corporate_email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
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
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    student: Mapped["Student | None"] = relationship(back_populates="user", uselist=False)
