"""Pilot bahosi: suratlar, maqsadlar bilan taqqoslash, raqamdan yozuvga (reja 6-bosqich).

Qabul mezoni: "hisobotdagi har raqam boshlang'ich yozuvlarga bog'langan;
noma'lum natijalar alohida; pilot boshlanishi bilan taqqoslash mavjud".

TAQQOSLASH ADOLATLI: surat ham, joriy holat ham `report_service.pilot_report`
ning O'ZI — bitta usul ikki sanada, ikki xil hisoblash emas.

MAQSADLAR — reja jadvalidan ("pilot uchun taklif qilinayotgan maqsadlar"):
  - dastlabki saralash vaqti: boshlang'ichdan kamida 30% qisqarish;
  - korxona fikri qayd etilgan yuborilgan nomzodlar: kamida 80%;
  - roziliksiz hujjat ochilishi: 0;
  - asosiy oqimlardagi ochiq kritik xatolar: 0 — tizim buni O'LCHAMAYDI
    (xato kuzatuvchisi tashqarida), "qo'lda" deb qaytadi;
  - suhbat va taklifga o'tish: maqsadsiz o'lchanadi (reja: "boshlang'ich
    natijaga qarab belgilanadi").

Raqam yetarli ma'lumotsiz bo'lsa holat "noma'lum" — hech qachon "yetdi"
yoki "yetmadi" deb taxmin qilinmaydi.
"""
from __future__ import annotations

from datetime import date

from fastapi import HTTPException
from sqlalchemy import String, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit
from app.models.application import Application, EmployerFeedback
from app.models.company import EmployerAccessLog
from app.services.employer_link_service import SUCCEEDED
from app.models.enums import AccessAction, CandidacyStatus
from app.models.event import StatusEvent
from app.models.job import Job
from app.models.report import ReportSnapshot
from app.models.user import User
from app.services import report_service

MET, NOT_MET, UNKNOWN, MANUAL, MEASURED = "MET", "NOT_MET", "UNKNOWN", "MANUAL", "MEASURED"


async def save_snapshot(
    db: AsyncSession, user: User, *, label: str, note: str | None,
    date_from: date | None, date_to: date | None, ip: str | None,
) -> ReportSnapshot:
    metrics = await report_service.pilot_report(db, date_from=date_from, date_to=date_to)
    snap = ReportSnapshot(
        kind="pilot", label=label.strip(), note=(note or "").strip() or None,
        period_from=date_from, period_to=date_to, metrics=metrics, taken_by=user.id,
    )
    db.add(snap)
    await db.flush()
    audit.record(
        db, action="report.snapshot", actor=user, target_type="report_snapshot",
        target_id=snap.id, meta={"label": snap.label}, ip=ip,
    )
    await db.refresh(snap, ["created_at"])
    return snap


async def list_snapshots(db: AsyncSession) -> list[ReportSnapshot]:
    return list(
        (await db.execute(
            select(ReportSnapshot).where(ReportSnapshot.kind == "pilot")
            .order_by(ReportSnapshot.created_at.desc())
        )).scalars()
    )


def _conversion(metrics: dict, frm: str, to: str) -> float | None:
    stages = {s["stage"]: s["count"] for s in metrics["voronka"]["stages"]}
    base = stages.get(frm) or 0
    return round(100 * stages.get(to, 0) / base, 1) if base else None


def evaluate(baseline: dict, current: dict) -> list[dict]:
    """Reja maqsadlari bo'yicha holat (toza funksiya)."""
    out = []
    b_lat = baseline["saralash_vaqti"]["mediana_soat"]
    c_lat = current["saralash_vaqti"]["mediana_soat"]
    if b_lat and c_lat is not None:
        delta = round((c_lat - b_lat) / b_lat * 100, 1)
        status = MET if delta <= -30 else NOT_MET
    else:
        delta, status = None, UNKNOWN
    out.append({"key": "saralash_vaqti", "target": "≤ -30%", "baseline": b_lat,
                "current": c_lat, "delta_pct": delta, "status": status})

    fb = current["korxona_fikri"]["foiz"]
    out.append({"key": "korxona_fikri", "target": "≥ 80%",
                "baseline": baseline["korxona_fikri"]["foiz"], "current": fb,
                "delta_pct": None,
                "status": UNKNOWN if fb is None else (MET if fb >= 80 else NOT_MET)})

    unconsented = current["rozilik_yaxlitligi"]["roziliksiz_ochilish"]
    out.append({"key": "roziliksiz_ochilish", "target": "0",
                "baseline": baseline["rozilik_yaxlitligi"]["roziliksiz_ochilish"],
                "current": unconsented, "delta_pct": None,
                "status": MET if unconsented == 0 else NOT_MET})

    out.append({"key": "kritik_xatolar", "target": "0", "baseline": None, "current": None,
                "delta_pct": None, "status": MANUAL})

    for key, frm, to in (("suhbatga_otish", "SHARED", "INTERVIEW"),
                         ("taklifga_otish", "INTERVIEW", "OFFERED")):
        out.append({"key": key, "target": None,
                    "baseline": _conversion(baseline, frm, to),
                    "current": _conversion(current, frm, to),
                    "delta_pct": None, "status": MEASURED})
    return out


async def compare(
    db: AsyncSession, snapshot_id, *, date_from: date | None, date_to: date | None
) -> dict:
    snap = await db.get(ReportSnapshot, snapshot_id)
    if snap is None:
        raise HTTPException(status_code=404, detail="Surat topilmadi")
    current = await report_service.pilot_report(db, date_from=date_from, date_to=date_to)
    return {
        "boshlangich": {"id": str(snap.id), "label": snap.label,
                        "taken_at": snap.created_at.isoformat(), "metrics": snap.metrics},
        "joriy": current,
        "maqsadlar": evaluate(snap.metrics, current),
    }


# ── Raqamdan yozuvga (drill-down) ──────────────────────────────────────────
#
# PII CHIQMAYDI (hisobotlar qoidasi): ID, vakansiya nomi, sana va holat.
# Kim ekanini ko'rish — nomzodlar sahifasi orqali, `CANDIDATE_READ` bilan.

RECORD_METRICS = ("saralash_noma_lum", "fikr_yo_q", "roziliksiz_ochilish", "joylashish")
_LIMIT = 200


async def records(
    db: AsyncSession, metric: str, *, date_from: date | None, date_to: date | None
) -> dict:
    if metric not in RECORD_METRICS:
        raise HTTPException(status_code=422, detail=f"metric: {', '.join(RECORD_METRICS)}")
    start, end = report_service._range(date_from, date_to)
    within = report_service._within

    if metric == "saralash_noma_lum":
        shortlisted = exists(select(Application.id).where(
            Application.job_id == Job.id, Application.ai_shortlisted_at.is_not(None)))
        q = within(select(Job.id, Job.title, Job.created_at).where(~shortlisted),
                   Job.created_at, start, end)
        rows = [{"id": str(i), "label": title, "at": at.isoformat()}
                for i, title, at in (await db.execute(q.limit(_LIMIT))).all()]
    elif metric == "fikr_yo_q":
        moved = exists(select(StatusEvent.id).where(
            StatusEvent.entity_type == "application",
            StatusEvent.entity_id == Application.id,
            StatusEvent.new_status.in_([s.value for s in (
                CandidacyStatus.INTERVIEW, CandidacyStatus.OFFERED, CandidacyStatus.STARTED,
                CandidacyStatus.REJECTED, CandidacyStatus.WITHDRAWN)]),
        ))
        interest = exists(select(EmployerAccessLog.id).where(
            EmployerAccessLog.action == AccessAction.INTEREST,
            EmployerAccessLog.target_id == func.cast(Application.student_id, String),
        ))
        feedback = exists(select(EmployerFeedback.id).where(
            EmployerFeedback.application_id == Application.id))
        q = within(
            select(Application.id, Job.title, Application.shared_at)
            .join(Job, Job.id == Application.job_id)
            .where(report_service._reached(CandidacyStatus.SHARED), ~moved, ~interest, ~feedback),
            Application.shared_at, start, end,
        )
        rows = [{"id": str(i), "label": title, "at": at.isoformat() if at else None}
                for i, title, at in (await db.execute(q.limit(_LIMIT))).all()]
    elif metric == "roziliksiz_ochilish":
        from app.models.placement import ConsentRecord

        covered = exists(select(ConsentRecord.id).where(
            ConsentRecord.allowed_document_ids.op("@>")(
                func.jsonb_build_array(EmployerAccessLog.target_id))))
        q = within(
            select(EmployerAccessLog.id, EmployerAccessLog.target_id, EmployerAccessLog.created_at)
            .where(EmployerAccessLog.action == AccessAction.DOWNLOAD,
                   SUCCEEDED, ~covered),
            EmployerAccessLog.created_at, start, end,
        )
        rows = [{"id": str(i), "label": f"hujjat {target}", "at": at.isoformat()}
                for i, target, at in (await db.execute(q.limit(_LIMIT))).all()]
    else:  # joylashish
        q = within(
            select(Application.id, Job.title, Application.started_on, Application.outcome_source)
            .join(Job, Job.id == Application.job_id)
            .where(Application.candidacy_status == CandidacyStatus.STARTED),
            Application.started_on,
            start.date() if start else None, end.date() if end else None,
        )
        rows = [{"id": str(i), "label": f"{title} ({src or '—'})",
                 "at": on.isoformat() if on else None}
                for i, title, on, src in (await db.execute(q.limit(_LIMIT))).all()]
    return {"metric": metric, "limit": _LIMIT, "rows": rows}
