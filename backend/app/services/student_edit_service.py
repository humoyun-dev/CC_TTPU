"""Xodim talaba ma'lumotlarini tahrirlaydi (qaror LG).

Har o'zgarish: jurnal (eski → yangi), vektor eskiradi, shaxs maydonlarida
reestr qoidasi, talabaga BITTA umumiy kechiktirilgan xabar — joyida
tahrirlashda har maydon alohida so'rov, alohida xabar bo'lsa talaba
o'nlab xabar olardi.
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from enum import Enum

from fastapi import HTTPException

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import audit
from app.core.i18n import t
from app.models.catalog import CatalogItem

from app.models.enums import CatalogItemType, NotificationChannel, OutboxStatus
from app.models.event import NotificationOutbox
from app.models.student import Student
from app.models.user import User
from app.schemas.student_edit import StaffStudentPatch
from app.services import outbox_service, registry_service, student_service

DIGEST_DELAY = timedelta(minutes=10)
_TEMPLATE = "notify.profile_edited"


async def notify_profile_edited(db: AsyncSession, student: Student, fields: list[str]) -> None:
    """Yuborilmagan xabar bo'lsa unga maydon qo'shadi va yuborishni suradi; bo'lmasa yangisi.

    Qiymatlar YOZILMAYDI — faqat maydon nomlari (talaba tilida, `field.*`).
    """
    user = student.user
    keys = [f"@field.{f}" for f in fields]
    when = datetime.now(UTC) + DIGEST_DELAY
    row = (await db.execute(
        select(NotificationOutbox).where(
            NotificationOutbox.recipient_user_id == user.id,
            NotificationOutbox.template_key == _TEMPLATE,
            NotificationOutbox.status == OutboxStatus.PENDING,
            NotificationOutbox.attempts == 0,
        ).with_for_update().limit(1)
    )).scalar_one_or_none()
    if row is not None:
        row.payload = {**row.payload,
                       "fields": list(dict.fromkeys([*row.payload.get("fields", []), *keys]))}
        row.next_attempt_at = when
        return
    dedup = f"profile_edit:{student.id}:{uuid.uuid4().hex}"
    await outbox_service.enqueue(
        db,
        channel=NotificationChannel.TELEGRAM if user.telegram_id else NotificationChannel.EMAIL,
        recipient_user_id=user.id, template_key=_TEMPLATE, dedup_key=dedup,
        payload={"fields": keys}, language=user.language,
    )
    await db.execute(update(NotificationOutbox)
                     .where(NotificationOutbox.dedup_key == dedup).values(next_attempt_at=when))


# ── Asosiy maydonlar ────────────────────────────────────────────────────

IDENTITY = frozenset({"first_name", "last_name", "student_id_number", "birth_date"})
REQUIRED = frozenset({"first_name", "last_name", "student_id_number", "program_id"})


def jsonable(v):
    """Jurnal va solishtirish uchun: enum/sana/uuid/Decimal -> JSON qiymat."""
    if isinstance(v, Enum):
        return v.value
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, Decimal):
        return float(v)
    return v


def _err(status: int, key: str, lang: str) -> HTTPException:
    return HTTPException(status_code=status, detail=t(key, lang))


async def load(db: AsyncSession, student_id: uuid.UUID, lang: str) -> Student:
    """Qator BLOKLANADI (`FOR UPDATE`) — bir vaqtdagi ikki tahrir navbat bilan."""
    st = (await db.execute(
        select(Student)
        .options(selectinload(Student.user), selectinload(Student.skills),
                 selectinload(Student.languages), selectinload(Student.projects))
        .where(Student.id == student_id).with_for_update(of=Student)
    )).scalar_one_or_none()
    if st is None:
        raise _err(404, "student.not_found", lang)
    if st.archived_at is not None:
        raise _err(409, "staff.student_archived", lang)
    return st


async def _catalog_ok(db: AsyncSession, item_id: uuid.UUID, kind: CatalogItemType) -> bool:
    return (await db.execute(select(CatalogItem.id).where(
        CatalogItem.id == item_id, CatalogItem.type == kind, CatalogItem.is_active.is_(True)
    ))).scalar_one_or_none() is not None


async def _after_identity_change(db: AsyncSession, st: Student, actor: User) -> None:
    """Tasdiqlangan talaba tasdiqlangan qoladi — xodim kafolat beradi (imlo tuzatish
    bot menyusini yopmasin). Tasdiqlanmagan bo'lsa reestr bilan qayta solishtiriladi."""
    if st.registry_matched_at is not None:
        st.registry_verified_by = actor.id
        return
    match = await registry_service.lookup(
        db, st.student_id_number, first_name=st.first_name, last_name=st.last_name,
        birth_date=st.birth_date,
    )
    student_service.apply_registry_match(st, match)


async def changed(db: AsyncSession, st: Student, actor: User, fields: list[str],
                  action: str, meta: dict) -> None:
    """Har tahrirdan keyingi umumiy yon ta'sirlar: vektor, jurnal, xabar."""
    student_service.refresh_embedding(st)   # matn o'zgarmagan bo'lsa worker AI'ga chiqmaydi
    audit.record(db, action=action, actor=actor, target_type="student", target_id=st.id, meta=meta)
    await notify_profile_edited(db, st, fields)
    await db.flush()


async def edit_fields(db: AsyncSession, student_id: uuid.UUID, payload: StaffStudentPatch,
                      actor: User) -> Student:
    lang = actor.language.value
    data = payload.model_dump(exclude_unset=True)
    expected = data.pop("expected_updated_at", None)
    for k, v in list(data.items()):
        if type(v) is str:   # str-enum (Gender, WorkMode) emas — ular enum bo'lib qolsin
            data[k] = v.strip() or None
    if any(k in REQUIRED and data[k] is None for k in data):
        raise _err(422, "staff.field_required", lang)
    st = await load(db, student_id, lang)
    if expected is not None and st.updated_at != expected:
        raise _err(412, "staff.student_stale", lang)
    user = st.user
    changes: dict[str, list] = {}

    def note(field: str, old, new) -> None:
        if jsonable(old) != jsonable(new):
            changes[field] = [jsonable(old), jsonable(new)]

    if "student_id_number" in data:
        new = data.pop("student_id_number")
        if registry_service.normalize_id(new) != registry_service.normalize_id(st.student_id_number):
            taken = (await db.execute(select(Student.id).where(
                registry_service.same_id(Student.student_id_number, new), Student.id != st.id
            ))).first()
            if taken:
                raise _err(409, "staff.student_id_taken", lang)
        # Web login = talaba ID (0017): eski ID'dan olingan login yangisiga
        # ergashadi; yangi nom boshqa hisobda band bo'lsa eskisi qoladi.
        old_login = registry_service.normalize_id(st.student_id_number).lower()
        new_login = registry_service.normalize_id(new).lower()[:50]
        if user.username == old_login and new_login != old_login and not (await db.execute(
                select(User.id).where(User.username == new_login))).first():
            user.username = new_login
        note("student_id_number", st.student_id_number, new)
        st.student_id_number = new
    if "email" in data:
        new = (data.pop("email") or "").lower() or None
        if new and (await db.execute(select(User.id).where(
                func.lower(User.corporate_email) == new, User.id != user.id))).first():
            raise _err(409, "staff.email_taken", lang)
        if new != user.corporate_email:
            note("email", user.corporate_email, new)
            user.corporate_email, user.email_verified = new, False
    for key, kind in (("program_id", CatalogItemType.PROGRAM), ("region_id", CatalogItemType.REGION)):
        if data.get(key) is not None and not await _catalog_ok(db, data[key], kind):
            raise _err(422, "staff.catalog_invalid", lang)
    if "course" in data:
        new = data.pop("course")
        note("course", st.course_year, new)
        st.course_year = new
    for field, new in data.items():
        note(field, getattr(st, field), new)
        setattr(st, field, new)

    if not changes:
        return st
    if IDENTITY & changes.keys():
        await _after_identity_change(db, st, actor)
    await changed(db, st, actor, list(changes), "student.edit", {"changes": changes})
    return st
