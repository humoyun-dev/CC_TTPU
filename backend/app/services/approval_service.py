"""Rahbar tasdig'i — koordinatorning yuqori ta'sirli amali (migratsiya 0025).

Oqim: koordinator amalni so'raydi -> `PENDING` qator + bo'lim rahbarlariga
ilova ichidagi xabar -> rahbar qaror qiladi (`decide`):
  - TASDIQ: amal SHU PAYTDA, muzlatilgan ma'lumot bilan va SO'ROVCHI nomidan
    bajariladi. Holat hodisasi va amal auditi koordinatorga yoziladi (amalni
    u tayyorlagan), rahbar qarori esa `approval.approve` auditida.
  - RAD: amal bajarilmaydi, izoh MAJBURIY — koordinator nima qilishni bilsin.

Amal xato bersa (masalan hech kimda rozilik qolmagan -> 409) istisno
YUTILMAYDI: butun tranzaksiya bekor bo'ladi va so'rov `PENDING` qoladi.
"Tasdiqlandi, lekin bajarilmadi" degan oraliq holat yo'q.

Darvoza faqat XODIM endpointlarida (`admin.review_request`, `lists.share_list`).
Talabaning o'z amali va tizim yopishlari `request_service.close` ni to'g'ridan-
to'g'ri chaqiradi va tasdiqqa tushmaydi.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import audit
from app.core.config import settings
from app.core.i18n import t
from app.core.permissions import Perm, has_perm
from app.models.approval import Approval
from app.models.enums import (
    ApprovalKind,
    ApprovalStatus,
    NotificationChannel,
    RequestStatus,
    UserRole,
)
from app.models.placement import CandidateList, EmploymentRequest
from app.models.user import User
from app.schemas.approval import ApprovalOut, ApprovalTargetOut
from app.schemas.request import RequestStaffReplyIn
from app.services import (
    candidate_list_service,
    consent_service,
    outbox_service,
    request_service,
)

_TARGET_TYPE = {
    ApprovalKind.REQUEST_CLOSURE: "employment_request",
    ApprovalKind.LIST_SHARE: "candidate_list",
}
_PENDING = ApprovalStatus.PENDING.value
# Tasdiqlangan amal so'rovchi nomidan bajariladi — unda shu vakolat bo'lishi shart.
_REQUESTER_PERM = {
    ApprovalKind.REQUEST_CLOSURE.value: Perm.REQUEST_REVIEW,
    ApprovalKind.LIST_SHARE.value: Perm.LIST_SHARE,
}


def required(kind: ApprovalKind) -> bool:
    """Shu amal turi rahbar tasdig'ini talab qiladimi (`APPROVALS_REQUIRED`)."""
    return kind.value in settings.approval_kinds


def needed(kind: ApprovalKind, actor: User) -> bool:
    """Shu xodimning amali tasdiqqa tushadimi. Qaror huquqi borning o'zi — yo'q."""
    return required(kind) and not has_perm(actor.role, Perm.CLOSURE_APPROVE)


def _is_decider(user: User) -> bool:
    return has_perm(user.role, Perm.CLOSURE_APPROVE)


def _name(user: User | None) -> str | None:
    if user is None:
        return None
    return user.full_name or user.username or user.corporate_email


async def _pending(db: AsyncSession, kind: ApprovalKind, target_id: uuid.UUID) -> Approval | None:
    return (
        await db.execute(
            select(Approval).where(
                Approval.kind == kind.value,
                Approval.target_id == target_id,
                Approval.status == _PENDING,
            )
        )
    ).scalar_one_or_none()


async def pending_map(
    db: AsyncSession, kind: ApprovalKind, target_ids: list[uuid.UUID]
) -> dict[uuid.UUID, Approval]:
    """Sahifadagi nishonlar uchun kutilayotgan so'rovlar — BITTA so'rovda (N+1 emas)."""
    if not target_ids:
        return {}
    rows = (
        await db.execute(
            select(Approval).where(
                Approval.kind == kind.value,
                Approval.status == _PENDING,
                Approval.target_id.in_(target_ids),
            )
        )
    ).scalars()
    return {a.target_id: a for a in rows}


async def _request(
    db: AsyncSession,
    kind: ApprovalKind,
    target_id: uuid.UUID,
    payload: dict[str, Any],
    actor: User,
    *,
    ip: str | None,
) -> Approval:
    """So'rov yaratadi. IDEMPOTENT: shu nishonda kutilayotgani bo'lsa — o'sha.

    Takroriy bosish (yoki ikkinchi koordinator) yangi so'rov ochmaydi va
    birinchi so'rovning muzlatilgan ma'lumoti o'zgarmaydi: boshqacha sabab
    kerak bo'lsa so'rovchi avval qaytarib oladi (`cancel`).
    """
    existing = await _pending(db, kind, target_id)
    if existing is not None:
        if existing.requested_by != actor.id:
            # Ikkinchi koordinatorning sababi jimgina yo'qolmasin: kim
            # kutayotganini aytamiz — kerak bo'lsa birinchisi qaytarib oladi.
            owner = await db.get(User, existing.requested_by)
            raise HTTPException(
                status_code=409, detail=t("approval.pending_other", name=_name(owner) or "—")
            )
        return existing
    approval = Approval(
        kind=kind.value,
        target_type=_TARGET_TYPE[kind],
        target_id=target_id,
        payload=payload,
        status=_PENDING,
        requested_by=actor.id,
    )
    try:
        # SAVEPOINT: parallel so'rov qismli UNIQUE'ga urilsa chaqiruvchining
        # tranzaksiyasi buzilmaydi (request_service.get_or_create_draft kabi).
        async with db.begin_nested():
            db.add(approval)
            await db.flush()
    except IntegrityError:
        again = await _pending(db, kind, target_id)
        if again is None:
            raise
        return again
    await db.refresh(approval, ["created_at", "updated_at"])
    audit.record(
        db, action="approval.request", actor=actor, target_type=approval.target_type,
        target_id=target_id, meta={"approval_id": str(approval.id), "kind": kind.value}, ip=ip,
    )
    heads = (
        await db.execute(
            select(User).where(User.role == UserRole.DEPARTMENT_HEAD, User.is_active.is_(True))
        )
    ).scalars()
    for head in heads:
        # PLATFORM — faqat ilova ichida (yuborilmaydi): rahbar navbatni panelda ko'radi.
        await outbox_service.enqueue(
            db,
            channel=NotificationChannel.PLATFORM,
            recipient_user_id=head.id,
            template_key="notify.approval_requested",
            dedup_key=f"approval:{approval.id}:requested:{head.id}",
            payload={"who": _name(actor) or "—", "kind": f"@approval.kind.{kind.value}"},
            language=head.language,
        )
    return approval


async def request_closure(
    db: AsyncSession,
    request: EmploymentRequest,
    payload: RequestStaffReplyIn,
    *,
    actor: User,
    ip: str | None = None,
) -> Approval:
    """Ariza yopishni so'raydi. Yopib bo'lmaydigan ariza rahbarga yetib bormaydi."""
    await request_service.validate_close(db, request, payload.closure_reason)
    frozen = {
        "reason": (payload.closure_reason or "").strip(),
        "staff_reply": payload.staff_reply,
        "internal_notes": payload.internal_notes,
    }
    return await _request(db, ApprovalKind.REQUEST_CLOSURE, request.id, frozen, actor, ip=ip)


async def request_share(
    db: AsyncSession, clist: CandidateList, *, actor: User, ip: str | None = None
) -> Approval:
    """Ro'yxatni taqdim etishni so'raydi. A'zolar tarkibi muzlatiladi."""
    members = candidate_list_service.check_shareable(clist)
    frozen = {"student_ids": sorted(str(m.student_id) for m in members)}
    return await _request(db, ApprovalKind.LIST_SHARE, clist.id, frozen, actor, ip=ip)


# ── Tasdiqlangan amalni bajarish ──────────────────────────────────────────

async def _run_closure(
    db: AsyncSession, approval: Approval, requester: User, ip: str | None
) -> dict[str, Any]:
    request = await request_service.get_or_404(db, approval.target_id)
    if request.status is RequestStatus.CLOSED:
        raise HTTPException(status_code=409, detail=t("approval.target_closed"))
    p = approval.payload
    await request_service.staff_review(
        db,
        request,
        RequestStaffReplyIn(
            status=RequestStatus.CLOSED,
            closure_reason=p["reason"],
            staff_reply=p.get("staff_reply"),
            internal_notes=p.get("internal_notes"),
        ),
        actor=requester,
    )
    return {"status": RequestStatus.CLOSED.value}


async def _run_share(
    db: AsyncSession, approval: Approval, requester: User, ip: str | None
) -> dict[str, Any]:
    clist = await candidate_list_service.get_or_404(db, approval.target_id)
    # Rahbar AYNAN so'ralgan tarkibni tasdiqlaydi: orada a'zo qo'shilgan yoki
    # olib tashlangan bo'lsa — u ko'rmagan ro'yxat korxonaga ketmasin.
    current = sorted(str(m.student_id) for m in candidate_list_service.active_members(clist))
    if current != approval.payload.get("student_ids"):
        raise HTTPException(status_code=409, detail=t("approval.list_changed"))
    # Rozilik SHU PAYTDA qayta tekshiriladi (`share` ichida, mavjud qoida).
    return await candidate_list_service.share(db, requester, clist, ip=ip)


_RUN = {
    ApprovalKind.REQUEST_CLOSURE.value: _run_closure,
    ApprovalKind.LIST_SHARE.value: _run_share,
}


async def _locked(db: AsyncSession, approval_id: uuid.UUID) -> Approval:
    """`FOR UPDATE`: ikki rahbar bir vaqtda bossa amal ikki marta bajarilmaydi."""
    approval = (
        await db.execute(select(Approval).where(Approval.id == approval_id).with_for_update())
    ).scalar_one_or_none()
    if approval is None:
        raise HTTPException(status_code=404, detail=t("approval.not_found"))
    return approval


async def decide(
    db: AsyncSession,
    approval_id: uuid.UUID,
    decider: User,
    *,
    approve: bool,
    note: str | None,
    ip: str | None = None,
) -> ApprovalOut:
    approval = await _locked(db, approval_id)
    if approval.status != _PENDING:
        raise HTTPException(status_code=409, detail=t("approval.already_decided"))
    note = (note or "").strip() or None
    if not approve and note is None:
        raise HTTPException(status_code=422, detail=t("approval.note_required"))
    requester = await db.get(User, approval.requested_by)
    if approve and (
        requester is None
        or not requester.is_active
        or not has_perm(requester.role, _REQUESTER_PERM[approval.kind])
    ):
        # Amal SO'ROVCHI nomidan bajariladi — hisobi o'chirilgan yoki vakolati
        # olingan odam nomidan korxonaga yuborish yoki yopish bo'lmaydi.
        raise HTTPException(status_code=409, detail=t("approval.requester_gone"))
    if approve:
        result = await _RUN[approval.kind](db, approval, requester, ip)
        # Yangi lug'at: JSONB ichki o'zgarishi kuzatilmaydi.
        approval.payload = {**approval.payload, "result": result}
    approval.status = (ApprovalStatus.APPROVED if approve else ApprovalStatus.REJECTED).value
    approval.decided_by = decider.id
    approval.decided_at = datetime.now(UTC)
    approval.decision_note = note
    await db.flush()
    audit.record(
        db, action="approval.approve" if approve else "approval.reject", actor=decider,
        target_type=approval.target_type, target_id=approval.target_id,
        meta={"approval_id": str(approval.id), "kind": approval.kind, "note": note}, ip=ip,
    )
    await outbox_service.enqueue(
        db,
        channel=NotificationChannel.PLATFORM,
        recipient_user_id=approval.requested_by,
        template_key="notify.approval_approved" if approve else "notify.approval_rejected",
        dedup_key=f"approval:{approval.id}:decided",
        payload={"kind": f"@approval.kind.{approval.kind}", "note": note or ""},
        language=requester.language,
    )
    return await _one(db, approval.id)


async def cancel(
    db: AsyncSession, approval_id: uuid.UUID, actor: User, *, ip: str | None = None
) -> ApprovalOut:
    """So'rovchi o'z so'rovini qaytarib oladi (faqat `PENDING`)."""
    approval = await _locked(db, approval_id)
    if approval.requested_by != actor.id:
        raise HTTPException(status_code=403, detail=t("approval.not_yours"))
    if approval.status != _PENDING:
        raise HTTPException(status_code=409, detail=t("approval.already_decided"))
    approval.status = ApprovalStatus.CANCELLED.value
    # CHECK: PENDING bo'lmagan qatorda `decided_at` majburiy.
    approval.decided_by = actor.id
    approval.decided_at = datetime.now(UTC)
    await db.flush()
    audit.record(
        db, action="approval.cancel", actor=actor, target_type=approval.target_type,
        target_id=approval.target_id, meta={"approval_id": str(approval.id), "kind": approval.kind},
        ip=ip,
    )
    return await _one(db, approval.id)


async def cancel_for_requester(db: AsyncSession, user: User, *, actor: User) -> int:
    """Hisobi o'chirilgan yoki vakolati olingan xodimning kutilayotgan
    so'rovlari bekor qilinadi — rahbar endi bajarib bo'lmaydigan so'rovni
    navbatda ko'rib o'tirmasin."""
    rows = (await db.execute(
        select(Approval).where(Approval.requested_by == user.id, Approval.status == _PENDING)
        .with_for_update()
    )).scalars().all()
    now = datetime.now(UTC)
    for a in rows:
        a.status = ApprovalStatus.CANCELLED.value
        a.decided_by = actor.id
        a.decided_at = now
        a.decision_note = t("approval.requester_gone")
        audit.record(
            db, action="approval.cancel", actor=actor, target_type=a.target_type,
            target_id=a.target_id, meta={"approval_id": str(a.id), "kind": a.kind, "auto": True},
        )
    await db.flush()
    return len(rows)


# ── O'qish ────────────────────────────────────────────────────────────────

async def _targets(db: AsyncSession, rows: list[Approval]) -> dict[uuid.UUID, ApprovalTargetOut]:
    """Nishon konteksti — tur bo'yicha bittadan so'rov (qator boshiga emas)."""
    out: dict[uuid.UUID, ApprovalTargetOut] = {}
    req_ids = [a.target_id for a in rows if a.kind == ApprovalKind.REQUEST_CLOSURE.value]
    list_ids = [a.target_id for a in rows if a.kind == ApprovalKind.LIST_SHARE.value]
    if req_ids:
        reqs = (
            await db.execute(
                select(EmploymentRequest)
                .options(selectinload(EmploymentRequest.student))
                .where(EmploymentRequest.id.in_(req_ids))
            )
        ).scalars()
        for r in reqs:
            s = r.student
            out[r.id] = ApprovalTargetOut(
                student_name=f"{s.first_name} {s.last_name}",
                student_id_number=s.student_id_number,
                request_type=r.type.value,
                request_status=r.status.value,
            )
    if list_ids:
        lists = (
            await db.execute(
                select(CandidateList)
                .options(
                    selectinload(CandidateList.company),
                    selectinload(CandidateList.job),
                    selectinload(CandidateList.members),
                )
                .where(CandidateList.id.in_(list_ids))
            )
        ).scalars()
        for cl in lists:
            members = candidate_list_service.active_members(cl)
            # ponytail: rozilik doirasi har ro'yxatda boshqa (korxona+vakansiya) —
            # ro'yxat boshiga bitta so'rov, sahifa chegarasi (limit) bilan cheklangan.
            consents = await consent_service.active_for_many(
                db, [m.student_id for m in members], company_id=cl.company_id, job_id=cl.job_id
            )
            out[cl.id] = ApprovalTargetOut(
                title=cl.title,
                company_name=cl.company.name,
                job_title=cl.job.title if cl.job else None,
                list_status=cl.status.value,
                member_count=len(members),
                consented_count=sum(m.student_id in consents for m in members),
            )
    return out


def _out(a: Approval, target: ApprovalTargetOut | None) -> ApprovalOut:
    return ApprovalOut(
        id=a.id,
        kind=a.kind,
        status=a.status,
        target_type=a.target_type,
        target_id=a.target_id,
        payload=a.payload or {},
        requested_by=a.requested_by,
        requester_name=_name(a.requester),
        decided_by=a.decided_by,
        decider_name=_name(a.decider),
        decision_note=a.decision_note,
        decided_at=a.decided_at,
        created_at=a.created_at,
        target=target,
    )


def _select():
    return select(Approval).options(
        selectinload(Approval.requester), selectinload(Approval.decider)
    ).execution_options(populate_existing=True)


async def _one(db: AsyncSession, approval_id: uuid.UUID) -> ApprovalOut:
    a = (await db.execute(_select().where(Approval.id == approval_id))).scalar_one()
    return _out(a, (await _targets(db, [a])).get(a.target_id))


async def list_for(
    db: AsyncSession,
    user: User,
    *,
    status: ApprovalStatus | None = None,
    kind: ApprovalKind | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[ApprovalOut]:
    """Rahbar hammasini ko'radi, boshqa xodim — faqat o'z so'rovlarini."""
    q = _select()
    if not _is_decider(user):
        q = q.where(Approval.requested_by == user.id)
    if status is not None:
        q = q.where(Approval.status == status.value)
    if kind is not None:
        q = q.where(Approval.kind == kind.value)
    # Kutilayotganlar — navbat (eng eskisi birinchi); qolgani — tarix (yangisi birinchi).
    order = Approval.created_at.asc() if status is ApprovalStatus.PENDING else Approval.created_at.desc()
    rows = list((await db.execute(q.order_by(order).limit(limit).offset(offset))).scalars())
    targets = await _targets(db, rows)
    return [_out(a, targets.get(a.target_id)) for a in rows]


async def summary(db: AsyncSession, user: User) -> dict[str, int]:
    """Yon ustun nishoni: rahbarga — barcha kutilayotgan, boshqaga — o'ziniki."""
    q = select(func.count()).select_from(Approval).where(Approval.status == _PENDING)
    if not _is_decider(user):
        q = q.where(Approval.requested_by == user.id)
    return {"pending": int((await db.execute(q)).scalar_one())}
