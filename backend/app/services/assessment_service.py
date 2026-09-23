"""Nomzod bahosi: izoh, xodim tuzatishi va qaror tarixi (reja 3-bosqich).

Izoh (`match_explain`) har so'rovda JORIY profildan hisoblanadi, tuzatishlar
esa `assessment_overrides` da saqlanadi — oxirgisi amalda, oldingilari tarix.

AI YAKUNIY RAD JAVOBI BERMAYDI: AI faqat ball va izoh yozadi, nomzodlik
holatini (`candidacy_status`) o'zgartirmaydi. "Mos emas" degan xulosani
faqat XODIM qo'yadi (`verdict = NOT_SUITABLE`) va sababi majburiy.
"""
from __future__ import annotations

import uuid
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import audit
from app.models.application import Application, AssessmentOverride
from app.models.event import StatusEvent
from app.models.student import Student
from app.models.user import User
from app.schemas.assessment import AssessmentIn
from app.services import job_service, match_explain, skill_catalog


async def explanations(db: AsyncSession, apps: list[Application]) -> dict[uuid.UUID, dict]:
    """{application_id: izoh} — bitta partiyada (N+1 emas).

    `apps` da `student` (skills, projects, documents bilan) va `job` yuklangan
    bo'lishi kerak.
    """
    if not apps:
        return {}
    amap = await skill_catalog.alias_map(db)
    by_app: dict[uuid.UUID, list[AssessmentOverride]] = defaultdict(list)
    for o in (
        await db.execute(
            select(AssessmentOverride)
            .options(selectinload(AssessmentOverride.author))
            .where(AssessmentOverride.application_id.in_([a.id for a in apps]))
            .order_by(AssessmentOverride.created_at.asc())
        )
    ).scalars():
        by_app[o.application_id].append(o)
    return {
        a.id: match_explain.explain(
            job=a.job,
            student=a.student,
            amap=amap,
            docs_by_id={d.id: d for d in a.student.documents},
            overrides=by_app[a.id],
        )
        for a in apps
    }


def student_loads():
    """Izoh uchun kerakli yuklamalar — nomzodlar ro'yxati ham shuni ishlatadi."""
    return (
        selectinload(Application.student).selectinload(Student.skills),
        selectinload(Application.student).selectinload(Student.program),
        selectinload(Application.student).selectinload(Student.projects),
        selectinload(Application.student).selectinload(Student.documents),
        selectinload(Application.job),
    )


async def _load(db: AsyncSession, viewer: User, application_id) -> Application:
    app = (
        await db.execute(
            select(Application).options(*student_loads()).where(Application.id == application_id)
        )
    ).scalar_one_or_none()
    if app is None:
        raise HTTPException(status_code=404, detail="Nomzodlik topilmadi")
    # Vakansiya ko'rinishi (yopiq vakansiya) — ro'yxat bilan BIR XIL qoida.
    await job_service.get_or_404(db, app.job_id, viewer=viewer)
    return app


async def add_override(
    db: AsyncSession, officer: User, application_id, payload: AssessmentIn, *, ip: str | None
) -> dict:
    """Xodim talab holatini yoki umumiy xulosani tuzatadi. Yangi izoh qaytadi.

    Kalit JORIY izohda bo'lishi shart (yoki `verdict`): aks holda xato
    kalit bilan yozilgan tuzatish hech qayerda ko'rinmasdi va xodim
    "saqladim" deb o'ylardi.
    """
    app = await _load(db, officer, application_id)
    current = (await explanations(db, [app]))[app.id]
    keys = {it["key"] for it in (*current["rules"], *current["skills"])}
    if payload.key != match_explain.VERDICT_KEY and payload.key not in keys:
        raise HTTPException(status_code=422, detail="Bu nomzod izohida bunday talab yo'q")
    db.add(
        AssessmentOverride(
            application_id=app.id, key=payload.key, status=payload.status,
            note=payload.note.strip(), created_by=officer.id,
        )
    )
    audit.record(
        db, action="assessment.override", actor=officer, target_type="application",
        target_id=app.id, meta={"key": payload.key, "status": payload.status}, ip=ip,
    )
    await db.flush()
    return (await explanations(db, [app]))[app.id]


async def history(db: AsyncSession, viewer: User, application_id) -> list[dict]:
    """Qaror tarixi: holat o'zgarishlari + baho tuzatishlari, eng yangisi birinchi."""
    app = await _load(db, viewer, application_id)
    events = (
        await db.execute(
            select(StatusEvent).where(
                StatusEvent.entity_type == "application", StatusEvent.entity_id == app.id
            )
        )
    ).scalars()
    overrides = (
        await db.execute(
            select(AssessmentOverride)
            .options(selectinload(AssessmentOverride.author))
            .where(AssessmentOverride.application_id == app.id)
        )
    ).scalars()
    rows = [
        {
            "at": e.created_at, "kind": "status", "key": None,
            "old_status": e.old_status, "status": e.new_status,
            "note": e.reason, "author": e.actor_email, "source": e.source,
        }
        for e in events
    ] + [
        {
            "at": o.created_at, "kind": "assessment", "key": o.key,
            "old_status": None, "status": o.status, "note": o.note,
            "author": (o.author.username or o.author.corporate_email) if o.author else None,
            "source": "web",
        }
        for o in overrides
    ]
    # Suhbatlar va korxona fikri (4-bosqich) — "suhbatdan yakuniy natijagacha
    # tarix" bitta vaqt chizig'ida.
    from app.models.application import EmployerFeedback, Interview

    for iv in (
        await db.execute(select(Interview).where(Interview.application_id == app.id))
    ).scalars():
        rows.append({
            "at": iv.scheduled_at, "kind": "interview", "key": iv.format,
            "old_status": None, "status": iv.status,
            "note": iv.result_note or iv.location, "author": None, "source": "web",
        })
    for fb in (
        await db.execute(
            select(EmployerFeedback).where(EmployerFeedback.application_id == app.id)
        )
    ).scalars():
        rows.append({
            "at": fb.created_at, "kind": "employer_feedback", "key": fb.reason_code,
            "old_status": None, "status": fb.decision,
            "note": fb.comment, "author": None, "source": "employer_link",
        })
    rows.sort(key=lambda r: r["at"], reverse=True)
    return rows
