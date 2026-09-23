"""Talabalar reestri — universitet ro'yxatining nusxasi (migratsiya 0016).

Bu jadval PROFIL emas: bu yerda talabaning tizimdagi hisobi, GPA'si yoki
roziliklari yo'q. Faqat bitta savolga javob beradi — "shu talaba ID
universitet ro'yxatida bormi va u kim?".

Manba — dekanatning Excel fayli, `scripts/import_registry.py` orqali.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import Boolean, Date, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDMixin


class StudentRegistryEntry(UUIDMixin, TimestampMixin, Base):
    __tablename__ = "student_registry"

    # NOYOB EMAS — ataylab. Manba faylda bitta ID ikki xil odamda uchraydi
    # (`U13045`). `UNIQUE` import paytida ulardan birini jimgina yo'qotardi;
    # bu yerda esa ikkalasi ham saqlanadi va izlash "bir nechta" degan
    # UCHINCHI natijani qaytaradi. Qaysi biri ekani haqiqatan noma'lum —
    # shuning uchun "tasdiqlab bo'lmadi" rost javob.
    student_id_number: Mapped[str] = mapped_column(String(50), nullable=False)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    group_name: Mapped[str | None] = mapped_column(String(50))
    course_year: Mapped[int | None] = mapped_column(SmallInteger)
    # `2627` varag'ida yo'nalish nomi bor, qolganlarida yo'q. Bu KATALOGGA
    # bog'lanmaydi (nomlar erkin yozilgan) — faqat xodim uchun ishora.
    program_hint: Mapped[str | None] = mapped_column(String(120))
    # 0022: tasdiqlash ID + ism + sana bo'yicha. Faqat asosiy varaqda bor —
    # NULL bo'lsa sana solishtirilmaydi (ID + ism yetadi).
    birth_date: Mapped[date | None] = mapped_column(Date)

    # Qayerdan kelgani: qaysi fayl, qaysi varaq, qaysi import.
    source_sheet: Mapped[str] = mapped_column(String(64), nullable=False)
    source_file: Mapped[str] = mapped_column(String(255), nullable=False)
    import_batch: Mapped[str] = mapped_column(PGUUID(as_uuid=True), nullable=False)

    # Yangi import eski qatorlarni O'CHIRMAYDI — nofaol qiladi. Chetlatilgan
    # talabaning izi qoladi va "nega tasdiqlanmadi?" javobsiz qolmaydi.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Indekslar MIGRATSIYADA (0016) e'lon qilingan: loyihada sxema xom SQL
    # bilan boshqariladi, model esa faqat o'qish/yozish uchun. Ikki joyda
    # e'lon qilish ularni vaqt o'tib bir-biridan uzoqlashtirardi.

    def __repr__(self) -> str:  # pragma: no cover — diagnostika uchun
        return f"<RegistryEntry {self.student_id_number} {self.full_name!r}>"
