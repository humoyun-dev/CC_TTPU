"""Majburiy amaliyot (qaror LO).

`router` — FAQAT bot (`Bearer <TELEGRAM_BOT_TOKEN>` + `X-Telegram-Id`). Talaba
JWT'si bu yerga kira OLMAYDI: ping'dagi koordinata va vaqt Telegram'dan kelishi
kerak — aks holda talaba o'zi istagan nuqtani to'g'ridan-to'g'ri yuborib soat
"to'ldirardi".

`admin_router` — xodim: normani belgilaydi va kuzatadi. Soatni, kompaniyani
yoki ofis nuqtasini qo'lda o'zgartirish endpointi ATAYLAB yo'q.
"""
from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from openpyxl import Workbook
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.core.academic import TZ
from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.i18n import t
from app.core.pagination import Paginate
from app.core.permissions import Perm, require_perm
from app.core.security import ActingUser, CurrentUser, require_bot_service
from app.models.catalog import CatalogItem
from app.models.practice import (
    PracticeCompany,
    PracticeRequirement,
    PracticeSession,
    StudentPractice,
)
from app.models.student import Student
from app.models.user import User
from app.schemas.practice import ApplyIn, LookupIn, PingIn, RequirementIn, SiteIn
from app.services import practice_engine as engine
from app.services import practice_service as svc
from app.services.export_service import _put

DB = Annotated[AsyncSession, Depends(get_db)]

router = APIRouter(dependencies=[Depends(require_bot_service)])
admin_router = APIRouter()
student_router = APIRouter()

Reader = Annotated[User, Depends(require_perm(Perm.PRACTICE_READ))]
Manager = Annotated[User, Depends(require_perm(Perm.PRACTICE_MANAGE))]


# ── Bot ───────────────────────────────────────────────────────────────────────
@router.get("/status")
async def bot_status(user: ActingUser, db: DB) -> dict:
    return await svc.status(db, await svc.student_of(db, user))


@router.post("/company/lookup")
async def bot_lookup(payload: LookupIn, user: ActingUser, db: DB) -> dict:
    student = await svc.student_of(db, user)
    result, company = await svc.lookup_company(db, student, payload.stir, user.language)
    return {"result": result, "company": svc.company_view(company)}


@router.post("/apply", status_code=201)
async def bot_apply(payload: ApplyIn, user: ActingUser, db: DB) -> dict:
    student = await svc.student_of(db, user)
    practice = await svc.apply(
        db, student, user.language, stir_value=payload.stir,
        location_consent=payload.location_consent,
        manual=payload.manual.model_dump() if payload.manual else None,
    )
    return await svc.practice_view(db, practice)


@router.post("/site")
async def bot_site(payload: SiteIn, user: ActingUser, db: DB) -> dict:
    student = await svc.student_of(db, user)
    practice = await svc.set_site(db, student, user.language, payload.latitude, payload.longitude)
    return await svc.practice_view(db, practice)


@router.post("/ping")
async def bot_ping(payload: PingIn, user: ActingUser, db: DB) -> dict:
    student = await svc.student_of(db, user)
    practice = await svc.current_practice(db, student)
    if practice is None:
        raise HTTPException(status_code=404, detail=t("practice.err.no_practice", user.language))
    result = await engine.process_ping(db, practice.id, engine.PingInput(
        message_id=payload.message_id,
        ts=datetime.fromtimestamp(payload.ts, tz=UTC),
        latitude=payload.latitude, longitude=payload.longitude,
        accuracy_m=payload.accuracy_m, live_period=payload.live_period,
        is_forwarded=payload.is_forwarded,
    ))
    view = await svc.practice_view(db, practice)
    return {**view, "events": result.events, "reason": result.reason,
            "inside": result.inside, "distance_m": result.distance_m}


# ── Talaba (veb): faqat O'QISH ────────────────────────────────────────────────
@student_router.get("")
async def my_progress(user: CurrentUser, db: DB) -> dict:
    """Talabaning o'z progressi. Yozish yo'li yo'q: soat faqat bot ping'idan keladi."""
    student = await svc.student_of(db, user)
    st = await svc.status(db, student)
    practice = await svc.current_practice(db, student)
    sessions = []
    if st["practice"] and practice:
        sessions = await svc.recent_sessions(db, practice)
    return {**st, "sessions": sessions}


# ── Xodim: normalar ───────────────────────────────────────────────────────────
def _req_row(r: PracticeRequirement, program: str | None, count: int) -> dict:
    return {**svc.requirement_view(r), "course_year": r.course_year,
            "program_id": str(r.program_id) if r.program_id else None,
            "program_name": program, "is_active": r.is_active, "practices_count": count}


@admin_router.get("/requirements")
async def list_requirements(user: Reader, db: DB) -> list[dict]:
    count = (select(func.count()).select_from(StudentPractice)
             .where(StudentPractice.requirement_id == PracticeRequirement.id).scalar_subquery())
    rows = (await db.execute(
        select(PracticeRequirement, CatalogItem, count)
        .outerjoin(CatalogItem, CatalogItem.id == PracticeRequirement.program_id)
        .order_by(PracticeRequirement.starts_on.desc(), PracticeRequirement.course_year)
    )).all()
    lang = user.language.value
    return [_req_row(r, c.label(lang) if c else None, n) for r, c, n in rows]


async def _check_program(db: AsyncSession, program_id: uuid.UUID | None, lang) -> None:
    if program_id and not await db.get(CatalogItem, program_id):
        raise HTTPException(status_code=422, detail=t("practice.err.bad_program", lang))


@admin_router.post("/requirements", status_code=201)
async def create_requirement(payload: RequirementIn, user: Manager, db: DB, ip: ClientIP) -> dict:
    await _check_program(db, payload.program_id, user.language)
    r = PracticeRequirement(**payload.model_dump())
    db.add(r)
    await db.flush()
    audit.record(db, action="practice.requirement_create", actor=user,
                 target_type="practice_requirement", target_id=str(r.id),
                 meta=payload.model_dump(mode="json"), ip=ip)
    return {"id": str(r.id)}


@admin_router.put("/requirements/{req_id}")
async def update_requirement(req_id: uuid.UUID, payload: RequirementIn, user: Manager, db: DB,
                             ip: ClientIP) -> dict:
    r = await db.get(PracticeRequirement, req_id)
    if r is None:
        raise HTTPException(status_code=404, detail=t("practice.err.not_found", user.language))
    await _check_program(db, payload.program_id, user.language)
    for k, v in payload.model_dump().items():
        setattr(r, k, v)
    audit.record(db, action="practice.requirement_update", actor=user,
                 target_type="practice_requirement", target_id=str(r.id),
                 meta=payload.model_dump(mode="json"), ip=ip)
    return {"id": str(r.id)}


@admin_router.delete("/requirements/{req_id}", status_code=204)
async def delete_requirement(req_id: uuid.UUID, user: Manager, db: DB, ip: ClientIP) -> Response:
    r = await db.get(PracticeRequirement, req_id)
    if r is None:
        raise HTTPException(status_code=404, detail=t("practice.err.not_found", user.language))
    if await db.scalar(select(StudentPractice.id).where(StudentPractice.requirement_id == req_id).limit(1)):
        raise HTTPException(status_code=409, detail=t("practice.err.requirement_in_use", user.language))
    await db.delete(r)
    audit.record(db, action="practice.requirement_delete", actor=user,
                 target_type="practice_requirement", target_id=str(req_id), meta={"title": r.title}, ip=ip)
    return Response(status_code=204)


# ── Xodim: kuzatish (faqat o'qish) ────────────────────────────────────────────
def _students_query(requirement_id: uuid.UUID | None, status: str | None, q: str | None):
    stmt = (select(StudentPractice, Student)
            .join(Student, Student.id == StudentPractice.student_id)
            .join(PracticeCompany, PracticeCompany.id == StudentPractice.company_id))
    if requirement_id:
        stmt = stmt.where(StudentPractice.requirement_id == requirement_id)
    if status:
        stmt = stmt.where(StudentPractice.status == status)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(
            Student.first_name.ilike(like), Student.last_name.ilike(like),
            Student.student_id_number.ilike(like), PracticeCompany.name.ilike(like),
            PracticeCompany.stir.ilike(like),
        ))
    return stmt


async def _session_flags(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[str]]:
    out: dict[uuid.UUID, set[str]] = {}
    for pid, flags in (await db.execute(
        select(PracticeSession.practice_id, PracticeSession.flags)
        .where(PracticeSession.practice_id.in_(ids), func.jsonb_array_length(PracticeSession.flags) > 0)
    )).all():
        out.setdefault(pid, set()).update(flags)
    return {k: sorted(v) for k, v in out.items()}


def _student_row(p: StudentPractice, s: Student, session_flags: list[str]) -> dict:
    return {
        "id": str(p.id), "student_id": str(s.id), "student_id_number": s.student_id_number,
        "student_name": f"{s.first_name} {s.last_name}".strip(),
        "requirement_id": str(p.requirement_id), "requirement_title": p.requirement.title,
        "company_name": p.company.name, "company_stir": p.company.stir,
        "company_source": p.company.source,
        "counted_minutes": p.counted_minutes, "required_minutes": p.requirement.required_hours * 60,
        "credits_total": p.requirement.credits,
        "credits_earned": svc.earned_credits(
            p.counted_minutes, p.requirement.required_hours, p.requirement.credits),
        "student_course": s.course_year,
        "status": p.status, "flags": p.flags, "session_flags": session_flags,
        "site_lat": float(p.site_lat) if p.site_lat is not None else None,
        "site_lng": float(p.site_lng) if p.site_lng is not None else None,
        "site_radius_m": p.site_radius_m,
        "last_ping_at": p.last_ping_at.isoformat() if p.last_ping_at else None,
        "completed_at": p.completed_at.isoformat() if p.completed_at else None,
        "created_at": p.created_at.isoformat(),
    }


@admin_router.get("/students")
async def list_students(
    _: Reader, db: DB, page: Paginate,
    requirement_id: uuid.UUID | None = None, status: str | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> dict:
    stmt = _students_query(requirement_id, status, q)
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.execute(
        stmt.order_by(StudentPractice.created_at.desc()).limit(page.limit).offset(page.offset)
    )).all()
    flags = await _session_flags(db, [p.id for p, _ in rows])
    return {"items": [_student_row(p, s, flags.get(p.id, [])) for p, s in rows], "total": total}


@admin_router.get("/summary")
async def summary(_: Reader, db: DB, requirement_id: uuid.UUID | None = None) -> dict:
    stmt = select(StudentPractice.status, func.count()).group_by(StudentPractice.status)
    if requirement_id:
        stmt = stmt.where(StudentPractice.requirement_id == requirement_id)
    counts = dict((await db.execute(stmt)).all())
    keys = ("needs_location", "active", "completed", "failed")
    return {"total": sum(counts.values()), **{k: counts.get(k, 0) for k in keys}}


@admin_router.get("/students/{practice_id}/sessions")
async def student_sessions(practice_id: uuid.UUID, _: Reader, db: DB) -> list[dict]:
    rows = (await db.scalars(
        select(PracticeSession).where(PracticeSession.practice_id == practice_id)
        .order_by(PracticeSession.started_at.desc())
    )).all()
    iso = lambda v: v.isoformat() if v else None  # noqa: E731
    return [{
        "id": str(s.id), "local_date": s.local_date.isoformat(), "started_at": iso(s.started_at),
        "last_inside_at": iso(s.last_inside_at), "ended_at": iso(s.ended_at),
        "end_reason": s.end_reason, "raw_minutes": s.raw_minutes,
        "credited_minutes": s.credited_minutes, "flags": s.flags,
    } for s in rows]


MAP_CAP = 5000


@admin_router.get("/map")
async def map_points(
    _: Reader, db: DB, requirement_id: uuid.UUID | None = None, status: str | None = None,
) -> dict:
    """Amaliyot joylari xaritasi (dekan varag'i: "location, places of practice").

    Nuqta — talaba yuborgan OFIS nuqtasi (radius markazi), yuridik manzil emas.
    Joyi hali yuborilmagan amaliyot (`needs_location`) xaritada yo'q, lekin
    `without_site` bilan sanaladi: xodim nechtasi xaritaga tushmaganini bilsin.
    """
    base = _students_query(requirement_id, status, None)
    total = await db.scalar(select(func.count()).select_from(base.subquery()))
    with_site = base.where(StudentPractice.site_lat.is_not(None), StudentPractice.site_lng.is_not(None))
    placed = await db.scalar(select(func.count()).select_from(with_site.subquery()))
    rows = (await db.execute(
        with_site.order_by(StudentPractice.created_at.desc()).limit(MAP_CAP)
    )).all()
    items = [{
        "id": str(p.id), "student_id": str(s.id), "student_name": f"{s.first_name} {s.last_name}".strip(),
        "student_id_number": s.student_id_number, "company_name": p.company.name,
        "lat": float(p.site_lat), "lng": float(p.site_lng), "radius_m": p.site_radius_m,
        "status": p.status, "counted_minutes": p.counted_minutes,
        "required_minutes": p.requirement.required_hours * 60,
        "credits_total": p.requirement.credits,
        "credits_earned": svc.earned_credits(
            p.counted_minutes, p.requirement.required_hours, p.requirement.credits),
    } for p, s in rows]
    return {"items": items, "without_site": max(0, (total or 0) - (placed or 0)), "truncated": (placed or 0) > MAP_CAP}


@admin_router.get("/companies")
async def list_companies(
    _: Reader, db: DB, page: Paginate,
    q: Annotated[str | None, Query(max_length=100)] = None, source: str | None = None,
) -> dict:
    count = (select(func.count()).select_from(StudentPractice)
             .where(StudentPractice.company_id == PracticeCompany.id).scalar_subquery())
    stmt = select(PracticeCompany, count)
    if source:
        stmt = stmt.where(PracticeCompany.source == source)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(PracticeCompany.name.ilike(like), PracticeCompany.stir.ilike(like)))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = (await db.execute(
        stmt.order_by(PracticeCompany.name).limit(page.limit).offset(page.offset)
    )).all()
    return {"total": total, "items": [{
        "id": str(c.id), "stir": c.stir, "name": c.name, "legal_address": c.legal_address,
        "status": c.status, "director": c.director, "oked": c.oked, "phone": c.phone,
        "source": c.source, "practices_count": n,
        "fetched_at": c.fetched_at.isoformat() if c.fetched_at else None,
    } for c, n in rows]}


_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@admin_router.get("/export.xlsx")
async def export_xlsx(
    user: Reader, db: DB, ip: ClientIP,
    requirement_id: uuid.UUID | None = None, status: str | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
) -> Response:
    lang = user.language.value
    rows = (await db.execute(
        _students_query(requirement_id, status, q).order_by(Student.last_name, Student.first_name)
    )).all()
    flags = await _session_flags(db, [p.id for p, _ in rows])
    wb = Workbook()
    ws = wb.active
    ws.title = t("practice.xlsx.sheet", lang)[:31]
    ws.append([t(f"practice.xlsx.{c}", lang) for c in (
        "student_id", "name", "requirement", "company", "stir", "source",
        "counted", "required", "status", "flags", "completed_at")])
    for r, (p, s) in enumerate(rows, start=2):
        all_flags = list(dict.fromkeys([*p.flags, *flags.get(p.id, [])]))
        # `_put` — matnni MATN qilib yozadi: talaba kiritgan "=HYPERLINK(...)" kompaniya
        # nomi xodimning Excel'ida formula bo'lib ishga tushmasin.
        for c, value in enumerate([
            s.student_id_number, f"{s.last_name} {s.first_name}".strip(), p.requirement.title,
            p.company.name, p.company.stir, t(f"practice.source.{p.company.source}", lang),
            round(p.counted_minutes / 60, 2), p.requirement.required_hours,
            t(f"practice.status.{p.status}", lang),
            ", ".join(t(f"practice.flag.{f}", lang) for f in all_flags),
            p.completed_at.astimezone(TZ).strftime("%Y-%m-%d %H:%M") if p.completed_at else None,
        ], start=1):
            _put(ws.cell(r, c), value)
    buf = io.BytesIO()
    wb.save(buf)
    audit.record(db, action="practice.export", actor=user, target_type="practice",
                 target_id=str(requirement_id or "all"), meta={"rows": len(rows)}, ip=ip)
    return Response(buf.getvalue(), media_type=_XLSX,
                    headers={"Content-Disposition": 'attachment; filename="majburiy_amaliyot.xlsx"'})
