"""Talabalar reestrini xodim yuklaydi — holat, shablon, ko'rib chiqish, almashtirish (qaror LH)."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.audit import ClientIP
from app.core.config import settings
from app.core.database import get_db
from app.core.i18n import t
from app.core.permissions import Perm, require_perm
from app.models.audit import AuditLog
from app.models.registry import StudentRegistryEntry
from app.models.user import User
from app.services import registry_import, registry_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
Importer = Annotated[User, Depends(require_perm(Perm.REGISTRY_IMPORT))]

_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


async def _read(file: UploadFile, lang: str) -> bytes:
    limit = settings.MAX_UPLOAD_MB * 1024 * 1024
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=t("registry.too_big", lang, mb=settings.MAX_UPLOAD_MB))
    return data


@router.get("")
async def registry_status(_: Importer, db: DB) -> dict:
    """Reestr holati + oxirgi yuklash (kim, qachon, qaysi fayl)."""
    out = await registry_service.stats(db)
    active = StudentRegistryEntry.is_active.is_(True)
    out["with_birth_date"] = await db.scalar(
        select(func.count()).select_from(StudentRegistryEntry)
        .where(active, StudentRegistryEntry.birth_date.is_not(None)))
    row = (await db.execute(
        select(AuditLog, func.coalesce(User.full_name, User.username, User.corporate_email))
        .outerjoin(User, User.id == AuditLog.actor_id)
        .where(AuditLog.action == "registry.import")
        .order_by(AuditLog.created_at.desc()).limit(1)
    )).first()
    if row:
        log, name = row
        out["last_import"] = {"at": log.created_at.isoformat(), "by": name,
                              "file": (log.meta or {}).get("file")}
    else:
        # Panel orqali hali yuklanmagan (CLI yoki eski tizimdan) — qatorlarning o'zidan.
        last = (await db.execute(
            select(StudentRegistryEntry.created_at, StudentRegistryEntry.source_file)
            .where(active).order_by(StudentRegistryEntry.created_at.desc()).limit(1)
        )).first()
        out["last_import"] = {"at": last[0].isoformat(), "by": None, "file": last[1]} if last else None
    return out


@router.get("/template")
async def template(user: Importer) -> Response:
    # Fayl nomi ASCII: sarlavha latin-1 — o'zbekcha apostrof uni buzardi.
    return Response(
        registry_import.build_template(user.language.value), media_type=_XLSX,
        headers={"Content-Disposition": 'attachment; filename="ttpu_reestr_shablon.xlsx"'},
    )


@router.post("/preview")
async def preview(user: Importer, db: DB, file: Annotated[UploadFile, File()]) -> dict:
    lang = user.language.value
    data = await _read(file, lang)
    return await registry_import.preview(db, registry_import.parse(data), data, lang)


@router.post("/import")
async def import_registry(
    user: Importer, db: DB, ip: ClientIP,
    file: Annotated[UploadFile, File()],
    token: Annotated[str, Form(min_length=64, max_length=64)],
    accept_drop: Annotated[bool, Form()] = False,
) -> dict:
    """Ko'rib chiqilgan faylni yozadi. Qulf ICHIDA qayta hisoblanadi: token (fayl + reestr
    versiyasi) mos kelmasa 409 — oradagi boshqa import yoki boshqa fayl yozilmaydi."""
    lang = user.language.value
    data = await _read(file, lang)
    parsed = registry_import.parse(data)
    await registry_import.lock(db)
    report = await registry_import.preview(db, parsed, data, lang)
    if report["errors"]:
        raise HTTPException(status_code=422, detail=t("registry.has_errors", lang, n=report["error_total"]))
    if report["token"] != token:
        raise HTTPException(status_code=409, detail=t("registry.stale", lang))
    if report["large_drop"] and not accept_drop:
        raise HTTPException(status_code=409, detail=t("registry.large_drop", lang, n=report["deactivated"]))
    name = (file.filename or "reestr.xlsx")[:255]
    result = await registry_import.replace_snapshot(
        db, [r | {"source_sheet": parsed.sheet or "-"} for r in parsed.rows],
        source_file=name, actor=user, ip=ip,
    )
    audit.record(
        db, action="registry.import", actor=user, target_type="registry", target_id=result["batch"],
        meta={"file": name, "rows": report["rows"], "new_ids": report["new_ids"],
              "deactivated": report["deactivated"], "verified": result["verified"]},
        ip=ip,
    )
    return {"inserted": result["inserted"], "deactivated": report["deactivated"],
            "verified": result["verified"], "batch": result["batch"]}
