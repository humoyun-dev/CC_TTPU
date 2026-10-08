"""Xodim talaba ma'lumotlarini tahrirlaydi (qaror LG).

Har o'zgarish: jurnal (eski → yangi), vektor eskiradi, shaxs maydonlarida
reestr qoidasi, talabaga BITTA umumiy kechiktirilgan xabar — joyida
tahrirlashda har maydon alohida so'rov, alohida xabar bo'lsa talaba
o'nlab xabar olardi.
"""
from __future__ import annotations

import hashlib
import json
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
from app.core.identifiers import classify_identifier
from app.models.catalog import CatalogItem

from app.models.enums import CatalogItemType, NotificationChannel, OutboxStatus, SkillSource, SurveySource
from app.models.event import NotificationOutbox
from app.models.student import Student, StudentLanguage, StudentProject, StudentSkill
from app.models.user import User
from app.schemas.student_edit import (
    ProjectIn,
    StaffEmploymentIn,
    StaffLanguageIn,
    StaffLanguagePatch,
    StaffProjectPatch,
    StaffSkillIn,
    StaffSkillPatch,
    StaffStudentPatch,
)
from app.schemas.survey import SurveyIn
from app.services import (
    outbox_service,
    registration_service,
    registry_service,
    skill_catalog,
    student_service,
    survey_service,
)

DIGEST_DELAY = timedelta(minutes=10)
# Uzluksiz tahrir xabarni cheksiz surmasin — birinchi tahrirdan ko'pi bilan 1 soat.
DIGEST_MAX_WAIT = timedelta(hours=1)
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
        row.next_attempt_at = min(when, row.created_at + DIGEST_MAX_WAIT)
        row.read_at = None   # yangi maydon qo'shildi — ilovada yana o'qilmagan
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


# Eskirganlik tekshiruvi `updated_at` bilan EMAS: `students` dagi trigger uni HAR
# UPDATE da suradi, jumladan worker vektor belgisini tozalaganda — har tahrirdan
# bir daqiqa o'tib xodim soxta 412 olardi va kiritgani yo'qolardi (review).
VERSIONED = (
    "first_name", "last_name", "student_id_number", "birth_date", "gender", "phone_number",
    "program_id", "region_id", "cohort_year", "graduation_year", "current_gpa", "language_level",
    "bio", "work_mode", "available_from", "portfolio_url", "share_with_employers",
)


def version(st: Student) -> str:
    """Tahrirlanadigan maydonlar (va pochta) barmoq izi — `student.user` yuklangan bo'lsin."""
    data = [jsonable(getattr(st, f)) for f in VERSIONED] + [st.user.corporate_email]
    return hashlib.sha256(json.dumps(data, default=str).encode()).hexdigest()[:16]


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


async def _after_identity_change(db: AsyncSession, st: Student, actor: User, ip: str | None) -> None:
    """Shaxs maydoni o'zgardi — reestr bilan qayta solishtiriladi.

    Mos kelsa: yangi reestr qatoriga bog'lanadi (tasdiqlangan talabaning eski bog'lanishi
    yangi ID'ga o'tadi); avval tasdiqlanmagan bo'lsa — jurnal va botga xabar, xuddi qo'lda
    tasdiqlashdagidek. Mos kelmasa: tasdiqlangan talaba tasdiqlangan qoladi — xodim
    kafolat beradi (imlo tuzatish bot menyusini yopmasin)."""
    was_verified = st.registry_matched_at is not None
    match = await registry_service.lookup(
        db, st.student_id_number, first_name=st.first_name, last_name=st.last_name,
        birth_date=st.birth_date,
    )
    if match.verified and match.entry is not None:
        student_service.apply_registry_match(st, match)
        if not was_verified:
            await registration_service.announce_verified(db, st, actor=actor, ip=ip, meta={"via": "edit"})
    elif was_verified:
        st.registry_verified_by = actor.id


async def changed(db: AsyncSession, st: Student, actor: User, fields: list[str],
                  action: str, meta: dict, ip: str | None = None) -> None:
    """Har tahrirdan keyingi umumiy yon ta'sirlar: vektor, jurnal, xabar."""
    student_service.refresh_embedding(st)   # matn o'zgarmagan bo'lsa worker AI'ga chiqmaydi
    audit.record(db, action=action, actor=actor, target_type="student", target_id=st.id, meta=meta, ip=ip)
    await notify_profile_edited(db, st, fields)
    await db.flush()


async def edit_fields(db: AsyncSession, student_id: uuid.UUID, payload: StaffStudentPatch,
                      actor: User, ip: str | None = None) -> Student:
    lang = actor.language.value
    data = payload.model_dump(exclude_unset=True)
    expected = data.pop("expected_version", None)
    for k, v in list(data.items()):
        if type(v) is str:   # str-enum (Gender, WorkMode) emas — ular enum bo'lib qolsin
            data[k] = v.strip() or None
    if any(k in REQUIRED and data[k] is None for k in data):
        raise _err(422, "staff.field_required", lang)
    st = await load(db, student_id, lang)
    if expected is not None and version(st) != expected:
        raise _err(412, "staff.student_stale", lang)
    user = st.user
    changes: dict[str, list] = {}

    def note(field: str, old, new) -> bool:
        # O'zgarmagan qiymat YOZILMAYDI: `setattr` (Decimal 3.60 <- 3.6) ham qatorni
        # yangilab `updated_at` ni surardi — boshqa xodimga soxta 412 (review).
        if jsonable(old) == jsonable(new):
            return False
        changes[field] = [jsonable(old), jsonable(new)]
        return True

    if "student_id_number" in data:
        new = data.pop("student_id_number")
        if registry_service.normalize_id(new) != registry_service.normalize_id(st.student_id_number):
            taken = (await db.execute(select(Student.id).where(
                registry_service.same_id(Student.student_id_number, new), Student.id != st.id
            ))).first()
            if taken:
                raise _err(409, "staff.student_id_taken", lang)
        # Web login = talaba ID (0017): eski ID'dan olingan (yoki yo'q) login yangisiga
        # ergashadi; yangi nom boshqa hisobda band bo'lsa eskisi qoladi.
        old_login = registry_service.normalize_id(st.student_id_number).lower()
        new_login = registry_service.normalize_id(new).lower()[:50]
        if user.username in (None, old_login) and new_login != old_login and not (await db.execute(
                select(User.id).where(User.username == new_login))).first():
            user.username = new_login
        note("student_id_number", st.student_id_number, new)
        st.student_id_number = new
    if "email" in data:
        new = (data.pop("email") or "").lower() or None
        kind = classify_identifier(new) if new else None
        if new and (kind is None or kind[0] != "email"):
            raise _err(422, "auth.email_domain_invalid", lang)
        if new and (await db.execute(select(User.id).where(
                func.lower(User.corporate_email) == new, User.id != user.id))).first():
            raise _err(409, "staff.email_taken", lang)
        if note("email", user.corporate_email, new):
            # Xodim qo'ygan pochta — KAFOLATLANGAN (xodim hisoblari kabi, `staff_service`).
            # `False` bo'lsa eski parolli hisob `/auth/register` orqali "qayta da'vo"
            # qilinib, begona odam talaba parolini almashtira olardi (review).
            user.corporate_email, user.email_verified = new, new is not None
    for key, kind in (("program_id", CatalogItemType.PROGRAM), ("region_id", CatalogItemType.REGION)):
        if data.get(key) is not None and not await _catalog_ok(db, data[key], kind):
            raise _err(422, "staff.catalog_invalid", lang)
    if "course" in data:
        new = data.pop("course")
        if note("course", st.course_year, new):
            st.course_year = new
    for field, new in data.items():
        if note(field, getattr(st, field), new):
            setattr(st, field, new)

    if not changes:
        return st
    if IDENTITY & changes.keys():
        await _after_identity_change(db, st, actor, ip)
    await changed(db, st, actor, list(changes), "student.edit", {"changes": changes}, ip=ip)
    return st


# ── Ro'yxatlar ──────────────────────────────────────────────────────────

def _find(items, item_id, lang: str):
    found = next((x for x in items if x.id == item_id), None)
    if found is None:
        raise _err(404, "staff.item_not_found", lang)
    return found


async def add_skill(db, student_id, payload: StaffSkillIn, actor: User, ip: str | None = None) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    name = skill_catalog.canonical(payload.name, await skill_catalog.alias_map(db))[:100]
    if any(skill_catalog.key(s.skill_name) == skill_catalog.key(name) for s in st.skills):
        raise _err(409, "staff.skill_exists", lang)
    st.skills.append(StudentSkill(skill_name=name, proficiency_level="—",
                                  is_verified=payload.verified, source=SkillSource.STAFF.value))
    await changed(db, st, actor, ["skills"], "student.skill_add",
                  {"name": name, "verified": payload.verified}, ip=ip)
    return st


async def set_skill(db, student_id, item_id, payload: StaffSkillPatch, actor: User, ip: str | None = None) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    skill = _find(st.skills, item_id, lang)
    skill.is_verified = payload.verified
    await changed(db, st, actor, ["skills"], "student.skill_verify",
                  {"name": skill.skill_name, "verified": payload.verified}, ip=ip)
    return st


async def remove_skill(db, student_id, item_id, actor: User, ip: str | None = None) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    skill = _find(st.skills, item_id, lang)
    st.skills.remove(skill)
    await changed(db, st, actor, ["skills"], "student.skill_remove", {"name": skill.skill_name}, ip=ip)
    return st


async def add_language(db, student_id, payload: StaffLanguageIn, actor: User, ip: str | None = None) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    code = payload.code.strip().lower()
    if any(x.language_code == code for x in st.languages):
        raise _err(409, "staff.language_exists", lang)
    st.languages.append(StudentLanguage(language_code=code, level=payload.level,
                                        is_verified=payload.verified))
    await changed(db, st, actor, ["languages"], "student.language_add",
                  {"code": code, "level": payload.level.value}, ip=ip)
    return st


async def set_language(db, student_id, item_id, payload: StaffLanguagePatch, actor: User, ip: str | None = None) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    row = _find(st.languages, item_id, lang)
    meta = {"code": row.language_code}
    if payload.level is not None:
        meta["level"] = [row.level.value, payload.level.value]
        row.level = payload.level
    if payload.verified is not None:
        meta["verified"] = payload.verified
        row.is_verified = payload.verified
    await changed(db, st, actor, ["languages"], "student.language_edit", meta, ip=ip)
    return st


async def remove_language(db, student_id, item_id, actor: User, ip: str | None = None) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    row = _find(st.languages, item_id, lang)
    st.languages.remove(row)
    await changed(db, st, actor, ["languages"], "student.language_remove", {"code": row.language_code}, ip=ip)
    return st


async def add_project(db, student_id, payload: ProjectIn, actor: User, ip: str | None = None) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    data = payload.model_dump()
    data["skills"] = await skill_catalog.normalize(db, data["skills"])
    data["title"] = data["title"].strip()
    st.projects.append(StudentProject(**data))
    await changed(db, st, actor, ["projects"], "student.project_add", {"title": data["title"]}, ip=ip)
    return st


async def set_project(db, student_id, item_id, payload: StaffProjectPatch, actor: User, ip: str | None = None) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    project = _find(st.projects, item_id, lang)
    data = payload.model_dump(exclude_unset=True)
    if "skills" in data and data["skills"] is not None:
        data["skills"] = await skill_catalog.normalize(db, data["skills"])
    if data.get("title") is not None:
        data["title"] = data["title"].strip()
    for k, v in data.items():
        setattr(project, k, v)
    await changed(db, st, actor, ["projects"], "student.project_edit",
                  {"title": project.title, "fields": sorted(data)}, ip=ip)
    return st


async def remove_project(db, student_id, item_id, actor: User, ip: str | None = None) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    project = _find(st.projects, item_id, lang)
    st.projects.remove(project)
    await changed(db, st, actor, ["projects"], "student.project_remove", {"title": project.title}, ip=ip)
    return st


# ── Bandlik holati ──────────────────────────────────────────────────────

async def record_employment(db, student_id, payload: StaffEmploymentIn, actor: User, ip: str | None = None) -> Student:
    """Yangi holat — `SURVEY` manbasi, `recorded_by` xodim (hisobotlar o'zi bildirgandan
    ajratadi, qaror LA o'zgarmaydi). Eski holatlar tarix bo'lib qoladi."""
    st = await load(db, student_id, actor.language.value)
    await survey_service.record(
        db, st.id,
        SurveyIn(status=payload.status, company_name=payload.company_name,
                 position=payload.position, answers={"via": "staff"}),
        source=SurveySource.SURVEY, recorded_by=actor.id,
    )
    await changed(db, st, actor, ["employment"], "student.employment",
                  {"status": payload.status.value, "company_name": payload.company_name}, ip=ip)
    return st
