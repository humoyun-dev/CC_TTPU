"""Xodimlar bilan ishlash — ro'yxat, ish yuklamasi, hisob boshqaruvi (0025).

Vakolat endpoint qatlamida (`Perm`): ro'yxat — rahbar yoki texnik admin,
hisob boshqaruvi — FAQAT texnik admin (`USER_ADMIN`), ishni boshqa xodimga
o'tkazish — FAQAT rahbar (`STAFF_TASK_ASSIGN`, qaror R). Bu yerda — biznes
qoidalari: o'zini o'zgartirmaslik, oxirgi texnik admin, login shakli.

Hisob PAROLSIZ yaratiladi. Parolni xodimning O'ZI bir martalik havola orqali
qo'yadi (`/auth/set-password`, qaror E bilan bir xil mexanizm) — admin
parolni bilmaydi va uni chatda yubormaydi.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy import update as sql_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, tokens
from app.core.config import settings
from app.core.i18n import t
from app.core.identifiers import classify_identifier
from app.core.permissions import Perm, has_perm
from app.core.security import revoke_sessions
from app.models.application import Application
from app.models.document import StudentDocument
from app.models.enums import NotificationChannel, RequestStatus, UserLanguage, UserRole
from app.models.placement import EmploymentRequest, FollowUpTask
from app.models.user import User
from app.schemas.staff import (
    SetupLinkOut,
    StaffCreateIn,
    StaffCreateOut,
    StaffOut,
    StaffUpdateIn,
    Workload,
)
from app.services import mfa_service

# Xodim havolasi talabanikidan (`PASSWORD_SET_TTL_SECONDS`, 15 daqiqa) uzun:
# u Telegram chatida qolmaydi, admin uni xodimga qo'lda beradi va xodim
# ertasi kuni ochishi mumkin. Bir martalik — ishlatilgach o'chadi.
SETUP_TTL_SECONDS = 72 * 3600
WINDOW = timedelta(days=30)
# Navbat qoidasi (`request_service.assign_to_self` bilan bir xil): yopilgan
# ariza — tarix, qoralama — hali talabaning qo'lida.
_NOT_OPEN = (RequestStatus.CLOSED, RequestStatus.DRAFT)


def _out(user: User, load: Workload | None = None) -> StaffOut:
    return StaffOut(
        id=user.id,
        username=user.username,
        full_name=user.full_name,
        corporate_email=user.corporate_email,
        role=user.role,
        is_active=user.is_active,
        totp_enabled=user.totp_enabled_at is not None,
        last_login_at=user.last_login_at,
        created_at=user.created_at,
        workload=load or Workload(),
    )


async def workload(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, Workload]:
    """Ish yuklamasi — UCHTA guruhlangan so'rov, xodimlar soniga bog'liq emas.

    QOIDALAR:
      open_assigned — `assigned_to` = xodim, holat CLOSED/DRAFT emas.
      overdue       — ochiqlardan `due_at < hozir`.
      closed_30d    — `assigned_to` = xodim va `closed_at` oxirgi 30 kunda.
          YOPGAN odam (`status_events.actor_id`) EMAS, MAS'UL odam: hisobot
          (`report_service.staff_report`) bilan bir xil qoida. Rahbar
          tasdig'i (0025) bilan yopilganda aktyor rahbar bo'ladi va
          koordinatorning ishi unga yozilib ketardi. Qayta ochilgan ariza
          sanalmaydi — qayta ochish `closed_at` ni tozalaydi.
      documents_reviewed_30d — `student_documents.verified_by` = xodim,
          `reviewed_at` oxirgi 30 kunda (qaror qanday bo'lmasin).
      outcomes_30d  — `applications.outcome_recorded_by` = xodim,
          `outcome_recorded_at` oxirgi 30 kunda.
    """
    if not ids:
        return {}
    now = datetime.now(UTC)
    since = now - WINDOW
    out = {i: Workload() for i in ids}

    is_open = EmploymentRequest.status.notin_(_NOT_OPEN)
    for r in await db.execute(
        select(
            EmploymentRequest.assigned_to,
            func.count().filter(is_open),
            func.count().filter(and_(is_open, EmploymentRequest.due_at < now)),
            func.count().filter(
                and_(EmploymentRequest.status == RequestStatus.CLOSED,
                     EmploymentRequest.closed_at >= since)
            ),
        )
        .where(EmploymentRequest.assigned_to.in_(ids))
        .group_by(EmploymentRequest.assigned_to)
    ):
        w = out[r[0]]
        w.open_assigned, w.overdue, w.closed_30d = r[1], r[2], r[3]

    for r in await db.execute(
        select(StudentDocument.verified_by, func.count())
        .where(StudentDocument.verified_by.in_(ids), StudentDocument.reviewed_at >= since)
        .group_by(StudentDocument.verified_by)
    ):
        out[r[0]].documents_reviewed_30d = r[1]

    for r in await db.execute(
        select(Application.outcome_recorded_by, func.count())
        .where(Application.outcome_recorded_by.in_(ids), Application.outcome_recorded_at >= since)
        .group_by(Application.outcome_recorded_by)
    ):
        out[r[0]].outcomes_30d = r[1]
    return out


async def list_staff(
    db: AsyncSession, *, role: UserRole | None = None, active: bool | None = None,
    q: str | None = None,
) -> list[StaffOut]:
    # ponytail: sahifalash yo'q — bo'lim xodimlari o'nlab, minglab emas.
    stmt = select(User).where(User.role != UserRole.STUDENT)
    if role is not None:
        stmt = stmt.where(User.role == role)
    if active is not None:
        stmt = stmt.where(User.is_active.is_(active))
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(
            User.full_name.ilike(pattern), User.username.ilike(pattern),
            User.corporate_email.ilike(pattern),
        ))
    stmt = stmt.order_by(User.is_active.desc(), User.full_name.nulls_last(), User.username)
    users = list((await db.execute(stmt)).scalars())
    loads = await workload(db, [u.id for u in users])
    return [_out(u, loads[u.id]) for u in users]


async def one(db: AsyncSession, user: User) -> StaffOut:
    return _out(user, (await workload(db, [user.id]))[user.id])


async def get_or_404(db: AsyncSession, user_id: uuid.UUID) -> User:
    """Faqat XODIM. Talaba bu yerda boshqarilmaydi — 404 (mavjudligi oshkor emas)."""
    user = (
        await db.execute(select(User).where(User.id == user_id, User.role != UserRole.STUDENT))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail=t("staff.not_found"))
    return user


# ── Tekshiruvlar ────────────────────────────────────────────────────────────

def _username(raw: str) -> str:
    # Login qoidasi kirish bilan BIR XIL (`classify_identifier`): boshqacha
    # qoida bilan yaratilgan login bilan xodim tizimga kira olmasdi.
    kind = classify_identifier(raw)
    if kind is None or kind[0] != "username":
        raise HTTPException(status_code=422, detail=t("staff.username_invalid"))
    return kind[1]


def _email(raw: str | None) -> str | None:
    if not raw:
        return None
    kind = classify_identifier(raw)
    if kind is None or kind[0] != "email":
        raise HTTPException(
            status_code=422,
            detail=t("staff.email_invalid", domain=settings.ALLOWED_EMAIL_DOMAIN),
        )
    return kind[1]


async def _ensure_free(
    db: AsyncSession, *, username: str | None = None, email: str | None = None,
    exclude: uuid.UUID | None = None,
) -> None:
    for column, value, key in (
        (User.username, username, "staff.username_taken"),
        (User.corporate_email, email, "staff.email_taken"),
    ):
        if value is None:
            continue
        stmt = select(User.id).where(column == value)
        if exclude is not None:
            stmt = stmt.where(User.id != exclude)
        if (await db.execute(stmt)).first() is not None:
            raise HTTPException(status_code=409, detail=t(key))


async def _flush(db: AsyncSession, key: str) -> None:
    # Oldindan tekshiruv bilan flush orasidagi poyga — UNIQUE baribir ushlaydi.
    try:
        await db.flush()
    except IntegrityError:
        raise HTTPException(status_code=409, detail=t(key)) from None


# ── Hisob boshqaruvi (USER_ADMIN) ───────────────────────────────────────────

async def _alert_heads(db: AsyncSession, target: User, actor: User, action: str) -> None:
    """Rahbar hisobiga tegadigan amal — BARCHA faol rahbarlarga ogohlantirish.

    Texnik admin rahbar parolini va 2FA sini tiklab, uning nomidan tasdiq
    bera olardi va buni hech kim bilmasdi (xavfsizlik ko'rigi, 2026-10-05).
    Faqat rahbar hisobi (yoki rahbar roli berilgan/olingan hisob) uchun.
    """
    if target.role is not UserRole.DEPARTMENT_HEAD and action not in ("staff.update",):
        return
    from app.services import outbox_service

    heads = (await db.execute(
        select(User).where(User.role == UserRole.DEPARTMENT_HEAD, User.is_active.is_(True))
    )).scalars().all()
    recipients = {h.id: h for h in heads}
    recipients.setdefault(target.id, target)
    stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S%f")
    for user in recipients.values():
        await outbox_service.enqueue(
            db,
            channel=NotificationChannel.PLATFORM,
            recipient_user_id=user.id,
            template_key="notify.staff_security_alert",
            dedup_key=f"staffalert:{action}:{target.id}:{user.id}:{stamp}",
            payload={
                "what": f"@audit.{action}",
                "target": target.full_name or target.username or "—",
                "actor": actor.full_name or actor.username or "—",
            },
            language=user.language,
        )

async def setup_link(user: User) -> SetupLinkOut:
    """Bir martalik parol o'rnatish havolasi — ADMIN ilovasiga (`/admin/#/...`).

    Talaba havolasi (`auth._password_set_link`) portalga olib boradi; xodim
    esa admin ilovasiga kiradi va parolni o'rnatgach shu yerdan kiradi.
    Havola/token JURNALGA YOZILMAYDI — kimning qo'liga tushsa, o'sha kiradi.
    """
    token = await tokens.issue(
        tokens.PURPOSE_PASSWORD_SET, str(user.id), ttl_seconds=SETUP_TTL_SECONDS
    )
    return SetupLinkOut(
        setup_link=f"{settings.PUBLIC_BASE_URL.rstrip('/')}/admin/#/set-password?token={token}",
        expires_at=datetime.now(UTC) + timedelta(seconds=SETUP_TTL_SECONDS),
    )


async def create(
    db: AsyncSession, payload: StaffCreateIn, *, actor: User, ip: str | None = None
) -> StaffCreateOut:
    username = _username(payload.username)
    email = _email(payload.corporate_email)
    await _ensure_free(db, username=username, email=email)
    user = User(
        username=username, full_name=payload.full_name, corporate_email=email,
        role=UserRole(payload.role), language=UserLanguage.UZ,
        # Pochtani admin kiritdi — xodim uni qayta tasdiqlamaydi.
        email_verified=True,
    )
    db.add(user)
    await _flush(db, "staff.username_taken")
    await db.refresh(user)
    audit.record(
        db, action="staff.create", actor=actor, target_type="user", target_id=user.id,
        meta={"role": user.role.value}, ip=ip,
    )
    await _alert_heads(db, user, actor, "staff.create")
    link = await setup_link(user)
    return StaffCreateOut(user=_out(user), **link.model_dump())


async def update(
    db: AsyncSession, target: User, payload: StaffUpdateIn, *, actor: User,
    ip: str | None = None,
) -> User:
    sent = payload.model_fields_set
    new_role = UserRole(payload.role) if payload.role is not None else target.role
    new_active = target.is_active if payload.is_active is None else payload.is_active
    role_changed = new_role is not target.role
    deactivated = target.is_active and not new_active

    # O'zini o'zi qulflab qo'ymasin: rolini tushirgan yoki hisobini o'chirgan
    # admin qaytarib ololmaydi.
    if target.id == actor.id and (role_changed or deactivated):
        raise HTTPException(status_code=409, detail=t("staff.self_change"))
    # Oxirgi faol texnik admin ketsa, hisoblarni boshqaradigan odam qolmaydi.
    # HTTP orqali hozir yetib bo'lmaydi (yuqoridagi qoida), lekin matritsa
    # kengaysa ham himoya turishi kerak.
    if target.role is UserRole.SUPER_ADMIN and target.is_active and (role_changed or deactivated):
        # BARCHA faol texnik adminlar QULF ostida (id tartibida): ikki admin bir
        # vaqtda bir-birini o'chirsa, ikkinchisi birinchisining natijasini
        # kutadi va qayta sanaydi — nol admin holati yuz bermaydi.
        admins = (await db.execute(
            select(User.id)
            .where(User.role == UserRole.SUPER_ADMIN, User.is_active.is_(True))
            .order_by(User.id)
            .with_for_update()
        )).scalars().all()
        others = [i for i in admins if i != target.id]
        if not others:
            raise HTTPException(status_code=409, detail=t("staff.last_admin"))

    changed: list[str] = []
    if payload.full_name is not None and payload.full_name != target.full_name:
        target.full_name = payload.full_name
        changed.append("full_name")
    if "corporate_email" in sent:
        email = _email(payload.corporate_email)
        if email != target.corporate_email:
            await _ensure_free(db, email=email, exclude=target.id)
            target.corporate_email = email
            changed.append("corporate_email")
    if role_changed:
        target.role = new_role
        changed.append("role")
    if new_active != target.is_active:
        target.is_active = new_active
        changed.append("is_active")
    # Eski JWT eski rolni olib yuradi — rol o'zgarsa yoki hisob o'chsa,
    # barcha sessiyalar darhol tugaydi; kutilayotgan tasdiq so'rovlari bekor
    # (ular so'rovchi nomidan bajarilardi).
    was_head = target.role is UserRole.DEPARTMENT_HEAD
    if role_changed or deactivated:
        revoke_sessions(target)
        from app.services import approval_service

        await approval_service.cancel_for_requester(db, target, actor=actor)
    if deactivated or (role_changed and not has_perm(new_role, Perm.REQUEST_REVIEW)):
        await _release_work(db, target, actor=actor, ip=ip)
    await _flush(db, "staff.email_taken")
    if changed:
        audit.record(
            db, action="staff.update", actor=actor, target_type="user", target_id=target.id,
            meta={"fields": changed, "role": target.role.value, "is_active": target.is_active},
            ip=ip,
        )
    if (role_changed or deactivated) and (was_head or target.role is UserRole.DEPARTMENT_HEAD):
        await _alert_heads(db, target, actor, "staff.update")
    return target


async def reset_password(
    db: AsyncSession, target: User, *, actor: User, ip: str | None = None
) -> SetupLinkOut:
    """Yangi havola. Eski parol havola ishlatilguncha ishlayveradi —
    hisob o'g'irlangan bo'lsa, admin sessiyalarni ham tugatadi (`logout`)."""
    if not target.is_active:
        # `/auth/set-password` faol bo'lmagan hisobga 404 beradi — havola befoyda.
        raise HTTPException(status_code=409, detail=t("staff.inactive"))
    audit.record(
        db, action="staff.reset_password", actor=actor, target_type="user",
        target_id=target.id, ip=ip,
    )
    await _alert_heads(db, target, actor, "staff.reset_password")
    return await setup_link(target)


async def reset_2fa(
    db: AsyncSession, target: User, *, actor: User, ip: str | None = None
) -> User:
    """Telefonini yo'qotgan xodim: 2FA o'chadi, keyingi kirishda qayta sozlaydi."""
    mfa_service.reset(target)  # maydonlarni tozalaydi + sessiyalarni bekor qiladi
    audit.record(
        db, action="staff.reset_2fa", actor=actor, target_type="user",
        target_id=target.id, ip=ip,
    )
    await _alert_heads(db, target, actor, "staff.reset_2fa")
    await db.flush()
    return target


async def logout(
    db: AsyncSession, target: User, *, actor: User, ip: str | None = None
) -> User:
    revoke_sessions(target)
    audit.record(
        db, action="staff.logout", actor=actor, target_type="user", target_id=target.id, ip=ip,
    )
    await db.flush()
    return target


# ── Ishni o'tkazish (STAFF_TASK_ASSIGN, qaror R) ───────────────────────────

def _open_tasks_of(user_id: uuid.UUID):
    """Xodimga o'tgan, hali yopilmagan kuzatuv vazifalari (`staff_queue` qoidasi)."""
    return (
        FollowUpTask.assigned_to == user_id,
        FollowUpTask.flagged_for_staff.is_(True),
        FollowUpTask.stopped_at.is_(None),
    )


async def _release_work(
    db: AsyncSession, user: User, *, actor: User, ip: str | None = None
) -> None:
    """Hisobi o'chgan yoki ariza ko'rish vakolatini yo'qotgan xodimning OCHIQ
    ishi egasiz navbatga qaytadi.

    Busiz uning arizalari hech kimning navbatida ko'rinmasdi: "meniki" ni u
    ocholmaydi, "egasiz" blokiga esa `assigned_to` to'la bo'lgani uchun
    tushmasdi. Yopilgan ariza tegilmaydi — u tarix va hisobotdagi kredit.
    Vazifaning `escalated_at` i tozalanadi: kechikkan bo'lsa endi RAHBARLARGA
    eskalatsiya qilinadi (avvalgi xabar ketgan odam endi yo'q).
    """
    requests = list((await db.execute(
        sql_update(EmploymentRequest)
        .where(EmploymentRequest.assigned_to == user.id, EmploymentRequest.status.notin_(_NOT_OPEN))
        .values(assigned_to=None)
        .returning(EmploymentRequest.id)
        .execution_options(synchronize_session=False)
    )).scalars())
    tasks = list((await db.execute(
        sql_update(FollowUpTask)
        .where(*_open_tasks_of(user.id))
        .values(assigned_to=None, escalated_at=None)
        .returning(FollowUpTask.id)
        .execution_options(synchronize_session=False)
    )).scalars())
    if requests or tasks:
        audit.record(
            db, action="staff.unassign", actor=actor, target_type="user", target_id=user.id,
            meta={
                "request_ids": [str(i) for i in requests],
                "followup_task_ids": [str(i) for i in tasks],
            },
            ip=ip,
        )


async def reassign(
    db: AsyncSession, source: User, to_user_id: uuid.UUID, *, actor: User,
    ip: str | None = None,
) -> int:
    """`source` ning barcha OCHIQ arizalari `to_user_id` ga (ta'til, ketish).

    Qabul qiluvchi qoidasi bitta arizani biriktirish bilan bir xil
    (`admin.assign_request`): faol va `REQUEST_REVIEW` bor — aks holda ish
    ko'ra olmaydigan odamga tushib, jimgina yo'qoladi. Yopilgan va qoralama
    arizalar o'tkazilmaydi: ular tarix / talabaning qo'lida.
    """
    target = (
        await db.execute(select(User).where(User.id == to_user_id))
    ).scalar_one_or_none()
    if target is None or not target.is_active:
        raise HTTPException(status_code=404, detail=t("staff.not_found"))
    if target.id == source.id:
        raise HTTPException(status_code=422, detail=t("staff.same_user"))
    if not has_perm(target.role, Perm.REQUEST_REVIEW):
        raise HTTPException(status_code=422, detail=t("staff.cannot_review"))
    moved = list((await db.execute(
        sql_update(EmploymentRequest)
        .where(EmploymentRequest.assigned_to == source.id, EmploymentRequest.status.notin_(_NOT_OPEN))
        .values(assigned_to=target.id)
        .returning(EmploymentRequest.id)
        .execution_options(synchronize_session=False)
    )).scalars())
    # Kuzatuv vazifalari ham (reja §11): ular ham shu xodimning navbatida —
    # qolib ketsa ta'tildagi odamga eskalatsiya qilinardi.
    tasks = list((await db.execute(
        sql_update(FollowUpTask)
        .where(*_open_tasks_of(source.id))
        .values(assigned_to=target.id)
        .returning(FollowUpTask.id)
        .execution_options(synchronize_session=False)
    )).scalars())
    # Bitta yig'ma yozuv: kimdan, kimga, qaysi arizalar va vazifalar.
    audit.record(
        db, action="staff.reassign", actor=actor, target_type="user", target_id=source.id,
        meta={
            "to": str(target.id), "moved": len(moved), "request_ids": [str(i) for i in moved],
            "followup_task_ids": [str(i) for i in tasks],
        },
        ip=ip,
    )
    # Javobdagi son — ARIZALAR (UI: "{n} ta ariza o'tkazildi"); vazifalar auditda.
    return len(moved)
