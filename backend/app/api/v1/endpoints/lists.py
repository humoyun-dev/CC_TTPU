"""Nomzodlar ro'yxatlari — FAQAT xodim tomoni (reja §8).

Ruxsatlar ikkiga bo'lingan va bu ataylab:
  - `LIST_MANAGE` — ro'yxat tuzish, a'zo qo'shish/olib tashlash, rozilik so'rash;
  - `LIST_SHARE`  — korxonaga TAQDIM ETISH.

Taqdim etish qaytarib bo'lmaydigan tashqi amal (korxona ma'lumotni ko'radi),
shuning uchun u alohida ruxsat ostida. Hozir ikkalasi ham officer'da, lekin
matritsa o'zgarsa kod o'zgarmaydi.

Bu yerda AVTOMATIK taqdim etish YO'Q: `share` faqat HTTP chaqiruvi bilan
ishlaydi, hech qanday AI yoki fon vazifasi uni chaqirmaydi (reja §8 qabul
mezoni: "xodim tasdiqlamasdan AI avtomatik yubormaydi").
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import ClientIP
from app.core.config import settings
from app.core.database import get_db
from app.core.pagination import Paginate
from app.core.permissions import Perm, require_perm
from app.models.enums import ApprovalKind, ListStatus
from app.models.company import EmployerAccessLink
from app.models.placement import CandidateList
from app.models.user import User
from app.schemas.employer import (
    AccessLogOut,
    LinkIssuedOut,
    LinkIssueIn,
    LinkOut,
)
from app.schemas.candidate_list import (
    CandidateListIn,
    CandidateListOut,
    ConsentRequestResult,
    ListCloseIn,
    MemberIn,
    MemberOut,
    MemberRemoveIn,
    ShareResult,
)
from app.services import (
    approval_service,
    candidate_list_service,
    consent_service,
    employer_link_service,
)

# Yo'l BITTA joyda: `url_path` va `url` ajralib ketmasligi uchun.
_EMPLOYER_PATH = "/api/v1/employer/{token}"

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
ListManager = Annotated[User, Depends(require_perm(Perm.LIST_MANAGE))]
ListSharer = Annotated[User, Depends(require_perm(Perm.LIST_SHARE))]


async def _out(
    db: AsyncSession, clist: CandidateList, pending: dict | None = None
) -> CandidateListOut:
    """Xodim ko'rinishi. Rozilik holati HAR SAFAR qaytadan o'qiladi.

    Nomzodlik `CONSENTED` bo'lib rozilik bekor qilingan holat — xodim ko'rishi
    kerak bo'lgan nomuvofiqlik, shuning uchun `has_active_consent` a'zolik
    holatidan MUSTAQIL hisoblanadi.

    `pending` — sahifa uchun oldindan olingan kutilayotgan taqdim etish
    so'rovlari (0025); berilmasa shu ro'yxat uchun o'qiladi.
    """
    if pending is None:
        pending = await approval_service.pending_map(db, ApprovalKind.LIST_SHARE, [clist.id])
    members = clist.members
    consents = await consent_service.active_for_many(
        db, [m.student_id for m in members],
        company_id=clist.company_id, job_id=clist.job_id,
    )
    from app.services.workbench_service import awaiting_employer_ids

    awaiting = await awaiting_employer_ids(db, [m.candidacy_id for m in members if m.candidacy_id])
    return CandidateListOut(
        id=clist.id,
        company_id=clist.company_id,
        company_name=clist.company.name,
        job_id=clist.job_id,
        job_title=clist.job.title if clist.job else None,
        title=clist.title,
        status=clist.status,
        owner_id=clist.owner_id,
        shared_at=clist.shared_at,
        closed_at=clist.closed_at,
        closure_reason=clist.closure_reason,
        internal_notes=clist.internal_notes,
        members=[
            MemberOut(
                id=m.id,
                student_id=m.student_id,
                full_name=f"{m.student.first_name} {m.student.last_name}",
                student_id_number=m.student.student_id_number,
                course_year=m.student.course_year,
                candidacy_id=m.candidacy_id,
                candidacy_status=m.candidacy.candidacy_status if m.candidacy else None,
                has_active_consent=m.student_id in consents,
                awaiting_employer=m.candidacy_id in awaiting,
                removed_at=m.removed_at,
                removal_reason=m.removal_reason,
            )
            for m in members
        ],
        created_at=clist.created_at,
        updated_at=clist.updated_at,
        pending_approval=pending.get(clist.id),
    )


@router.get("", response_model=list[CandidateListOut])
async def list_candidate_lists(
    officer: ListManager,
    db: DB,
    pg: Paginate,
    company_id: Annotated[uuid.UUID | None, Query()] = None,
    list_status: Annotated[ListStatus | None, Query(alias="status")] = None,
    mine: Annotated[bool, Query(description="faqat menga tegishli")] = False,
) -> list[CandidateListOut]:
    rows = await candidate_list_service.list_lists(
        db,
        company_id=company_id,
        status=list_status,
        owner_id=officer.id if mine else None,
        limit=pg.limit,
        offset=pg.offset,
    )
    pending = await approval_service.pending_map(db, ApprovalKind.LIST_SHARE, [r.id for r in rows])
    return [await _out(db, r, pending) for r in rows]


@router.post("", response_model=CandidateListOut, status_code=status.HTTP_201_CREATED)
async def create_list(
    payload: CandidateListIn, officer: ListManager, db: DB
) -> CandidateListOut:
    clist = await candidate_list_service.create(
        db,
        officer,
        company_id=payload.company_id,
        title=payload.title,
        job_id=payload.job_id,
        internal_notes=payload.internal_notes,
    )
    return await _out(db, clist)


@router.get("/{list_id}", response_model=CandidateListOut)
async def get_list(list_id: uuid.UUID, officer: ListManager, db: DB) -> CandidateListOut:
    return await _out(db, await candidate_list_service.get_or_404(db, list_id))


@router.post(
    "/{list_id}/members",
    response_model=CandidateListOut,
    status_code=status.HTTP_201_CREATED,
)
async def add_member(
    list_id: uuid.UUID, payload: MemberIn, officer: ListManager, db: DB, ip: ClientIP
) -> CandidateListOut:
    """A'zo qo'shadi. Talabaga HECH QANDAY xabar ketmaydi (ichki tayyorlash).

    Javob — YANGILANGAN ro'yxat, bitta a'zo emas: yangi qo'shilgan qatorda
    `member.student` munosabati YUKLANMAGAN bo'ladi va uni o'qish async
    sessiyada `MissingGreenlet` beradi. Ro'yxatni qaytadan o'qish bu tuzoqni
    butunlay yo'q qiladi va UI'ga ham to'liq holat kerak.
    """
    clist = await candidate_list_service.get_or_404(db, list_id)
    await candidate_list_service.add_member(db, officer, clist, payload.student_id, ip=ip)
    return await _out(db, await candidate_list_service.get_or_404(db, list_id))


@router.post("/{list_id}/members/{member_id}/remove", response_model=CandidateListOut)
async def remove_member(
    list_id: uuid.UUID,
    member_id: uuid.UUID,
    payload: MemberRemoveIn,
    officer: ListManager,
    db: DB,
    ip: ClientIP,
) -> CandidateListOut:
    """O'CHIRISH EMAS — `removed_at` (tarix saqlanadi, reja §8).

    Shuning uchun `DELETE` metodi ham ishlatilmadi: u "yo'q bo'ldi" degan
    noto'g'ri model beradi.
    """
    clist = await candidate_list_service.get_or_404(db, list_id)
    await candidate_list_service.remove_member(
        db, officer, clist, member_id, reason=payload.reason, ip=ip
    )
    return await _out(db, await candidate_list_service.get_or_404(db, list_id))


@router.post("/{list_id}/request-consent", response_model=ConsentRequestResult)
async def request_consent(
    list_id: uuid.UUID, officer: ListManager, db: DB, ip: ClientIP
) -> ConsentRequestResult:
    """Rozilik so'raydi: INTERNAL -> INVITED + talabaga BIRINCHI xabar."""
    clist = await candidate_list_service.get_or_404(db, list_id)
    return ConsentRequestResult(
        **await candidate_list_service.request_consent(db, officer, clist, ip=ip)
    )


# `exclude_none`: tasdiqsiz javob avvalgi shaklda qoladi ({shared, blocked}).
@router.post("/{list_id}/share", response_model=ShareResult, response_model_exclude_none=True)
async def share_list(
    list_id: uuid.UUID, officer: ListSharer, db: DB, ip: ClientIP
) -> ShareResult:
    """Korxonaga taqdim etadi — rozilik SERVERDA qayta tekshiriladi.

    Rahbar tasdig'i kerak bo'lsa (0025) taqdim etilMAYDI: so'rov yaratiladi,
    javob `shared=0` + `pending_approval`. Tasdiqlanganda rozilik o'sha
    paytda qayta tekshiriladi.
    """
    clist = await candidate_list_service.get_or_404(db, list_id)
    if approval_service.needed(ApprovalKind.LIST_SHARE, officer):
        approval = await approval_service.request_share(db, clist, actor=officer, ip=ip)
        return ShareResult(shared=0, blocked=[], pending_approval=approval)
    result = await candidate_list_service.share(db, officer, clist, ip=ip)
    return ShareResult(shared=result["shared"], blocked=result["blocked"])


@router.post("/{list_id}/close", response_model=CandidateListOut)
async def close_list(
    list_id: uuid.UUID,
    payload: ListCloseIn,
    officer: ListManager,
    db: DB,
    ip: ClientIP,
) -> CandidateListOut:
    clist = await candidate_list_service.get_or_404(db, list_id)
    await candidate_list_service.close(db, officer, clist, reason=payload.reason, ip=ip)
    return await _out(db, await candidate_list_service.get_or_404(db, list_id))


# ── Korxona havolalari (reja §10) ─────────────────────────────────────────
#
# Havola berish — TAQDIM ETISH amali bilan bir xil darajadagi qaror (korxona
# ma'lumotni ko'radi), shuning uchun `LIST_SHARE` ruxsati ostida, `LIST_MANAGE`
# emas.

@router.post(
    "/{list_id}/links", response_model=LinkIssuedOut, status_code=status.HTTP_201_CREATED
)
async def issue_link(
    list_id: uuid.UUID,
    payload: LinkIssueIn,
    officer: ListSharer,
    db: DB,
    ip: ClientIP,
) -> LinkIssuedOut:
    """Havola yaratadi. XOM TOKEN FAQAT SHU JAVOBDA, bir marta.

    Token bazada xesh ko'rinishida saqlanadi va auditga xom yozilmaydi
    (reja §10). Ya'ni javob yo'qolsa tokenni qayta ko'rsatib bo'lmaydi —
    rotatsiya qilinadi.
    """
    clist = await candidate_list_service.get_or_404(db, list_id)
    link, raw = await employer_link_service.issue(
        db, officer, clist, ttl_days=payload.ttl_days, ip=ip
    )
    return LinkIssuedOut(
        link=LinkOut.model_validate(link),
        token=raw,
        url_path=_EMPLOYER_PATH.format(token=raw),
        url=f"{settings.PUBLIC_BASE_URL.rstrip('/')}{_EMPLOYER_PATH.format(token=raw)}",
    )


@router.get("/{list_id}/links", response_model=list[LinkOut])
async def list_employer_links(
    list_id: uuid.UUID, officer: ListManager, db: DB
) -> list[LinkOut]:
    """Havolalar tarixi. Xom token BU YERDA YO'Q — faqat prefiks."""
    await candidate_list_service.get_or_404(db, list_id)
    return list(await employer_link_service.list_links(db, list_id))


@router.post("/links/{link_id}/revoke", response_model=LinkOut)
async def revoke_link(
    link_id: uuid.UUID, officer: ListSharer, db: DB, ip: ClientIP
) -> LinkOut:
    link = await db.get(EmployerAccessLink, link_id)
    if link is None:
        raise HTTPException(status_code=404, detail="Havola topilmadi")
    return await employer_link_service.revoke(db, officer, link, ip=ip)


@router.post("/links/{link_id}/rotate", response_model=LinkIssuedOut)
async def rotate_link(
    link_id: uuid.UUID,
    payload: LinkIssueIn,
    officer: ListSharer,
    db: DB,
    ip: ClientIP,
) -> LinkIssuedOut:
    """Eskisini bekor qilib yangisini beradi — korxona ishlashni davom ettiradi."""
    link = await db.get(EmployerAccessLink, link_id)
    if link is None:
        raise HTTPException(status_code=404, detail="Havola topilmadi")
    new_link, raw = await employer_link_service.rotate(
        db, officer, link, ttl_days=payload.ttl_days, ip=ip
    )
    return LinkIssuedOut(
        link=LinkOut.model_validate(new_link),
        token=raw,
        url_path=_EMPLOYER_PATH.format(token=raw),
        url=f"{settings.PUBLIC_BASE_URL.rstrip('/')}{_EMPLOYER_PATH.format(token=raw)}",
    )


@router.get("/links/{link_id}/logs", response_model=list[AccessLogOut])
async def link_logs(
    link_id: uuid.UUID, officer: ListManager, db: DB
) -> list[AccessLogOut]:
    """Kirish jurnali — bloklangan urinishlar HAM ko'rinadi.

    DIQQAT: bu hodisalar havola OCHILGANINI bildiradi, aniq HR shaxsining
    ko'rganini TASDIQLAMAYDI (reja §10). Hisobotda shunday talqin qilinmasin.
    """
    return list(await employer_link_service.logs_for(db, link_id))


@router.get("/students/{student_id}/active-processes")
async def other_active_processes(
    student_id: uuid.UUID,
    officer: ListManager,
    db: DB,
    exclude_list_id: Annotated[uuid.UUID | None, Query()] = None,
) -> list[dict]:
    """Talabaning BOSHQA korxonalardagi faol jarayonlari (reja §8).

    Bir talabani bir vaqtda besh korxonaga taqdim etish ham talabani, ham
    markazni noqulay holatga solardi — xodim buni qo'shishdan oldin ko'radi.
    """
    return await candidate_list_service.other_active_processes(
        db, student_id, exclude_list_id=exclude_list_id
    )
