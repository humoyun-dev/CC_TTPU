"""Eski TTPU CRM (`ttpu_crm`, Django) ma'lumotlarini yangi tizimga ko'chirish (qaror LC).

    LEGACY_DATABASE_URL=postgresql+asyncpg://crm_user:***@localhost:5432/crm_server \\
    LEGACY_MEDIA_ROOT=/home/giga/ttpu_crm/server/media \\
    python -m scripts.import_legacy [--dry-run] [--verify-files]

Qoidalar:
- Eski baza FAQAT O'QILADI (`SET TRANSACTION READ ONLY`) — unga hech narsa yozilmaydi.
- Idempotent: yangi qatorlar ESKI UUID bilan yoziladi (foydalanuvchi — `uuid5`),
  `ON CONFLICT DO NOTHING`; qayta ishga tushirish dublikat yaratmaydi.
- `--dry-run`: hammasi bitta tranzaksiyada, oxirida ROLLBACK; fayllar omborga
  YOZILMAYDI — faqat o'qilib xeshi hisoblanadi (fayl yo'qligi shu yerda chiqadi).
- `--verify-files`: omborga yozilgan har hujjat qayta o'qilib xeshi solishtiriladi.
- Oxirida hisobot: har bo'lim uchun manbada / yangi bazada.

Moslash (eski -> yangi):
- `catalog_catalogitem` program+direction -> PROGRAM (eski kod va nom bilan);
  region -> REGION (`app.core.regions` kodlari, uz/ru/en nomlari bilan);
  yo'nalishi yo'q talabalar uchun "Yo'nalish ko'rsatilmagan" (LEGACY-UNKNOWN).
- `bot2_studentroster` (`default` kampaniya) -> `student_registry`; `induction`
  va `bot2_auto` satrlari dekanat ro'yxati EMAS (tekshiruvsiz ro'yxatdan o'tish
  uchun sun'iy) — ular reestrga kirmaydi, talabaning ID'si sifatida qoladi.
- `bot2_bot2student` + faol `bot2_bot2studentaccount` -> `users` (Telegram) +
  `students`; reestrdan o'tganlari reestr yozuviga bog'lanadi (tasdiqlangan).
- `bot2_bot2surveyresponse` (bandlik holati bor) -> `employment_surveys`
  (eski javoblar `answers.legacy` ichida); faqat induction bahosi (`q1`)
  bo'lganlari bandlik ma'lumoti emas — ko'chirilmaydi, eski bazada qoladi.
- `bot2_bot2document` + `ai_verification_document` -> `student_documents` +
  MinIO; bot sertifikatni "til bilimini tasdiqlovchi" deb so'ragan ->
  LANGUAGE_CERTIFICATE.
- `internships_internshiprequest` -> `employment_requests` (INTERNSHIP).
- `authn_user` -> xodim hisoblari NOFAOL holda (rol va 2FA texnik admin
  tomonidan "Xodimlar" bo'limida beriladi); hujjat tekshirganlar shu orqali.
- `bot1_*` (qabul boti), `audit_auditlog`, `ai_usage_log`, FSM, tokenlar —
  yangi tizimda mosi yo'q: eski bazada va zaxirada qoladi.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import os
import sys
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import create_async_engine

from app.core import academic, storage
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.regions import REGIONS
from app.models.catalog import CatalogItem
from app.models.document import StudentDocument
from app.models.enums import (
    CatalogItemType,
    DataSource,
    DocStatus,
    DocType,
    EmploymentStatus,
    Gender,
    RequestStatus,
    RequestType,
    SurveySource,
    UserLanguage,
    UserRole,
)
from app.models.placement import EmploymentRequest, EmploymentSurvey
from app.models.registry import StudentRegistryEntry
from app.models.student import Student
from app.models.user import User
from app.services.document_service import _object_name

# Barqaror nomlar maydoni: bir xil eski ID har safar bir xil yangi ID beradi.
NS = uuid.UUID("6f1c2a3e-7d4b-4c55-9a1e-2b8f0c4d7e91")
IMPORT_BATCH = uuid.uuid5(NS, "registry-import")
UNKNOWN_PROGRAM = uuid.uuid5(NS, "program:unknown")

# Eski hudud kodi -> `app.core.regions` kodi. Qarshi — Qashqadaryo, Nukus —
# Qoraqalpog'iston markazi; "Tashkent" (TASH) shahar deb olinadi.
REGION_MAP = {
    "TASH": "TASHKENT_CITY", "REG_TASH": "TASHKENT_CITY", "REG_TASHREG": "TASHKENT",
    "REG_AND": "ANDIJAN", "REG_BUK": "BUKHARA", "REG_FER": "FERGANA", "REG_JIZ": "JIZZAKH",
    "REG_NAV": "NAVOI", "REG_NAM": "NAMANGAN", "REG_QAR": "KASHKADARYA",
    "REG_SAM": "SAMARKAND", "REG_SUR": "SURKHANDARYA", "REG_SYR": "SYRDARYA",
    "REG_KHO": "KHOREZM", "REG_NUK": "KARAKALPAKSTAN",
}
DOC_TYPES = {
    "certificate": DocType.LANGUAGE_CERTIFICATE,
    "cv": DocType.RESUME_CV,
    "employment": DocType.EMPLOYMENT_PROOF,
}
DOC_STATUS = {"accepted": DocStatus.AI_VERIFIED, "rejected": DocStatus.REJECTED}


def student_user_id(old_student_id) -> uuid.UUID:
    return uuid.uuid5(NS, f"student-user:{old_student_id}")


def staff_user_id(old_user_id) -> uuid.UUID:
    return uuid.uuid5(NS, f"staff:{old_user_id}")


def _blank(v: Any) -> Any:
    return None if v is None or (isinstance(v, str) and not v.strip()) else v


def employment_status(row: dict) -> EmploymentStatus | None:
    status = (row["employment_status"] or "").strip()
    if status == "employed":
        return EmploymentStatus.EMPLOYED
    if status == "unemployed":
        want = (row["consents"] or {}).get("want_help")
        return EmploymentStatus.SEEKING if want else EmploymentStatus.NOT_SEEKING
    return None  # faqat induction bahosi — bandlik ma'lumoti emas


async def _fetch(conn, sql: str) -> list[dict]:
    return [dict(r) for r in (await conn.execute(text(sql))).mappings()]


async def load_legacy(url: str) -> dict[str, list[dict]]:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SET TRANSACTION READ ONLY"))
            return {
                "catalog": await _fetch(conn, "SELECT * FROM catalog_catalogitem"),
                "staff": await _fetch(conn, "SELECT id, email, first_name, last_name, role, "
                                            "is_active, date_joined FROM authn_user"),
                "roster": await _fetch(conn, "SELECT * FROM bot2_studentroster"),
                "students": await _fetch(conn, "SELECT * FROM bot2_bot2student"),
                "accounts": await _fetch(conn, "SELECT * FROM bot2_bot2studentaccount WHERE is_active"),
                "surveys": await _fetch(conn, "SELECT * FROM bot2_bot2surveyresponse"),
                "documents": await _fetch(conn, "SELECT * FROM bot2_bot2document"),
                "verifications": await _fetch(conn, "SELECT * FROM ai_verification_document"),
                "internships": await _fetch(conn, "SELECT * FROM internships_internshiprequest"),
            }
    finally:
        await engine.dispose()


async def _insert(db, model, rows: list[dict]) -> None:
    for i in range(0, len(rows), 500):
        chunk = rows[i:i + 500]
        if chunk:
            await db.execute(pg_insert(model).values(chunk).on_conflict_do_nothing())


async def run(*, legacy_url: str, media_root: Path, dry_run: bool, verify_files: bool) -> dict:
    data = await load_legacy(legacy_url)
    now = datetime.now(UTC)
    report: dict[str, Any] = {}
    roster = {r["id"]: r for r in data["roster"]}
    catalog = {c["id"]: c for c in data["catalog"]}

    async with AsyncSessionLocal() as db:
        # ── 1. Katalog ────────────────────────────────────────────────────
        used = {r["program_id"] for r in data["roster"]} | {s["program_id"] for s in data["surveys"]}
        programs = [
            c for c in data["catalog"]
            if c["type"] in ("program", "direction") and (c["is_active"] or c["id"] in used)
        ]
        await _insert(db, CatalogItem, [
            {
                "id": c["id"], "type": CatalogItemType.PROGRAM, "code": c["code"] or f"LEGACY-{c['id']}",
                "name_uz": _blank(c["name_uz"]) or c["name"], "name_ru": _blank(c["name_ru"]),
                "name_en": _blank(c["name_en"]) or c["name"], "is_active": c["is_active"],
                "sort_order": c["sort_order"], "created_at": c["created_at"], "updated_at": c["updated_at"],
            }
            for c in programs
        ] + [{
            "id": UNKNOWN_PROGRAM, "type": CatalogItemType.PROGRAM, "code": "LEGACY-UNKNOWN",
            "name_uz": "Yo'nalish ko'rsatilmagan", "name_ru": "Направление не указано",
            "name_en": "Programme not specified", "is_active": False, "sort_order": 999,
            "created_at": now, "updated_at": now,
        }])
        await _insert(db, CatalogItem, [
            {"id": uuid.uuid5(NS, f"region:{code}"), "type": CatalogItemType.REGION, "code": code,
             "name_uz": uz, "name_ru": ru, "name_en": en, "sort_order": i}
            for i, (code, uz, ru, en) in enumerate(REGIONS)
        ])
        region_ids = dict((await db.execute(
            select(CatalogItem.code, CatalogItem.id).where(CatalogItem.type == CatalogItemType.REGION)
        )).all())
        program_ids = {c["id"] for c in programs}
        program_ids |= set((await db.execute(
            select(CatalogItem.id).where(CatalogItem.id.in_([c["id"] for c in programs]))
        )).scalars())

        def region_of(old_id):
            c = catalog.get(old_id)
            code = REGION_MAP.get(c["code"]) if c else None
            return region_ids.get(code) if code else None

        # ── 2. Xodimlar (nofaol) ──────────────────────────────────────────
        await _insert(db, User, [
            {
                "id": staff_user_id(u["id"]), "corporate_email": u["email"].strip().lower(),
                "full_name": " ".join(x for x in (u["first_name"], u["last_name"]) if x) or None,
                "role": UserRole.PLACEMENT_OFFICER, "is_active": False, "email_verified": True,
                "password_hash": None, "created_at": u["date_joined"], "updated_at": u["date_joined"],
            }
            for u in data["staff"]
        ])
        staff_ids = dict((await db.execute(
            select(User.corporate_email, User.id).where(
                User.corporate_email.in_([u["email"].strip().lower() for u in data["staff"]])
            )
        )).all())
        staff_map = {u["id"]: staff_ids.get(u["email"].strip().lower()) for u in data["staff"]}

        # ── 3. Reestr (faqat dekanat ro'yxati) ─────────────────────────────
        registry_rows = [r for r in data["roster"] if r["roster_campaign"] == "default"]
        await _insert(db, StudentRegistryEntry, [
            {
                "id": r["id"], "student_id_number": r["student_external_id"].strip(),
                "full_name": " ".join(x for x in (r["last_name"], r["first_name"]) if x).strip() or "—",
                "course_year": r["course_year"], "birth_date": r["birth_date"],
                "program_hint": (catalog.get(r["program_id"]) or {}).get("name"),
                "source_sheet": "legacy:ttpu_crm", "source_file": "bot2_studentroster",
                "import_batch": IMPORT_BATCH, "is_active": r["is_active"],
                "created_at": r["created_at"], "updated_at": r["updated_at"],
            }
            for r in registry_rows
        ])
        registry_ids = {r["id"] for r in registry_rows}

        # ── 4. Talabalar va ularning hisoblari ─────────────────────────────
        telegram = {a["student_id"]: a["telegram_user_id"] for a in data["accounts"]}
        surveys_by_student: dict = {}
        for s in sorted(data["surveys"], key=lambda s: s["submitted_at"] or s["created_at"]):
            surveys_by_student.setdefault(s["student_id"], []).append(s)

        users, students = [], []
        for st in data["students"]:
            r = roster[st["roster_id"]]
            history = surveys_by_student.get(st["id"], [])
            program = r["program_id"] if r["program_id"] in program_ids else None
            if program is None:
                program = next((s["program_id"] for s in reversed(history) if s["program_id"] in program_ids), None)
            cohort = None
            if r["course_year"]:
                cohort = academic.cohort_from_course(r["course_year"], r["created_at"])
            else:
                last = next((s for s in reversed(history) if s["course_year"]), None)
                if last:
                    cohort = academic.cohort_from_course(last["course_year"], last["submitted_at"] or last["created_at"])
            employment = [s for s in history if employment_status(s)]
            share = (employment[-1]["consents"] or {}).get("share_with_employers") if employment else None
            uid = student_user_id(st["id"])
            users.append({
                "id": uid, "telegram_id": telegram.get(st["id"]) or st["telegram_user_id"],
                "role": UserRole.STUDENT,
                "language": UserLanguage.RU if st["language"] == "ru" else UserLanguage.UZ,
                "is_active": True, "email_verified": False, "password_hash": None,
                "corporate_email": None, "created_at": st["created_at"], "updated_at": st["updated_at"],
            })
            students.append({
                "id": st["id"], "user_id": uid, "student_id_number": r["student_external_id"].strip(),
                "first_name": _blank(st["first_name"]) or r["first_name"] or "—",
                "last_name": _blank(st["last_name"]) or r["last_name"] or "—",
                "phone_number": _blank(st["phone"]), "birth_date": r["birth_date"],
                "gender": {"male": Gender.MALE, "female": Gender.FEMALE}.get(st["gender"]),
                "program_id": program or UNKNOWN_PROGRAM, "cohort_year": cohort,
                "region_id": region_of(st["region_id"]), "data_source": DataSource.SELF_REPORTED,
                "share_with_employers": share if isinstance(share, bool) else None,
                "registry_entry_id": r["id"] if r["id"] in registry_ids else None,
                "registry_matched_at": st["created_at"] if r["id"] in registry_ids else None,
                # Embedding navbatiga: busiz AI saralashda (pgvector) talaba chiqmaydi —
                # fon vazifasi faqat `embedding_stale_at` belgilanganlarni oladi.
                "embedding_stale_at": now,
                "created_at": st["created_at"], "updated_at": st["updated_at"],
            })
        await _insert(db, User, users)
        await _insert(db, Student, students)
        report["students_no_program"] = sum(1 for s in students if s["program_id"] == UNKNOWN_PROGRAM)

        # ── 5. Bandlik so'rovnomalari ──────────────────────────────────────
        survey_rows = []
        for s in data["surveys"]:
            status = employment_status(s)
            if status is None:
                continue
            survey_rows.append({
                "id": s["id"], "student_id": s["student_id"], "status": status,
                "company_name": _blank(s["employment_company"]), "position": _blank(s["employment_role"]),
                "source": SurveySource.SURVEY, "idempotency_key": f"legacy:{s['id']}",
                "answers": {"legacy": {
                    "answers": s["answers"], "consents": s["consents"], "campaign": s["survey_campaign"],
                    "course_year": s["course_year"], "suggestions": _blank(s["suggestions"]),
                }},
                # Jadval append-only: faqat `created_at` (yuborilgan payt).
                "created_at": s["submitted_at"] or s["created_at"],
            })
        await _insert(db, EmploymentSurvey, survey_rows)
        report["surveys_rating_only_skipped"] = len(data["surveys"]) - len(survey_rows)

        # ── 6. Hujjatlar + fayllar ─────────────────────────────────────────
        verification = {v["source_document_id"]: v for v in data["verifications"] if v["source_document_id"]}
        doc_rows, missing = [], []
        for d in data["documents"]:
            path = media_root / d["file"]
            if not path.is_file():
                missing.append(d["file"])
                continue
            blob = path.read_bytes()
            digest = hashlib.sha256(blob).hexdigest()
            doc_type = DOC_TYPES[d["doc_type"]]
            name = _object_name(d["student_id"], doc_type, digest, d["original_filename"])
            ctype = d["mime_type"] or "application/octet-stream"
            file_path = (
                f"{settings.MINIO_BUCKET}/{name}" if dry_run
                else await asyncio.to_thread(storage.put_document, name, blob, ctype)
            )
            v = verification.get(d["id"]) or {}
            doc_rows.append({
                "id": d["id"], "student_id": d["student_id"], "doc_type": doc_type,
                "file_path": file_path, "file_hash": digest, "content_type": ctype,
                "ai_confidence_score": round(v["confidence_score"] * 100, 2) if v.get("confidence_score") is not None else None,
                "ai_extracted_data": {"legacy": {
                    k: v.get(k) for k in ("extracted_data", "flags", "ai_summary", "confidence_level",
                                          "status", "final_decision", "error_message")
                }} if v else {},
                "ai_anomaly_detected": bool(v.get("flags")),
                "status": DOC_STATUS.get(v.get("final_decision"), DocStatus.NEEDS_REVIEW),
                "review_notes": _blank(v.get("review_note")), "reviewed_at": v.get("reviewed_at"),
                "verified_by": staff_map.get(v.get("reviewed_by_id")),
                "created_at": d["created_at"], "updated_at": d["updated_at"],
            })
        await _insert(db, StudentDocument, doc_rows)
        report["documents_missing_file"] = missing

        # ── 7. Amaliyot arizalari ──────────────────────────────────────────
        await _insert(db, EmploymentRequest, [
            {
                "id": i["id"], "student_id": i["student_id"], "type": RequestType.INTERNSHIP,
                "status": RequestStatus.SUBMITTED if i["status"] == "pending" else RequestStatus.CLOSED,
                "interests": f"Amaliyot: {i['company_name']}" if _blank(i["company_name"]) else None,
                "note": _blank(i["note"]), "staff_reply": _blank(i["staff_comment"]),
                "draft_data": {"legacy": {"company_name": i["company_name"], "status": i["status"]}},
                "created_by": student_user_id(i["student_id"]),
                "submitted_at": i["created_at"],
                "closed_at": i["reviewed_at"] if i["status"] != "pending" else None,
                "closure_reason": f"Eski tizimda: {i['status']}" if i["status"] != "pending" else None,
                "idempotency_key": f"{i['student_id']}:INTERNSHIP" if i["status"] == "pending" else None,
                "created_at": i["created_at"], "updated_at": i["updated_at"],
            }
            for i in data["internships"]
        ])

        # ── Hisobot: manbada / yangi bazada ────────────────────────────────
        async def present(model, ids) -> int:
            ids = list(ids)
            return (await db.execute(select(func.count()).select_from(model).where(model.id.in_(ids)))).scalar_one() if ids else 0

        report["counts"] = {
            "registry": (len(registry_rows), await present(StudentRegistryEntry, registry_ids)),
            "students": (len(students), await present(Student, [s["id"] for s in students])),
            "users_with_telegram": (sum(1 for u in users if u["telegram_id"]),
                                    (await db.execute(select(func.count()).select_from(User).where(
                                        User.id.in_([u["id"] for u in users]), User.telegram_id.is_not(None)))).scalar_one()),
            "employment_surveys": (len(survey_rows), await present(EmploymentSurvey, [s["id"] for s in survey_rows])),
            "documents": (len(data["documents"]), await present(StudentDocument, [d["id"] for d in doc_rows])),
            "internships": (len(data["internships"]), await present(EmploymentRequest, [i["id"] for i in data["internships"]])),
            "staff": (len(data["staff"]), sum(1 for v in staff_map.values() if v)),
        }
        report["survey_status"] = dict(Counter(s["status"].value for s in survey_rows))
        report["doc_status"] = dict(Counter(d["status"].value for d in doc_rows))

        if dry_run:
            await db.rollback()
        else:
            await db.commit()

    if verify_files and not dry_run:
        bad = []
        for d in doc_rows:
            blob = await asyncio.to_thread(storage.get_document_bytes, storage.object_key(d["file_path"]))
            if hashlib.sha256(blob).hexdigest() != d["file_hash"]:
                bad.append(d["id"])
        report["files_verified"] = (len(doc_rows) - len(bad), len(doc_rows))
        report["files_bad"] = bad
    report["dry_run"] = dry_run
    report["finished_at"] = now.isoformat()
    return report


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--verify-files", action="store_true")
    args = ap.parse_args()
    url = os.environ.get("LEGACY_DATABASE_URL")
    media = os.environ.get("LEGACY_MEDIA_ROOT")
    if not url or not media:
        sys.exit("LEGACY_DATABASE_URL va LEGACY_MEDIA_ROOT majburiy")
    report = asyncio.run(run(
        legacy_url=url, media_root=Path(media), dry_run=args.dry_run, verify_files=args.verify_files,
    ))
    for k, v in report.items():
        print(f"{k}: {v}")
    if any(src != dst for src, dst in report["counts"].values()) or report["documents_missing_file"]:
        sys.exit("TEKSHIRUV: manba va yangi baza soni mos emas yoki fayl yo'q — yuqoridagi hisobotga qarang")


if __name__ == "__main__":
    main()
