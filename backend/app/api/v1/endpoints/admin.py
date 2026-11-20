"""Mas'ul xodim (Placement Officer) paneli — vakansiya CRUD, Kanban, shortlist,
hujjat audit (Human-in-the-Loop).

RBAC `app/core/permissions.py` dagi matritsadan keladi. 0005 dan boshlab TEXNIK
administrator (`SUPER_ADMIN`) biznes amallarini BAJARA OLMAYDI — reja §5 shuni
talab qiladi. Xodim amallari `PLACEMENT_OFFICER` ga, audit o'qish esa rahbar va
texnik adminga tegishli.
"""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core import academic, audit
from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.academic import TZ
from app.core.i18n import request_language_or, t
from app.core.pagination import Paginate
from app.core.permissions import Perm, has_perm, require_any_perm, require_perm
from app.models.audit import AuditLog
from app.models.enums import (
    ApprovalKind,
    CEFRLevel,
    EmploymentStatus,
    JobStatus,
    RequestStatus,
    RequestType,
    Visibility,
)
from app.models.job import Job
from app.models.placement import FollowUpTask
from app.models.student import Student
from app.models.user import User
from app.schemas.alumni import AlumniProfileIn, AlumniProfileOut
from app.schemas.assessment import AssessmentIn, DecisionEventOut, ExplanationOut
from app.schemas.audit import AuditRow
from app.schemas.registration import AnswerIn, OpenRegistrationRow, RegistrationState
from app.schemas.student_admin import StaffStudentProfile
from app.schemas.hiring import FeedbackOut, InterviewIn, InterviewOut, InterviewUpdate
from app.schemas.document import DocumentOut, DocumentReviewIn, ReviewQueueRow, SourceVerifyIn
from app.schemas.followup import FollowUpOut, ResolveIn, StaffTaskOut
from app.schemas.request import (
    RequestAssignIn,
    RequestDocOut,
    RequestStaffOut,
    RequestStaffReplyIn,
)
from app.schemas.job import (
    ShortlistStatus,
    CandidacyOut,
    CandidateRow,
    JobCreate,
    JobStaffOut,
    JobUpdate,
    OutcomeIn,
    ShortlistResult,
    StudentSearchRow,
)
from app.services import (
    alumni_service,
    approval_service,
    assessment_service,
    registration_service,
    hiring_service,
    candidacy_service,
    job_channel_service,
    document_service,
    followup_service,
    job_service,
    request_service,
    student_service,
)
from app.workers.celery_app import celery_app
from app.workers.shortlisting_tasks import run_shortlist, shortlist_job

# RBAC: har handler'da ruxsat param dep bor -> router-darajasidagi takroriy
# tekshiruv olib tashlangan (JWT 2 marta dekod qilinardi).
router = APIRouter()

JobWriter = Annotated[User, Depends(require_perm(Perm.JOB_WRITE))]
CandidateReader = Annotated[User, Depends(require_perm(Perm.CANDIDATE_READ))]
Shortlister = Annotated[User, Depends(require_perm(Perm.SHORTLIST_RUN))]
DocReviewer = Annotated[User, Depends(require_perm(Perm.DOCUMENT_REVIEW))]
RequestReviewer = Annotated[User, Depends(require_perm(Perm.REQUEST_REVIEW))]
# Navbatni O'QISH — ko'rib chiquvchi YOKI tayinlovchi. Rahbarda `REQUEST_REVIEW`
# yo'q (qaror R: arizani o'ziga olish officer ishi), lekin `STAFF_TASK_ASSIGN`
# bor. Faqat `REQUEST_REVIEW` bilan qo'riqlansa rahbar navbatni ko'rmay qolardi
# va tayinlash endpointiga ariza ID'sini QAYDAN OLISHINI bilmasdi.
RequestQueueReader = Annotated[
    User, Depends(require_any_perm(Perm.REQUEST_REVIEW, Perm.STAFF_TASK_ASSIGN))
]
TaskAssigner = Annotated[User, Depends(require_perm(Perm.STAFF_TASK_ASSIGN))]
AuditReader = Annotated[User, Depends(require_perm(Perm.AUDIT_READ))]
OutcomeRecorder = Annotated[User, Depends(require_perm(Perm.CANDIDACY_OUTCOME))]
ProfileVerifier = Annotated[User, Depends(require_perm(Perm.PROFILE_VERIFY))]
StudentEditor = Annotated[User, Depends(require_perm(Perm.STUDENT_EDIT))]
StudentMessenger = Annotated[User, Depends(require_perm(Perm.STUDENT_MESSAGE))]
DB = Annotated[AsyncSession, Depends(get_db)]


@router.get("/jobs", response_model=list[JobStaffOut])
async def list_jobs(
    officer: CandidateReader,
    db: DB,
    pg: Paginate,
    status: Annotated[JobStatus | None, Query()] = None,
    visibility: Annotated[Visibility | None, Query()] = None,
    company_id: Annotated[uuid.UUID | None, Query()] = None,
) -> list[JobStaffOut]:
    """Xodim vakansiya ro'yxati — barcha holat va ko'rinish.

    Admin panel ilgari TALABA lentasini (`GET /jobs`) o'qirdi va shuning uchun
    faqat `ACTIVE` + `PUBLIC` ni ko'rsatardi.
    """
    return list(
        await job_service.staff_list(
            db, officer, status=status, visibility=visibility,
            company_id=company_id, limit=pg.limit, offset=pg.offset,
        )
    )


@router.get("/jobs/attention")
async def jobs_attention(officer: CandidateReader, db: DB) -> dict:
    """Yon ustun soni: faol vakansiyalarda xodimdan amal kutayotgan ishlar."""
    return await job_service.attention(db, officer)


@router.post("/jobs", response_model=JobStaffOut, status_code=201)
async def create_job(payload: JobCreate, officer: JobWriter, db: DB, ip: ClientIP) -> JobStaffOut:
    job = await job_service.create(db, officer, payload)
    audit.record(
        db, action="job.create", actor=officer, target_type="job", target_id=job.id,
        # Yopiq vakansiya nomi/korxonasi auditga YOZILMAYDI: `AUDIT_READ`
        # texnik adminda bor, `JOB_READ_PRIVATE` esa yo'q (update_job bilan bir xil).
        meta=(
            {"title": job.title, "company": job.company_name}
            if job.visibility == Visibility.PUBLIC
            else {"visibility": job.visibility.value}
        ),
        ip=ip,
    )
    return job


@router.patch("/jobs/{job_id}", response_model=JobStaffOut)
async def update_job(
    job_id: uuid.UUID, payload: JobUpdate, officer: JobWriter, db: DB, ip: ClientIP
) -> JobStaffOut:
    job = await job_service.update(db, officer, job_id, payload)
    # Auditga faqat maydon NOMLARI yoziladi, QIYMATLARI emas.
    #
    # Sabab: `GET /admin/audit` `AUDIT_READ` ({HEAD, SUPER_ADMIN}) bilan
    # qo'riqlanadi, `JOB_READ_PRIVATE` esa {OFFICER, HEAD} da. Ya'ni TEXNIK
    # ADMIN yopiq vakansiya mazmunini (nom, tavsif, talablar) audit jurnalidan
    # o'qiy olardi — hech qanday vakansiya endpointidagi filtr bunga yordam
    # bermaydi. `target_id` vakansiyani aniqlaydi; huquqi bor xodim uni
    # o'zining endpointidan ko'radi.
    audit.record(
        db, action="job.update", actor=officer, target_type="job", target_id=job_id,
        meta={"fields": sorted(payload.model_dump(exclude_unset=True))}, ip=ip,
    )
    return job


@router.post("/jobs/{job_id}/publish", response_model=JobStaffOut)
async def publish_job_to_channel(
    job_id: uuid.UUID, officer: JobWriter, db: DB, ip: ClientIP
) -> JobStaffOut:
    """Ommaviy vakansiyani Telegram kanaliga joylaydi (reja §7).

    YOPIQ VAKANSIYA JOYLANMAYDI — reja §7 qabul mezoni. Tekshiruv
    `job_channel_service` da (409), baza darajasida esa
    `ck_jobs_private_not_posted` CHECK bilan.

    Nega `JOB_WRITE`: kanalga joylash vakansiyaning ommaviy ko'rinishini
    o'zgartiradi, ya'ni uni tahrirlash huquqiga tenglashadi. Alohida
    `JOB_PUBLISH` ruxsati qo'shilmadi — matritsada u `JOB_WRITE` bilan
    bir xil rollarga tushardi, ya'ni farqi yo'q yangi tushuncha bo'lardi.
    """
    job = await job_service.get_or_404(db, job_id, viewer=officer)
    result = await job_channel_service.publish(
        # Post UZ tilida (servis izohiga qarang) — shuning uchun `name_uz`.
        db, job, program_name=job.target_program.name_uz
    )
    if not result.ok:
        # 502: xato BIZDA emas, Telegram tomonida. Noaniq natijani ALOHIDA
        # aytamiz — xodim qayta bosishdan oldin kanalni ko'rishi kerak.
        key = "channel.send_ambiguous" if result.ambiguous else "channel.send_failed"
        raise HTTPException(status_code=502, detail=t(key, officer.language))
    audit.record(
        db, action="job.publish_channel", actor=officer, target_type="job",
        target_id=job_id, meta={"message_id": job.channel_message_id}, ip=ip,
    )
    return job

@router.post("/jobs/{job_id}/shortlist", response_model=ShortlistResult)
async def shortlist(
    job_id: uuid.UUID,
    officer: Shortlister,
    db: DB,
    ip: ClientIP,
    top_n: Annotated[int, Query(ge=1, le=50)] = 10,
    background: Annotated[
        bool, Query(description="fon jarayonda bajarish (uzoq saralash uchun)")
    ] = False,
) -> ShortlistResult:
    # Ko'rinish qo'riqchisidan OLDIN o'tkazamiz. Bugun teshik yo'q —
    # `SHORTLIST_RUN` faqat officerda va unda `JOB_READ_PRIVATE` ham bor — lekin
    # matritsa o'zgarsa bu yer jimgina sizadigan joyga aylanardi: `run_shortlist`
    # o'z sessiyasini ochadi va hech qanday ko'ruvchini bilmaydi.
    await job_service.get_or_404(db, job_id, viewer=officer)

    if background:
        # Reja §13: "shortlist uzoq ishlasa Celery job + progress/status bilan
        # bajar". Nomzodlar ko'p bo'lsa har biriga LLM chaqirig'i ketadi
        # (`SHORTLIST_LLM_CONCURRENCY` bilan cheklangan) va sinxron yo'l
        # HTTP timeout'ga urilardi — javob yo'qoladi, saralash esa fon
        # jarayonda davom etib qolardi. Ya'ni eng yomon holat: xodim xato
        # ko'radi, natija esa bazaga yozilgan.
        task = shortlist_job.delay(str(job_id), top_n, officer.language.value)
        audit.record(
            db, action="shortlist.queued", actor=officer, target_type="job",
            target_id=job_id, meta={"task_id": task.id, "top_n": top_n}, ip=ip,
        )
        await db.flush()
        return ShortlistResult(
            job_id=job_id, scored=0, shortlisted=0, skipped_no_ai=0,
            task_id=task.id, state="PENDING",
        )

    # ponytail: sinxron (officer Top-N ni kutadi). Sekin bo'lsa -> .delay + poll.
    # audit run_shortlist ning O'Z sessiyasида, ariza ballari bilan bitta commitда.
    res = await run_shortlist(str(job_id), top_n, officer.language.value, actor=officer, ip=ip)
    if res.get("error") == "not_found":
        raise HTTPException(status_code=404, detail="Vakansiya topilmadi")
    if res.get("error") == "job_not_open":
        raise HTTPException(
            status_code=409,
            detail=f"Vakansiya holati {res['status']} — saralash o'tkazilmaydi",
        )
    return ShortlistResult(**res)


@router.get("/jobs/{job_id}/candidates", response_model=list[CandidateRow])
async def job_candidates(
    job_id: uuid.UUID, officer: CandidateReader, db: DB, pg: Paginate
) -> list[CandidateRow]:
    return await job_service.list_candidates(
        db, officer, job_id, limit=pg.limit, offset=pg.offset
    )


@router.post("/candidacies/{candidacy_id}/assessment", response_model=ExplanationOut)
async def assess_candidacy(
    candidacy_id: uuid.UUID, payload: AssessmentIn, officer: Shortlister, db: DB, ip: ClientIP
) -> ExplanationOut:
    """Xodim talab holatini yoki umumiy xulosani tuzatadi (3-bosqich). Sabab majburiy."""
    return await assessment_service.add_override(db, officer, candidacy_id, payload, ip=ip)


@router.get("/candidacies/{candidacy_id}/history", response_model=list[DecisionEventOut])
async def candidacy_history(
    candidacy_id: uuid.UUID, officer: CandidateReader, db: DB
) -> list[DecisionEventOut]:
    """Qaror tarixi: holat o'zgarishlari va baho tuzatishlari."""
    return await assessment_service.history(db, officer, candidacy_id)


@router.post("/candidacies/{candidacy_id}/outcome", response_model=CandidacyOut)
async def record_candidacy_outcome(
    candidacy_id: uuid.UUID,
    payload: OutcomeIn,
    officer: OutcomeRecorder,
    db: DB,
    ip: ClientIP,
) -> CandidacyOut:
    """Aloqa / suhbat / ish taklifi / ish boshlash natijasini QO'LDA qayd etadi.

    Reja §9. Uch qoida servisda:
      - bosqich o'tkazib yuborilsa SABAB majburiy (taqiqlanmaydi);
      - yakunlangan nomzodlik o'zgartirilmaydi (409);
      - `STARTED` uchun korxona, lavozim va boshlash sanasi majburiy.

    IDEMPOTENT: bir xil holat qayta yuborilsa yangi hodisa yaratilmaydi.
    """
    candidacy = await candidacy_service.get_or_404(db, candidacy_id)
    # Vakansiyani ko'rish huquqi ham tekshiriladi: yopiq vakansiya nomzodligini
    # ruxsatsiz xodim o'zgartirib qo'ymasin (Bosqich 3 qo'riqchisi).
    await job_service.get_or_404(db, candidacy.job_id, viewer=officer)
    return await candidacy_service.record_outcome(
        db,
        officer,
        candidacy,
        new_status=payload.new_status,
        reason=payload.reason,
        outcome_source=payload.outcome_source,
        started_on=payload.started_on,
        started_company_id=payload.started_company_id,
        started_position=payload.started_position,
        reason_code=payload.reason_code,
        offer_details=(
            payload.offer_details.model_dump(mode="json", exclude_none=True)
            if payload.offer_details else None
        ),
        ip=ip,
    )


# ── Ishga olish jarayoni (reja 4-bosqich) ──────────────────────────────────

@router.post(
    "/candidacies/{candidacy_id}/interviews", response_model=InterviewOut, status_code=201
)
async def schedule_interview(
    candidacy_id: uuid.UUID, payload: InterviewIn, officer: OutcomeRecorder, db: DB, ip: ClientIP
) -> InterviewOut:
    """Suhbat rejalashtiriladi — talabaga xabar, 24 soat oldin eslatma."""
    return await hiring_service.schedule(db, officer, candidacy_id, payload, ip=ip)


@router.patch("/interviews/{interview_id}", response_model=InterviewOut)
async def update_interview(
    interview_id: uuid.UUID,
    payload: InterviewUpdate,
    officer: OutcomeRecorder,
    db: DB,
    ip: ClientIP,
) -> InterviewOut:
    """Vaqtni ko'chirish, bekor qilish yoki natija (bo'ldi / kelmadi)."""
    return await hiring_service.update(db, officer, interview_id, payload, ip=ip)


@router.post("/employer-feedback/{feedback_id}/handle", response_model=FeedbackOut)
async def handle_employer_feedback(
    feedback_id: uuid.UUID, officer: OutcomeRecorder, db: DB
) -> FeedbackOut:
    """Koordinator korxona fikrini ko'rib chiqdi — ish joyidan tushadi."""
    return await hiring_service.handle_feedback(db, officer, feedback_id)


@router.get("/shortlist-status/{task_id}", response_model=ShortlistStatus)
async def shortlist_status(task_id: str, officer: Shortlister) -> ShortlistStatus:
    """Fon saralashning holati (reja §13).

    Celery `AsyncResult` dan o'qiydi. DIQQAT: `PENDING` IKKI ma'noni
    bildiradi — "navbatda" va "bunday task umuman yo'q". Celery ularni
    ajratmaydi (natija backend'da yozuv yo'q), shuning uchun javobda shu
    noaniqlik ANIQ yozilgan — aks holda xodim mavjud bo'lmagan task'ni
    abadiy kutardi.
    """
    from celery.result import AsyncResult

    res = AsyncResult(task_id, app=celery_app)
    payload = ShortlistStatus(task_id=task_id, state=res.state)
    if res.state == "PENDING":
        payload.note = (
            "navbatda YOKI bunday task yo'q — Celery ikkisini ajratmaydi"
        )
    elif res.state == "STARTED":
        # `task_track_started=True` (celery_app.py) tufayli bu holat HAQIQIY.
        # Ilgari u hech bir shartga tushmasdi va javob izohsiz qolardi —
        # xodim uchun `PENDING` dan farqi bilinmasdi. Aslida farq katta:
        # STARTED = worker OLDI, ya'ni "bunday task yo'q" ehtimoli yo'q.
        payload.note = "worker boshladi — birinchi nomzod hali ballanmadi"
    elif res.state == "PROGRESS" and isinstance(res.info, dict):
        # PROGRESS kelgan zahoti `PENDING` noaniqligi YECHILADI: task
        # haqiqatan ishlayapti.
        done = int(res.info.get("done") or 0)
        total = int(res.info.get("total") or 0)
        payload.done, payload.total = done, total
        # Nolga bo'linish: nomzod topilmasa `total` 0 bo'ladi.
        payload.percent = round(done * 100 / total) if total else None
        payload.note = "saralash davom etmoqda"
    elif res.state == "SUCCESS" and isinstance(res.result, dict):
        payload.result = res.result
    elif res.state == "FAILURE":
        # Istisno matni xodimga ko'rsatilmaydi (ichki tafsilot), lekin
        # muvaffaqiyatsizlik FAKTI ko'rinishi kerak.
        payload.note = "saralash xato bilan tugadi — jurnalni tekshiring"
    return payload


@router.get("/followups", response_model=list[StaffTaskOut])
async def followup_queue(
    officer: RequestReviewer,
    db: DB,
    pg: Paginate,
    mine: Annotated[bool, Query(description="faqat menga biriktirilganlar")] = False,
    overdue_only: Annotated[bool, Query()] = False,
) -> list[StaffTaskOut]:
    """Kuzatuv navbati — limitdan keyin xodimga o'tgan vazifalar (reja §11).

    Bu yerga tushish IKKI sababdan bo'ladi: talaba javob bermadi, yoki
    talaba «ishni boshladim» dedi (holatni faqat xodim qayd etadi —
    `STARTED` uchun korxona, lavozim va sana shart).
    """
    rows = await followup_service.staff_queue(
        db,
        assigned_to=officer.id if mine else None,
        overdue_only=overdue_only,
        limit=pg.limit,
        offset=pg.offset,
    )
    now = datetime.now(UTC)
    out: list[StaffTaskOut] = []
    for task in rows:
        cand = task.candidacy
        if cand is None:
            continue
        job = await db.get(Job, cand.job_id)
        student = await db.get(Student, cand.student_id)
        if job is None or student is None:
            continue
        out.append(
            StaffTaskOut(
                **FollowUpOut.model_validate(task).model_dump(),
                student_name=f"{student.first_name} {student.last_name}",
                student_id_number=student.student_id_number,
                company=job.company_name,
                position=job.title,
                candidacy_status=cand.candidacy_status.value,
                overdue=bool(task.due_at and task.due_at < now),
            )
        )
    return out


@router.post("/followups/{task_id}/resolve", response_model=FollowUpOut)
async def resolve_followup(
    task_id: uuid.UUID,
    payload: ResolveIn,
    officer: RequestReviewer,
    db: DB,
    ip: ClientIP,
) -> FollowUpOut:
    """Xodim vazifani yopadi. IZOH majburiy — sababsiz yopilgan vazifa
    keyinroq "nima bo'ldi?" savoliga javob bermaydi."""
    task = await db.get(FollowUpTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Vazifa topilmadi")
    return await followup_service.resolve_staff_task(
        db, task, officer, note=payload.note, ip=ip
    )


def _student_filters(
    q: Annotated[str | None, Query(description="ism yoki talaba ID")] = None,
    program_id: Annotated[uuid.UUID | None, Query()] = None,
    graduation_year: Annotated[int | None, Query()] = None,
    degree_level: Annotated[str | None, Query(pattern="^(BACHELOR|MASTER|PHD|DSC)$")] = None,
    course_year: Annotated[int | None, Query()] = None,
    graduated: Annotated[
        bool | None, Query(description="true — faqat bitirganlar (alumni), false — bitirmaganlar")
    ] = None,
    employment_status: Annotated[EmploymentStatus | None, Query()] = None,
    language_level: Annotated[CEFRLevel | None, Query(description="shu daraja VA YUQORI")] = None,
    min_gpa: Annotated[float | None, Query(ge=0, le=5)] = None,
    skill: Annotated[str | None, Query()] = None,
    verified_skills_only: Annotated[bool, Query()] = False,
    registry_verified: Annotated[
        bool | None, Query(description="universitet ro'yxatida tasdiqlanganmi")
    ] = None,
    region_id: Annotated[uuid.UUID | None, Query()] = None,
) -> dict:
    """Talaba qidiruvi filtrlari — ro'yxat va "butun ro'yxatni eksport" BIR XIL (qaror LN)."""
    return {
        "q": q, "program_id": program_id, "graduation_year": graduation_year, "degree_level": degree_level,
        "course_year": course_year, "graduated": graduated,
        "employment_status": employment_status,
        "language_level": language_level, "min_gpa": min_gpa, "skill": skill,
        "verified_skills_only": verified_skills_only, "registry_verified": registry_verified,
        "region_id": region_id,
    }


StudentFilters = Annotated[dict, Depends(_student_filters)]


@router.get("/students", response_model=list[StudentSearchRow])
async def search_students(
    officer: CandidateReader,
    db: DB,
    pg: Paginate,
    f: StudentFilters,
    newest_first: Annotated[bool, Query(description="Talabalar bo'limi: yangilari tepada")] = False,
) -> list[StudentSearchRow]:
    """Talaba qidiruvi — nomzodlar ro'yxatini yig'ish uchun (reja §8).

    Busiz xodim ro'yxatga faqat AI saralagan nomzodlar orasidan tanlardi, ya'ni
    AI ko'rmagan talaba hech qachon ro'yxatga tushmasdi.

    Tasdiqlangan va tasdiqlanmagan ko'nikmalar AJRATIB qaytariladi: korxonaga
    faqat tasdiqlangani ketadi (qaror I), lekin xodim ikkalasini ko'rishi kerak.
    """
    rows = await student_service.staff_search(
        db, **f, newest_first=newest_first, limit=pg.limit, offset=pg.offset,
    )
    statuses = await student_service.latest_statuses(db, [s.id for s in rows])
    groups = await student_service.group_names(db, rows)
    alumni = await alumni_service.profiles_for(
        db, [s.id for s in rows if s.course_year == academic.GRADUATED]
    )
    return [
        StudentSearchRow(
            student_id=s.id,
            student_name=f"{s.first_name} {s.last_name}",
            student_id_number=s.student_id_number,
            program=s.program,
            current_gpa=float(s.current_gpa) if s.current_gpa is not None else None,
            graduation_year=s.graduation_year,
            degree_level=s.degree_level,
            course_year=s.course_year,
            language_level=s.language_level,
            verified_skills=[k.skill_name for k in s.skills if k.is_verified],
            unverified_skills=[k.skill_name for k in s.skills if not k.is_verified],
            registry_verified=s.registry_matched_at is not None,
            phone_number=s.phone_number,
            region=s.region,
            employment_status=statuses.get(s.id),
            created_at=s.created_at,
            group_name=groups.get(s.id),
            alumni=alumni.get(s.id),
        )
        for s in rows
    ]


@router.get("/students/{student_id}/alumni", response_model=AlumniProfileOut)
async def get_alumni_profile(student_id: uuid.UUID, officer: CandidateReader, db: DB) -> AlumniProfileOut:
    """Bitiruvchining xodim kiritgan ma'lumoti (ish joyi, magistr/PhD, izoh, dostup)."""
    return await alumni_service.get(db, student_id, officer)


@router.put("/students/{student_id}/alumni", response_model=AlumniProfileOut)
async def save_alumni_profile(
    student_id: uuid.UUID, payload: AlumniProfileIn, officer: StudentEditor, db: DB, ip: ClientIP,
) -> AlumniProfileOut:
    return await alumni_service.save(db, student_id, payload, actor=officer, ip=ip)


def _students_xlsx(rows: list[dict], lang: str) -> Response:
    from app.api.v1.endpoints.reports import XLSX_MEDIA
    from app.services import export_service

    columns = student_service.EXPORT_COLUMNS
    body = export_service.xlsx_bytes(
        title=t("export.title.students_list", lang),
        meta=[
            (export_service.meta_label("generated", lang), datetime.now(UTC).date().isoformat()),
            (export_service.column_labels(("count",), lang)[0], str(len(rows))),
        ],
        columns=columns, headers=export_service.column_labels(columns, lang), rows=rows,
    )
    return Response(
        content=body, media_type=XLSX_MEDIA,
        headers={"Content-Disposition": 'attachment; filename="ttpu_talabalar.xlsx"', "Cache-Control": "no-store"},
    )


@router.get("/students/export.xlsx", responses={200: {"description": "Excel (.xlsx)"}})
async def export_students_list(officer: CandidateReader, db: DB, f: StudentFilters) -> Response:
    """Butun talabalar ro'yxati — sahifadagi qidiruv va filtrlar bo'yicha, sahifalarsiz (qaror LN).
    Faqat Excel. Kim yuklab olgani auditda."""
    lang = request_language_or(officer.language).value
    rows = await student_service.export_all_rows(db, actor=officer, lang=lang, filters=f)
    return _students_xlsx(rows, lang)


@router.get("/students/{student_id}", response_model=StaffStudentProfile)
async def student_profile(student_id: uuid.UUID, officer: CandidateReader, db: DB) -> dict:
    """Talabaning to'liq profili — admin «Talabalar» bo'limi (0022)."""
    return await student_service.staff_profile(db, student_id)


@router.post("/students/{student_id}/registry-verify")
async def registry_verify_student(student_id: uuid.UUID, officer: ProfileVerifier, db: DB) -> dict:
    """Reestrda topilmagan talabani markazda QO'LDA tasdiqlash (0022).

    Talaba shaxsini (hujjat, talaba guvohnomasi) xodim ko'radi — shundan keyin
    botda menyu ochiladi va talabaga xabar ketadi.
    """
    student = await db.get(Student, student_id)
    if student is None:
        raise HTTPException(status_code=404, detail="Talaba topilmadi")
    await registration_service.staff_verify(db, student, actor=officer)
    return {"student_id": str(student.id), "registry_verified": True}


class StudentIdsIn(BaseModel):
    student_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)


class StudentMessageIn(StudentIdsIn):
    text: str = Field(min_length=1, max_length=1000)


@router.post("/students/bulk-verify")
async def bulk_verify_students(payload: StudentIdsIn, officer: ProfileVerifier, db: DB) -> dict:
    """Tanlangan talabalarni universitet ro'yxati bo'yicha QO'LDA tasdiqlash."""
    done = already = 0
    for student in (await db.execute(select(Student).where(Student.id.in_(payload.student_ids)))).scalars():
        if student.registry_matched_at is not None:
            already += 1
            continue
        await registration_service.staff_verify(db, student, actor=officer)
        done += 1
    return {"verified": done, "already": already}


@router.post("/students/message")
async def message_students(payload: StudentMessageIn, officer: StudentMessenger, db: DB) -> dict:
    """Tanlangan talabalarga botda xabar. Telegramsizlar ro'yxat bilan qaytadi."""
    return await student_service.message_students(
        db, payload.student_ids, payload.text.strip(), actor=officer
    )


@router.post("/students/export.xlsx", responses={200: {"description": "Excel (.xlsx)"}})
async def export_students_xlsx(payload: StudentIdsIn, officer: CandidateReader, db: DB) -> Response:
    """TANLANGAN talabalar — Excel (qaror LN; CSV olib tashlandi: "excel faqat")."""
    lang = request_language_or(officer.language).value
    rows = await student_service.export_rows(db, payload.student_ids, actor=officer, lang=lang)
    return _students_xlsx(rows, lang)


@router.get("/registrations", response_model=list[OpenRegistrationRow])
async def open_registrations(officer: ProfileVerifier, db: DB, pg: Paginate) -> list[OpenRegistrationRow]:
    """Chala qolgan anketalar — oxirgi harakat bo'yicha (0022)."""
    rows = await registration_service.list_open(db, limit=pg.limit, offset=pg.offset)
    return [
        OpenRegistrationRow(
            user_id=d.user_id, telegram_id=u.telegram_id, language=u.language.value,
            step=d.step, answers=d.answers, created_at=d.created_at, updated_at=d.updated_at,
        )
        for d, u in rows
    ]


@router.patch("/registrations/{user_id}", response_model=RegistrationState)
async def fill_registration(
    user_id: uuid.UUID, payload: AnswerIn, officer: ProfileVerifier, db: DB
) -> dict:
    """Xodim talaba bilan gaplashib, qolgan qadamni UNING NOMIDAN to'ldiradi."""
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Foydalanuvchi topilmadi")
    return await registration_service.save_answer(db, user, payload.step, payload.value, actor=officer)


@router.get("/documents/review-queue", response_model=list[ReviewQueueRow])
async def review_queue(officer: DocReviewer, db: DB, pg: Paginate) -> list[ReviewQueueRow]:
    return await document_service.review_queue(db, limit=pg.limit, offset=pg.offset)


@router.post("/documents/{document_id}/review", response_model=DocumentOut)
async def review_document(
    document_id: uuid.UUID, payload: DocumentReviewIn, officer: DocReviewer, db: DB, ip: ClientIP
) -> DocumentOut:
    # audit apply_review ning commitи ichida — hujjat holati bilan bitta tranzaksiyada
    return await document_service.apply_review(db, officer, document_id, payload, ip=ip)


@router.post("/documents/{document_id}/source-verify", response_model=DocumentOut)
async def source_verify_document(
    document_id: uuid.UUID, payload: SourceVerifyIn, officer: DocReviewer, db: DB, ip: ClientIP
) -> DocumentOut:
    """Sertifikat rasmiy manbada tekshirildi (3-bosqich)."""
    return await document_service.source_verify(
        db, officer, document_id, payload.reference, ip=ip
    )


@router.get("/audit", response_model=list[AuditRow])
async def audit_log(
    admin: AuditReader,
    db: DB,
    action: Annotated[str | None, Query()] = None,
    # Toifa: amal prefikslari vergul bilan ("auth.,staff.") — faoliyat jurnali filtri.
    prefix: Annotated[str | None, Query(max_length=200)] = None,
    actor_id: Annotated[uuid.UUID | None, Query()] = None,
    date_from: Annotated[date | None, Query()] = None,
    date_to: Annotated[date | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AuditRow]:
    """Faoliyat jurnali (0025): kim, qachon, nima qildi — rahbar va texnik admin.

    Sana — Toshkent kuni (qaror IN), `date_to` KIRADI. Amal nomi so'rov
    tilida (`audit.<kod>` kaliti); kalit bo'lmasa kodning o'zi qaytadi —
    yangi amal jurnalda yo'qolmaydi, faqat tarjimasiz ko'rinadi.
    """
    actor = aliased(User)
    q = (
        select(AuditLog, func.coalesce(actor.full_name, actor.username, actor.corporate_email))
        .outerjoin(actor, actor.id == AuditLog.actor_id)
        .order_by(AuditLog.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if action:
        q = q.where(AuditLog.action == action)
    if prefix:
        parts = [p.strip() for p in prefix.split(",") if p.strip()]
        if parts:
            q = q.where(or_(*(AuditLog.action.startswith(p, autoescape=True) for p in parts)))
    if actor_id:
        q = q.where(AuditLog.actor_id == actor_id)
    if date_from:
        q = q.where(AuditLog.created_at >= datetime.combine(date_from, time.min, tzinfo=TZ))
    if date_to:
        q = q.where(
            AuditLog.created_at < datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=TZ)
        )
    # Talaba ma'lumoti (telefon, email, ism — `student.edit` "eski → yangi") faqat
    # talabani ko'ra oladiganga; texnik admin maydon NOMLARINI ko'radi (qaror LG, review).
    see_students = has_perm(admin.role, Perm.CANDIDATE_READ)
    out: list[AuditRow] = []
    for row, name in (await db.execute(q)).all():
        label = t(f"audit.{row.action}")
        item = AuditRow.model_validate(row)
        if row.target_type == "student" and not see_students:
            item.meta = {"fields": sorted((row.meta or {}).get("changes") or {})}
        item.actor_name = name
        item.action_label = row.action if label == f"audit.{row.action}" else label
        out.append(item)
    return out


# ── Bandlik arizalari navbati (reja §6) ────────────────────────────────────


async def _extras(db: AsyncSession, requests: list) -> tuple[dict, dict, set]:
    """Navbat qatorlari uchun qo'shimcha — mas'ul ismi, hudud, Telegram —
    sahifa uchun UCHTA so'rovda (qator boshiga emas)."""
    from app.models.catalog import CatalogItem

    users = {r.assigned_to for r in requests if r.assigned_to}
    regions = {r.preferred_region_id for r in requests if r.preferred_region_id}
    students = {r.student_id for r in requests}
    names = dict((await db.execute(
        select(User.id, func.coalesce(User.full_name, User.username, User.corporate_email))
        .where(User.id.in_(users))
    )).all()) if users else {}
    region_items = {c.id: c for c in (await db.execute(
        select(CatalogItem).where(CatalogItem.id.in_(regions))
    )).scalars()} if regions else {}
    telegram = set((await db.execute(
        select(Student.id).join(User, User.id == Student.user_id)
        .where(Student.id.in_(students), User.telegram_id.is_not(None))
    )).scalars()) if students else set()
    return names, region_items, telegram


def _staff_out(request, pending=None, extras: tuple | None = None) -> RequestStaffOut:
    """Xodim ko'rinishi — talaba ma'lumotlari bilan yassilanadi.

    `pending` — kutilayotgan yopish so'rovi (0025); navbat uni bitta so'rovda
    oladi (`approval_service.pending_map`), qator boshiga emas. `extras` —
    `_extras` natijasi (mas'ul ismi, hudud, Telegram).
    """
    names, regions, telegram = extras or ({}, {}, set())
    student = request.student
    return RequestStaffOut(
        course_year=student.course_year if student else None,
        current_gpa=float(student.current_gpa) if student and student.current_gpa is not None else None,
        phone_number=student.phone_number if student else None,
        language_level=student.language_level.value if student and student.language_level else None,
        registry_verified=bool(student and student.registry_matched_at),
        has_telegram=request.student_id in telegram,
        assignee_name=names.get(request.assigned_to),
        preferred_region=regions.get(request.preferred_region_id),
        id=request.id,
        student_id=request.student_id,
        student_name=f"{student.first_name} {student.last_name}" if student else None,
        student_id_number=student.student_id_number if student else None,
        program=student.program if student else None,
        type=request.type,
        status=request.status,
        interests=request.interests,
        work_mode=request.work_mode,
        available_from=request.available_from,
        note=request.note,
        staff_reply=request.staff_reply,
        internal_notes=request.internal_notes,
        assigned_to=request.assigned_to,
        submitted_at=request.submitted_at,
        due_at=request.due_at,
        closed_at=request.closed_at,
        closure_reason=request.closure_reason,
        created_at=request.created_at,
        updated_at=request.updated_at,
        pending_approval=pending,
    )


async def _staff_out_one(db: AsyncSession, request, pending=None) -> RequestStaffOut:
    if pending is None:
        pending = (
            await approval_service.pending_map(db, ApprovalKind.REQUEST_CLOSURE, [request.id])
        ).get(request.id)
    return _staff_out(request, pending, await _extras(db, [request]))


@router.get("/requests", response_model=list[RequestStaffOut])
async def request_queue(
    officer: RequestQueueReader,
    db: DB,
    pg: Paginate,
    status: Annotated[RequestStatus | None, Query()] = None,
    assigned_to: Annotated[uuid.UUID | None, Query()] = None,
    type: Annotated[RequestType | None, Query()] = None,
    types: Annotated[
        list[RequestType] | None,
        Query(description="shu turlardan BIRORTASI (bo'lim ko'rinishi: bandlik / amaliyot)"),
    ] = None,
    mine: Annotated[bool, Query(description="faqat menga biriktirilganlar")] = False,
    q: Annotated[str | None, Query(max_length=100, description="ism yoki talaba ID")] = None,
) -> list[RequestStaffOut]:
    """Filtrlangan navbat. Qoralamalar CHIQMAYDI — ular hali yuborilmagan."""
    rows = await request_service.staff_queue(
        db,
        status=status,
        assigned_to=officer.id if mine else assigned_to,
        req_type=type,
        req_types=types,
        search=q,
        limit=pg.limit,
        offset=pg.offset,
    )
    pending = await approval_service.pending_map(
        db, ApprovalKind.REQUEST_CLOSURE, [r.id for r in rows]
    )
    extras = await _extras(db, rows)
    return [_staff_out(r, pending.get(r.id), extras) for r in rows]


@router.get("/requests/export.xlsx", responses={200: {"description": "Excel (.xlsx)"}})
async def export_requests(
    officer: RequestQueueReader,
    db: DB,
    status: Annotated[RequestStatus | None, Query()] = None,
    assigned_to: Annotated[uuid.UUID | None, Query()] = None,
    type: Annotated[RequestType | None, Query()] = None,
    types: Annotated[
        list[RequestType] | None,
        Query(description="shu turlardan BIRORTASI (bo'lim ko'rinishi: bandlik / amaliyot)"),
    ] = None,
    mine: Annotated[bool, Query(description="faqat menga biriktirilganlar")] = False,
    q: Annotated[str | None, Query(max_length=100, description="ism yoki talaba ID")] = None,
) -> Response:
    """Arizalar — Excel: bir ariza = bir qator, talabaning barcha ma'lumoti + arizaning barcha maydoni
    + ro'yxatdan o'tish anketasi javoblari (qaror LN). Filtr navbat bilan bir xil, sahifalarsiz."""
    from app.api.v1.endpoints.reports import XLSX_MEDIA
    from app.services import export_service

    lang = request_language_or(officer.language).value
    rows = await request_service.export_rows(
        db, status=status, assigned_to=officer.id if mine else assigned_to, req_type=type,
        req_types=types, search=q, actor=officer, lang=lang,
    )
    columns = request_service.EXPORT_COLUMNS
    body = export_service.xlsx_bytes(
        title=t("export.title.requests", lang),
        meta=[
            (export_service.meta_label("generated", lang), datetime.now(UTC).date().isoformat()),
            (export_service.column_labels(("count",), lang)[0], str(len(rows))),
        ],
        columns=columns, headers=export_service.column_labels(columns, lang), rows=rows,
    )
    return Response(
        content=body, media_type=XLSX_MEDIA,
        headers={"Content-Disposition": 'attachment; filename="ttpu_arizalar.xlsx"', "Cache-Control": "no-store"},
    )


@router.get("/requests/{request_id}", response_model=RequestStaffOut)
async def request_detail(
    request_id: uuid.UUID, officer: RequestQueueReader, db: DB
) -> RequestStaffOut:
    """Tafsilot — talabaning HUJJATLARI bilan.

    Navbat (`GET /requests`) hujjatlarni QAYTARMAYDI: har qator uchun
    presigned havola yasash navbatni sekinlashtirardi. Xodimga hujjat
    aynan shu ekranda kerak — u yerda qaror qabul qilinadi.
    """
    request = await request_service.get_or_404(db, request_id)
    out = await _staff_out_one(db, request)
    out.documents = [
        RequestDocOut(**d)
        for d in await document_service.for_staff_view(db, request.student_id)
    ]
    return out


@router.post("/requests/{request_id}/claim", response_model=RequestStaffOut)
async def claim_request(
    request_id: uuid.UUID, officer: RequestReviewer, db: DB, ip: ClientIP
) -> RequestStaffOut:
    """Xodim arizani O'ZIGA oladi (qaror R).

    `assigned_to` majburan chaqiruvchining id'si — mijoz yuborgan qiymat
    ishlatilmaydi. BOSHQA odamga tayinlash alohida endpoint va alohida vakolat
    (`STAFF_TASK_ASSIGN`, bo'lim rahbari): navbatni ko'radigan officer undan
    ariza ola bilishi kerak, lekin boshqalarning ishini taqsimlay olmasligi
    kerak.
    """
    request = await request_service.get_or_404(db, request_id)
    request = await request_service.assign_to_self(db, request, officer=officer)
    audit.record(
        db, action="request.claim", actor=officer, target_type="employment_request",
        target_id=request_id, ip=ip,
    )
    return await _staff_out_one(db, request)


@router.post("/requests/{request_id}/assign", response_model=RequestStaffOut)
async def assign_request(
    request_id: uuid.UUID,
    payload: RequestAssignIn,
    head: TaskAssigner,
    db: DB,
    ip: ClientIP,
) -> RequestStaffOut:
    """Arizani BOSHQA xodimga biriktirish — faqat bo'lim rahbari (qaror R)."""
    request = await request_service.get_or_404(db, request_id)
    if request.status in (RequestStatus.CLOSED, RequestStatus.DRAFT):
        # `assign_to_self` qoidasi: yopilgan ariza tarix (biriktirish yopish
        # kreditini hisobotda boshqa xodimga ko'chirardi), qoralama — talabaniki.
        raise HTTPException(status_code=409, detail=t("request.not_open"))
    target = (
        await db.execute(select(User).where(User.id == payload.assigned_to))
    ).scalar_one_or_none()
    if target is None or not target.is_active:
        raise HTTPException(status_code=404, detail="Xodim topilmadi")
    if not has_perm(target.role, Perm.REQUEST_REVIEW):
        # Ariza ko'ra olmaydigan odamga biriktirish — ish jimgina yo'qoladi.
        raise HTTPException(
            status_code=422, detail="Bu xodim arizalarni ko'rib chiqa olmaydi"
        )
    request.assigned_to = target.id
    await db.flush()
    # `updated_at` flushdan keyin ESKIRGAN (`onupdate`); javobni yig'ish uni
    # sinxron o'qib MissingGreenlet -> 500 berardi (`_return_fresh` izohi).
    await db.refresh(request, ["created_at", "updated_at"])
    audit.record(
        db, action="request.assign", actor=head, target_type="employment_request",
        target_id=request_id, meta={"assigned_to": str(target.id)}, ip=ip,
    )
    return await _staff_out_one(db, request)


@router.post("/requests/{request_id}/review", response_model=RequestStaffOut)
async def review_request(
    request_id: uuid.UUID,
    payload: RequestStaffReplyIn,
    officer: RequestReviewer,
    db: DB,
    ip: ClientIP,
) -> RequestStaffOut:
    """Ko'rib chiqish: holat, talabaga javob, ichki izoh, muddat.

    `NEEDS_INFO` — "ma'lumot so'rash" amali (reja §6): talaba `staff_reply` ni
    ko'radi va arizani qayta tahrirlab yubora oladi.

    YOPISH rahbar tasdig'ini talab qilsa (0025, `APPROVALS_REQUIRED`) ariza
    yopilmaydi: so'rov yaratiladi va javob `pending_approval` bilan qaytadi.
    Allaqachon yopilgan arizaning sababini tahrirlash darvozadan o'tmaydi.
    """
    request = await request_service.get_or_404(db, request_id)
    if (
        payload.status is RequestStatus.CLOSED
        and request.status is not RequestStatus.CLOSED
        and approval_service.needed(ApprovalKind.REQUEST_CLOSURE, officer)
    ):
        approval = await approval_service.request_closure(
            db, request, payload, actor=officer, ip=ip
        )
        return await _staff_out_one(db, request, pending=approval)
    request = await request_service.staff_review(db, request, payload, actor=officer)
    audit.record(
        db, action="request.review", actor=officer, target_type="employment_request",
        target_id=request_id, meta={"status": payload.status.value}, ip=ip,
    )
    return await _staff_out_one(db, request)
