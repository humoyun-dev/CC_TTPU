"""Ro'yxatdan o'tish anketasi (migratsiya 0022) — loyiha egasining oqimi.

    ism -> familiya -> tug'ilgan sana -> talaba ID (reestr tekshiruvi) ->
    telefon -> jins -> hudud -> yo'nalish -> kurs  [PROFIL shu yerda yaratiladi]
    -> bandlik: ishlayman | o'zim uchun ishlayman | faqat o'qiyman | ishlamayman | boshqa
       ishlaydi (o'zi uchun ham): qayerda -> lavozim -> hujjat? -> taklif? -> tasdiq
       boshqa: izoh -> (quyidagi tarmoq)
       o'qiyman / ishlamayman / boshqa: yordam kerakmi?
                     yo'q -> taklif? -> TUGADI ("yordam istamaydi" guruhi)
                     ha   -> korxonaga ulashish? -> CV? -> til sertifikatlari?
                             -> taklif? -> tasdiq
       tasdiq "yo'q" -> bandlik savolidan qaytadan (profil saqlanadi)

QADAM TARTIBI SHU YERDA, botda emas: bot `next_step` ni so'raydi va javobni
yuboradi, xodim esa admin panelda xuddi shu `save_answer` orqali to'ldiradi.
Tartib ikki joyda bo'lsa, bot bilan admin bir-biridan uzoqlashib ketardi.

Har javob DARHOL bazaga yoziladi (egasi: "qaysidir qismda qolib ketgan bo'lsa
ham davom etishi va biz aloqaga chiqib to'ldirib qo'ya olishimiz uchun").
Kalit BOR = savol javoblangan, qiymat `None` = o'tkazib yuborilgan.

Profil (Student qatori) kursdan keyin yaratiladi: CV va sertifikat
yuklash talaba qatoriga bog'lanadi, u esa yo'nalishsiz yaratilmaydi.
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import academic, audit
from app.core.i18n import t
from app.models.catalog import CatalogItem
from app.models.document import StudentDocument
from app.models.enums import (
    CatalogItemType,
    DocType,
    EmploymentStatus,
    Gender,
    NotificationChannel,
    RequestStatus,
    RequestType,
    SurveySource,
)
from app.models.placement import EmploymentRequest
from app.models.registration import RegistrationDraft
from app.models.student import Student
from app.models.user import User
from app.schemas.survey import SurveyIn
from app.services import outbox_service, registry_service, request_service, student_service, survey_service

logger = logging.getLogger("ttpu.registration")

PROFILE_STEPS = (
    "first_name", "last_name", "birth_date", "student_id_number", "identity_confirm",
    "phone", "gender", "region_id", "program_id", "course",
)
# Shaxsiy ma'lumot bloki (qaror LL): ism/familiya ko'pchilikda aralashib ketgani uchun ID'dan
# keyin darhol "to'g'rimi?" so'raladi. "Yo'q" — shu blokdan qaytadan (telefon va boshqalar qoladi).
IDENTITY_STEPS = ("first_name", "last_name", "birth_date", "student_id_number")
# Kurs javobi: 1..4 yoki bitirgan. Saqlanadi cohort (0023) — keyingi o'quv
# yilida kurs o'zi oshadi, talaba qayta so'ralmaydi.
COURSES = ("1", "2", "3", "4", "GRADUATED")
# Profil yaratilgandan keyin ham tuzatib bo'ladigan qadamlar (qolgani qulflanadi).
_EDITABLE_AFTER_PROFILE = frozenset({"program_id", "course", "graduation_year", "degree_level"})
_EMPLOYED_STEPS = ("company", "position", "employment_proof", "suggestion", "confirm")
_HELP_STEPS = ("share_with_employers", "cv", "certificates", "suggestion", "confirm")
_NO_HELP_STEPS = ("suggestion",)
# Bandlik javoblari (egasi, 2026-09-25 — ilgari faqat ishlayman/ishlamayman edi).
# Ishlaydiganlar (o'zi uchun ham) — ish joyi tarmog'i; qolganlar — "yordam
# kerakmi?" tarmog'i. "Boshqa" avval qisqa izoh so'raydi (harbiy xizmat, dekret...).
WORKING = frozenset({"EMPLOYED", "SELF_EMPLOYED"})
EMPLOYMENT_CHOICES = ("EMPLOYED", "SELF_EMPLOYED", "STUDYING", "UNEMPLOYED", "OTHER")
APPLICATION_KEYS = frozenset(
    {"employment", "other_note", "wants_help", *_EMPLOYED_STEPS, *_HELP_STEPS}
)
# O'tkazib yuborish mumkin bo'lgan qadamlar. Hudud — faqat katalog bo'sh
# bo'lganda (bot tanlov ko'rsata olmaydi); boshqa holda bot so'raydi.
SKIPPABLE = frozenset({"employment_proof", "cv", "certificates", "suggestion", "region_id"})
_FILE_STEPS = {
    "employment_proof": DocType.EMPLOYMENT_PROOF,
    "cv": DocType.RESUME_CV,
    "certificates": DocType.LANGUAGE_CERTIFICATE,
}
_BOOL_STEPS = frozenset({"wants_help", "share_with_employers", "confirm", "identity_confirm"})
ALL_STEPS = (
    *PROFILE_STEPS, "graduation_year", "degree_level", "employment", "other_note", "wants_help",
    *dict.fromkeys(_EMPLOYED_STEPS + _HELP_STEPS),
)


def next_step(answers: dict[str, Any]) -> str | None:
    """Keyingi so'raladigan qadam; `None` = anketa tugadi."""
    for key in PROFILE_STEPS:
        if key not in answers:
            return key
    # Bitirganman — qaysi o'quv yilida bitirgani so'raladi. 1–4 kursda o'quv yili so'ralmaydi:
    # u joriy o'quv yili (2026 - 2027), tizim o'zi biladi.
    if answers.get("course") == "GRADUATED":
        if "graduation_year" not in answers:
            return "graduation_year"
        # ...va qaysi ta'lim darajasida: bakalavr, magistr, PhD yoki DSc.
        if "degree_level" not in answers:
            return "degree_level"
    if "employment" not in answers:
        return "employment"
    if answers["employment"] in WORKING:
        seq = _EMPLOYED_STEPS
    else:
        if answers["employment"] == "OTHER" and "other_note" not in answers:
            return "other_note"
        if "wants_help" not in answers:
            return "wants_help"
        seq = _HELP_STEPS if answers["wants_help"] else _NO_HELP_STEPS
    return next((k for k in seq if k not in answers), None)


# ── Qiymatlarni tekshirish ─────────────────────────────────────────────

_DATE_RE = re.compile(r"^(\d{1,2})[./-](\d{1,2})[./-](\d{4})$")


def _bad(lang: str, key: str) -> HTTPException:
    return HTTPException(status_code=422, detail=t(f"regflow.invalid.{key}", lang))


def _clean_name(value: Any, lang: str, key: str) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    letters = sum(ch.isalpha() for ch in text)
    if not 2 <= len(text) <= 100 or letters < 2 or any(ch.isdigit() for ch in text):
        raise _bad(lang, key)
    return text


def parse_birth_date(value: Any, *, today: date | None = None) -> date | None:
    """`KK.OO.YYYY` (bot) yoki ISO `YYYY-MM-DD` (admin). Yosh 15–70."""
    raw = str(value or "").strip()
    try:
        m = _DATE_RE.match(raw)
        parsed = (
            date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else date.fromisoformat(raw)
        )
    except ValueError:
        return None
    today = today or datetime.now(UTC).date()
    age = today.year - parsed.year - ((today.month, today.day) < (parsed.month, parsed.day))
    return parsed if 15 <= age <= 70 else None


def normalize_phone(value: Any) -> str | None:
    """Raqamlar -> `+998XXXXXXXXX`. 9 xonali mahalliy raqamga 998 qo'shiladi."""
    digits = re.sub(r"\D", "", str(value or ""))
    if len(digits) == 9:
        digits = "998" + digits
    return f"+{digits}" if 11 <= len(digits) <= 15 else None


async def _catalog_ok(db: AsyncSession, raw: Any, kind: CatalogItemType) -> uuid.UUID | None:
    try:
        item_id = uuid.UUID(str(raw))
    except ValueError:
        return None
    found = (
        await db.execute(
            select(CatalogItem.id).where(
                CatalogItem.id == item_id, CatalogItem.type == kind, CatalogItem.is_active.is_(True)
            )
        )
    ).scalar_one_or_none()
    return found


async def _doc_ids(db: AsyncSession, student_id: uuid.UUID, doc_type: DocType) -> list[str]:
    rows = (
        await db.execute(
            select(StudentDocument.id)
            .where(StudentDocument.student_id == student_id, StudentDocument.doc_type == doc_type)
            .order_by(StudentDocument.created_at)
        )
    ).scalars()
    return [str(x) for x in rows]


async def _validate(
    db: AsyncSession, user: User, draft: RegistrationDraft, step: str, value: Any, lang: str
) -> Any:
    """Qadam qiymatini tekshiradi va SAQLANADIGAN shaklga keltiradi."""
    if value is None and step in SKIPPABLE and step not in _FILE_STEPS:
        return None
    if step in ("first_name", "last_name"):
        return _clean_name(value, lang, step)
    if step == "birth_date":
        parsed = parse_birth_date(value)
        if parsed is None:
            raise _bad(lang, step)
        return parsed.isoformat()
    if step == "student_id_number":
        sid = str(value or "").strip()
        if not registry_service.is_valid_student_id(sid):
            raise _bad(lang, step)
        taken = (
            await db.execute(
                select(Student.user_id)
                .where(registry_service.same_id(Student.student_id_number, sid))
                # Bazada eski ikki shakl bo'lsa ham bittasi yetarli (500 emas).
                .order_by(Student.user_id == user.id)
                .limit(1)
            )
        ).scalar_one_or_none()
        if taken is not None and taken != user.id:
            raise HTTPException(status_code=409, detail=t("regflow.student_id_taken", lang))
        return sid
    if step == "phone":
        phone = normalize_phone(value)
        if phone is None:
            raise _bad(lang, step)
        return phone
    if step == "gender":
        if value not in {g.value for g in Gender}:
            raise _bad(lang, step)
        return value
    if step == "course":
        if str(value) not in COURSES:
            raise _bad(lang, step)
        return str(value)
    if step == "graduation_year":
        # Qiymat — o'quv yilining BOSHLANISH yili ("2009" = 2009 - 2010).
        raw = str(value).strip()
        if not (raw.isascii() and raw.isdigit()) or int(raw) not in academic.graduation_years():
            raise _bad(lang, step)
        return raw
    if step == "degree_level":
        if str(value) not in academic.DEGREE_LEVELS:
            raise _bad(lang, step)
        return str(value)
    if step in ("region_id", "program_id"):
        kind = CatalogItemType.REGION if step == "region_id" else CatalogItemType.PROGRAM
        item_id = await _catalog_ok(db, value, kind)
        if item_id is None:
            raise _bad(lang, step)
        return str(item_id)
    if step == "employment":
        if value not in EMPLOYMENT_CHOICES:
            raise _bad(lang, step)
        return value
    if step == "other_note":
        text = re.sub(r"\s+", " ", str(value or "")).strip()
        if not 2 <= len(text) <= 500:
            raise _bad(lang, step)
        return text
    if step in _BOOL_STEPS:
        if not isinstance(value, bool):
            raise _bad(lang, "yes_no")
        return value
    if step in ("company", "position"):
        text = re.sub(r"\s+", " ", str(value or "")).strip()
        if not 2 <= len(text) <= 255:
            raise _bad(lang, step)
        return text
    if step == "suggestion":
        text = str(value).strip()
        return text[:2000] or None
    if step in _FILE_STEPS:
        # Mijoz yuborgan qiymat E'TIBORSIZ: fayl yuklanganda u allaqachon
        # `student_documents` da. Javob — talabaning SHU turdagi hujjatlari
        # ro'yxati. Bot restart bo'lib FSM'dagi ro'yxat yo'qolsa ham to'g'ri.
        student = await student_service.get_by_user(db, user.id)
        ids = await _doc_ids(db, student.id, _FILE_STEPS[step])
        if step == "certificates":
            return ids
        return ids[-1] if ids else None
    raise HTTPException(status_code=422, detail=t("regflow.unknown_step", lang))


# ── Qoralama ───────────────────────────────────────────────────────────

async def get_draft(
    db: AsyncSession, user_id: uuid.UUID, *, create: bool = False, lock: bool = False
) -> RegistrationDraft | None:
    draft = await db.get(RegistrationDraft, user_id, with_for_update=lock)
    if draft is None and create:
        draft = RegistrationDraft(user_id=user_id, answers={}, step=PROFILE_STEPS[0])
        db.add(draft)
        await db.flush()
    return draft


async def is_verified(db: AsyncSession, student: Student | None) -> bool:
    """Menyu ochiladimi. Reestr BO'SH bo'lsa hamma o'tadi — `require_verified`
    bilan bir xil qoida (bo'sh reestr = hali yuklanmagan, "hech kim" emas)."""
    if student is None:
        return False
    return student.registry_matched_at is not None or not await registry_service.has_data(db)


async def status(db: AsyncSession, user: User) -> dict[str, Any]:
    """Bot `/start` da so'raydi: qayerdan davom etish va menyu ochiladimi."""
    student = await student_service.get_by_user(db, user.id, required=False)
    draft = await get_draft(db, user.id)
    if draft is None and student is not None:
        # 0022 dan oldin eski oqimda ro'yxatdan o'tgan — anketa talab qilinmaydi.
        completed, step, answers = True, None, {}
    else:
        if draft is None:
            draft = await get_draft(db, user.id, create=True)
        completed, step, answers = draft.completed_at is not None, draft.step, draft.answers
    return {
        "step": step,
        "completed": completed,
        "answers": answers,
        "verified": await is_verified(db, student),
        "registry": answers.get("registry_check"),
    }


async def _registry_check(db: AsyncSession, answers: dict[str, Any]) -> registry_service.RegistryMatch:
    return await registry_service.lookup(
        db,
        answers.get("student_id_number"),
        first_name=answers.get("first_name"),
        last_name=answers.get("last_name"),
        birth_date=date.fromisoformat(answers["birth_date"]) if answers.get("birth_date") else None,
    )


async def save_answer(
    db: AsyncSession,
    user: User,
    step: str,
    value: Any,
    *,
    actor: User | None = None,
) -> dict[str, Any]:
    """Bitta javobni yozadi. `actor` — xodim to'ldirsa (admin panel)."""
    lang = user.language.value
    await get_draft(db, user.id, create=True)
    # QULF: tugma ikki marta bosilsa ikki parallel so'rov ikkita profil
    # yaratishga urinardi (`students.user_id` UNIQUE -> 500). Talaba bo'yicha
    # navbat — qator qulfi.
    draft = await get_draft(db, user.id, lock=True)
    if draft.completed_at is not None:
        raise HTTPException(status_code=409, detail=t("regflow.already_done", lang))
    if step not in ALL_STEPS:
        raise HTTPException(status_code=422, detail=t("regflow.unknown_step", lang))
    answers = dict(draft.answers)
    if step != next_step(answers) and step not in answers:
        # Oldinga sakrash yo'q: yo'nalish ismdan oldin kelsa profil qismsiz
        # qolardi. Javoblangan qadamni QAYTA javoblash mumkin (tuzatish).
        raise HTTPException(status_code=409, detail=t("regflow.wrong_step", lang))
    student = await student_service.get_by_user(db, user.id, required=False)
    # Shaxsiy ma'lumotni qayta kiritish (yakuniy tasdiqda "Yo'q") profil yaratilgan bo'lsa ham
    # ochiq — faqat blok tozalangan (`identity_confirm` yo'q) holatda (qaror LL).
    restarting_identity = (
        step in (*IDENTITY_STEPS, "identity_confirm") and "identity_confirm" not in answers
    )
    if (
        step in PROFILE_STEPS and student is not None
        and step not in _EDITABLE_AFTER_PROFILE and not restarting_identity
    ):
        # Profil yaratilgan — ism/ID o'zgartirish profil orqali (xodim), anketa emas.
        raise HTTPException(status_code=409, detail=t("regflow.profile_locked", lang))
    if step in APPLICATION_KEYS and student is None:
        raise HTTPException(status_code=409, detail=t("regflow.profile_first", lang))

    stored = await _validate(db, user, draft, step, value, lang)

    _identity_drop = frozenset({*IDENTITY_STEPS, "identity_confirm", "registry_check"})
    if step == "confirm" and stored is False:
        # "Yo'q" — ISMDAN qaytadan (qaror LL; ilgari bandlikdan edi): ism-familiya ko'pchilikda
        # xato kiritilgan edi. Telefon, jins, hudud, yo'nalish, kurs javoblari qoladi.
        answers = {
            k: v for k, v in answers.items()
            if k not in APPLICATION_KEYS and k not in _identity_drop
        }
    elif step == "identity_confirm" and stored is False:
        answers = {k: v for k, v in answers.items() if k not in _identity_drop}
    else:
        if step == "employment" and answers.get("employment") != stored:
            answers = {k: v for k, v in answers.items() if k not in APPLICATION_KEYS}
        if step == "wants_help" and answers.get("wants_help") != stored:
            answers = {
                k: v for k, v in answers.items()
                if k in PROFILE_STEPS or k in ("graduation_year", "degree_level", "employment", "other_note", "registry_check")
            }
        answers[step] = stored
        if step in IDENTITY_STEPS and actor is None and "identity_confirm" in answers:
            # Tasdiqlangan qiymat o'zgardi — qayta tasdiqlanadi (so'rov to'g'ridan-to'g'ri kelsa).
            if draft.answers.get(step) != stored:
                answers.pop("identity_confirm")
        if step == "student_id_number" and actor is not None:
            # Xodim ma'lumotni o'zi kiritadi — "to'g'rimi?" savoli unga berilmaydi.
            answers["identity_confirm"] = True

    registry = None
    if step in ("student_id_number", "first_name", "last_name", "birth_date") and answers.get("student_id_number"):
        match = await _registry_check(db, answers)
        registry = "empty" if not await registry_service.has_data(db) else match.reason
        answers["registry_check"] = registry

    if answers.get("identity_confirm") is True and student is not None and (
        step == "identity_confirm" or (step == "student_id_number" and actor is not None)
    ):
        await _apply_identity(db, user, student, answers, actor=actor)

    if step == PROFILE_STEPS[-1] and student is None:
        student = await _create_student(db, user, answers)
    elif step == "program_id" and student is not None:
        student.program_id = uuid.UUID(stored)
    elif step == "course" and student is not None:
        _apply_course(student, stored)
        if stored == "GRADUATED" and answers.get("graduation_year"):
            _apply_graduation(student, answers["graduation_year"])
        if stored == "GRADUATED" and answers.get("degree_level"):
            student.degree_level = answers["degree_level"]
    elif step == "graduation_year" and student is not None:
        _apply_graduation(student, stored)
    elif step == "degree_level" and student is not None:
        student.degree_level = stored

    draft.answers = answers
    draft.step = next_step(answers)
    if actor is not None:
        audit.record(
            db, action="registration.staff_answer", actor=actor,
            target_type="user", target_id=user.id, meta={"step": step},
        )
    completed = False
    if draft.step is None:
        await _complete(db, user, student, draft)
        completed = True
    await db.flush()
    return {
        "step": draft.step,
        "completed": completed,
        "answers": answers,
        "verified": await is_verified(db, student),
        "registry": registry or answers.get("registry_check"),
    }


async def _apply_identity(
    db: AsyncSession, user: User, student: Student, a: dict[str, Any], *, actor: User | None
) -> None:
    """Profil yaratilgandan keyin shaxsiy ma'lumot QAYTA kiritilib tasdiqlandi (qaror LL):
    qatorga yoziladi, web login ID'ga ergashadi, reestr tasdig'i yangi ma'lumot bo'yicha
    qaytadan hisoblanadi (eski tasdiq begona shaxsga tegishli bo'lib qolmasin)."""
    new = (
        a["first_name"], a["last_name"], date.fromisoformat(a["birth_date"]), a["student_id_number"],
    )
    old = (student.first_name, student.last_name, student.birth_date, student.student_id_number)
    if new == old:
        return
    student.first_name, student.last_name, student.birth_date, student.student_id_number = new
    old_login = registry_service.normalize_id(old[3]).lower()[:50]
    if registry_service.normalize_id(old[3]) != registry_service.normalize_id(new[3]) \
            and user.username == old_login:
        user.username = None
        await student_service.assign_login(db, user, new[3])
        if user.username is None:   # yangi nom band — eskisi qoladi, kirishsiz qolmaydi
            user.username = old_login
    student.registry_matched_at = None
    student.registry_entry_id = None
    student.registry_verified_by = None
    student_service.apply_registry_match(student, await _registry_check(db, a))
    student_service.refresh_embedding(student)
    audit.record(
        db, action="student.identity_restated", actor=actor or user,
        target_type="student", target_id=student.id,
        meta={"fields": [n for n, o, v in zip(IDENTITY_STEPS, old, new, strict=True) if o != v]},
    )


async def _create_student(db: AsyncSession, user: User, a: dict[str, Any]) -> Student:
    """Profil qatori — yo'nalish tanlanganda. Reestr tekshiruvi SHU YERDA ham
    (ism yoki sana xodim tomonidan keyin to'g'rilangan bo'lishi mumkin)."""
    dup = (
        await db.execute(
            select(Student.id)
            .where(registry_service.same_id(Student.student_id_number, a["student_id_number"]))
            .limit(1)
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(status_code=409, detail=t("regflow.student_id_taken", user.language.value))
    student = Student(
        user_id=user.id,
        student_id_number=a["student_id_number"],
        first_name=a["first_name"],
        last_name=a["last_name"],
        birth_date=date.fromisoformat(a["birth_date"]),
        phone_number=a["phone"],
        gender=Gender(a["gender"]),
        region_id=uuid.UUID(a["region_id"]) if a.get("region_id") else None,
        program_id=uuid.UUID(a["program_id"]),
    )
    student.skills = []
    _apply_course(student, a["course"])
    if a["course"] == "GRADUATED" and a.get("graduation_year"):
        _apply_graduation(student, a["graduation_year"])
    if a["course"] == "GRADUATED" and a.get("degree_level"):
        student.degree_level = a["degree_level"]
    student_service.apply_registry_match(student, await _registry_check(db, a))
    db.add(student)
    await student_service.assign_login(db, user, student.student_id_number)
    await db.flush()
    student_service.refresh_embedding(student)
    return await student_service.get_by_user(db, user.id)


def _apply_course(student: Student, answer: str) -> None:
    """Kurs javobi -> cohort (0023). Bitiruv yili ham shundan — bot uni
    so'ramaydi, hisobotdagi "bitiruv yili" kesimi esa bo'sh qolardi.
    ponytail: bitirganning aniq yili noma'lum — bitiruv yili yozilmaydi."""
    course = academic.GRADUATED if answer == "GRADUATED" else int(answer)
    student.cohort_year = academic.cohort_from_course(course)
    if course != academic.GRADUATED:
        student.degree_level = None   # daraja faqat bitirganlarda
    if course != academic.GRADUATED:
        student.graduation_year = academic.graduation_year(student.cohort_year)
    elif (student.graduation_year or 0) > academic.academic_year():
        # Kurs "bitirgan" ga TO'G'RILANDI: oldingi javobdan qolgan kelajakdagi
        # yil bitirgan talabaga to'g'ri kelmaydi. O'tgan (haqiqiy) yil qoladi.
        student.graduation_year = None


def _apply_graduation(student: Student, start_year: str | int) -> None:
    """"2009 - 2010 o'quv yilida bitirgan" -> bitiruv yili 2010, cohort 2006 (4 yil: 2006..2009).

    `academic.graduation_years()` joriy yildan oldingisigacha cheklaydi, shuning uchun cohort har doim
    `academic_year() - 4` dan oshmaydi va kurs hisobi "bitirgan" (5) bo'lib qoladi.
    """
    start = int(start_year)
    student.graduation_year = start + 1
    student.cohort_year = start - (academic.PROGRAM_YEARS - 1)


async def _complete(
    db: AsyncSession, user: User, student: Student, draft: RegistrationDraft
) -> None:
    """Ariza yuborildi: so'rovnoma qatori + (yordam so'raganga) bandlik arizasi."""
    a = draft.answers
    extra = {"suggestion": a.get("suggestion")}
    emp = a["employment"]
    if emp in WORKING:
        # O'zi uchun ishlaydigan: company = faoliyat nomi, position = nima bilan shug'ullanadi.
        survey = SurveyIn(
            status=EmploymentStatus(emp), company_name=a["company"], position=a["position"],
            answers={**extra, "proof_document_id": a.get("employment_proof")},
        )
    else:
        # Holat — TALABA NIMA EKANI: o'qiyapti / boshqa yordam so'rasa ham shu
        # bo'lib qoladi; faqat ishlamaydigan yordam so'rasa "ish izlayapti",
        # so'ramasa "yordam istamaydi" (egasi: "ular alohida ajratiladi").
        status = {
            "STUDYING": EmploymentStatus.STUDYING,
            "OTHER": EmploymentStatus.OTHER,
        }.get(emp, EmploymentStatus.SEEKING if a["wants_help"] else EmploymentStatus.NOT_SEEKING)
        answers = {**extra, "wants_help": a["wants_help"], "other_note": a.get("other_note")}
        if a["wants_help"]:
            answers |= {
                "share_with_employers": a["share_with_employers"],
                "cv_document_id": a.get("cv"), "certificate_ids": a.get("certificates") or [],
            }
            student.share_with_employers = a["share_with_employers"]
            await _open_help_request(db, user, student)
        survey = SurveyIn(status=status, answers=answers)
    survey.idempotency_key = f"{student.id}:reg"
    await survey_service.record(db, student.id, survey, source=SurveySource.REGISTRATION)
    draft.completed_at = datetime.now(UTC)
    draft.step = None


async def _open_help_request(db: AsyncSession, user: User, student: Student) -> None:
    """"Ish topishda yordam bering" — xodim navbatiga tushadigan ariza.

    `request_service.submit` ORQALI EMAS: u tasdiqlanmagan talabani to'sadi
    (0017) va "qiziqishlar" maydonini talab qiladi. Bu yerda ariza faqat
    XODIMGA boradi, korxonaga emas — korxonaga yo'l (nomzodlar ro'yxati)
    baribir tasdiq talab qiladi. Tasdiqlanmagan talabani yo'qotgandan ko'ra
    xodim uni ko'rib, markazga chaqirgani yaxshi.
    """
    key = f"{student.id}:{RequestType.JOB.value}"
    # Har qanday OCHIQ JOB arizasi (web qoralamasi ham): qismli UNIQUE indeks
    # talabada tur bo'yicha bittasiga ruxsat beradi — ilgari faqat
    # `idempotency_key` qaralar va web qoralamasi bo'lsa anketa 500 berardi.
    open_req = await request_service._find_open(db, student.id, RequestType.JOB)
    if open_req is not None:
        if open_req.status is RequestStatus.DRAFT:
            # Qoralama xodim navbatiga chiqadi — talaba yordam so'radi.
            open_req.status = RequestStatus.SUBMITTED
            open_req.submitted_at = datetime.now(UTC)
            open_req.idempotency_key = key
            await db.flush()
            audit.status_event(
                db, entity_type="employment_request", entity_id=open_req.id,
                old_status=RequestStatus.DRAFT.value, new_status=RequestStatus.SUBMITTED.value,
                source="bot", actor=user,
            )
        return
    request = EmploymentRequest(
        student_id=student.id, type=RequestType.JOB, status=RequestStatus.SUBMITTED,
        draft_data={"source": "registration"}, created_by=user.id,
        submitted_at=datetime.now(UTC), idempotency_key=key,
    )
    db.add(request)
    await db.flush()
    audit.status_event(
        db, entity_type="employment_request", entity_id=request.id,
        old_status=None, new_status=RequestStatus.SUBMITTED.value, source="bot", actor=user,
    )


# ── Xodim ──────────────────────────────────────────────────────────────

async def list_open(db: AsyncSession, *, limit: int, offset: int) -> list[tuple[RegistrationDraft, User]]:
    rows = await db.execute(
        select(RegistrationDraft, User)
        .join(User, User.id == RegistrationDraft.user_id)
        .where(RegistrationDraft.completed_at.is_(None))
        .order_by(RegistrationDraft.updated_at.desc())
        .limit(limit).offset(offset)
    )
    return list(rows.tuples())


async def staff_verify(db: AsyncSession, student: Student, *, actor: User) -> Student:
    """Reestrda topilmagan talabani markazda QO'LDA tasdiqlash (egasi: "reestr
    va xodimga qaraladi"). Talabaga botda xabar ketadi — menyu ochiladi."""
    if student.registry_matched_at is not None:
        return student
    student.registry_matched_at = datetime.now(UTC)
    student.registry_verified_by = actor.id
    await announce_verified(db, student, actor=actor)
    await db.flush()
    return student


async def announce_verified(
    db: AsyncSession, student: Student, *, actor: User | None, ip: str | None = None, meta: dict | None = None
) -> None:
    """Talaba tasdiqlandi: jurnal + botga xabar (menyu ochiladi). Qo'lda tasdiqlash ham,
    xodim tahriri reestrga moslab tasdiqlagani ham (qaror LG) — bitta joyda."""
    audit.record(
        db, action="student.registry_verify", actor=actor,
        target_type="student", target_id=student.id, meta=meta, ip=ip,
    )
    user = await db.get(User, student.user_id)
    if user is not None and user.telegram_id:
        await outbox_service.enqueue(
            db, channel=NotificationChannel.TELEGRAM, recipient_user_id=user.id,
            template_key="notify.registry_verified", dedup_key=f"registry:{student.id}:verified",
            language=user.language,
        )
