"""Hisobotlar (reja §12) — FAQAT AGREGAT, PII yo'q.

Uch qoida bu modulning butun shaklini belgilaydi:

1. **Har hisobot O'Z SANA MAYDONINI aytadi.** Reja §12: "Sana filtrida qaysi
   hodisa sanasi ishlatilishini va foizlar denominatorini hujjatlashtir."
   Shuning uchun `date_field` va `denominator` javob PAYLOADIDA qaytadi, faqat
   hujjatda emas — hisobotni o'qiydigan odam hujjatni o'qimasligi mumkin.
   Ular ekranda so'zma-so'z chiqadi, shuning uchun matn `t()` orqali SO'ROV
   TILIDA (`report.*` / `summary.*` kalitlari), dasturchi izohi emas.

2. **Bo'sh denominator `None` qaytaradi, 0 EMAS.** Nol denominatorli foiz
   aniqlanmagan; 0% deb ko'rsatish "konversiya nol" degan YOLG'ON o'qiladi.

3. **PII CHIQMAYDI.** Hisobotlar agregat sonlar va guruh nomlaridan iborat.
   Reja §12 "ichki izoh/shaxsiy ma'lumot ruxsatsiz chiqmasin" talabi shu bilan
   ta'minlanadi: chiqadigan narsa yo'q. Nomzodlar ro'yxati kerak bo'lsa u
   alohida, ruxsat bilan qo'riqlangan yo'l (`/admin/jobs/{id}/candidates`).

KONVERSIYA MANBAI — `status_events`, joriy holat EMAS. Sabab: bosqich
o'tkazib yuborilgan bo'lsa (masalan suhbatsiz to'g'ridan-to'g'ri taklif),
joriy holat `OFFERED` bo'ladi-yu, SUHBAT BO'LMAGAN. Joriy holatni tartib
bo'yicha solishtirish o'tkazib yuborilgan bosqichni "bo'lgan" deb sanardi va
suhbat konversiyasi soxta o'sardi.

QOLGAN CHEGARA: 0005 migratsiyasi eski nomzodliklar uchun `status_events`
YOZMAGAN (jadval shu migratsiyada yaratilgan). Ya'ni migratsiyadan oldingi
nomzodliklar konversiyada "taklif qilingan, lekin hech qayerga yetmagan"
bo'lib ko'rinadi. Bu javobda `caveat` sifatida qaytadi.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import Select, String, and_, case, exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.academic import GRADUATED, TZ
from app.core.i18n import request_language_or, t

from app.models.ai_cache import AIScoreCache
from app.models.application import (
    Application,
    AssessmentOverride,
    EmployerFeedback,
    Interview,
)
from app.models.catalog import CatalogItem
from app.models.company import Company, EmployerAccessLog
from app.services.employer_link_service import DOWNLOAD_CONSENTED, SUCCEEDED, interest_shown
from app.services.registration_service import WORKING
from app.models.approval import Approval
from app.models.enums import (
    AccessAction,
    ApprovalStatus,
    CandidacyStatus,
    RequestStatus,
    SurveySource,
    UserRole,
)
from app.models.event import StatusEvent
from app.models.job import Job
from app.models.placement import (
    CandidateList,
    CandidateListMember,
    EmploymentRequest,
    EmploymentSurvey,
)
from app.models.practice import StudentPractice
from app.models.student import AlumniProfile, Student
from app.models.user import User

# Markaz TASDIQLAGAN joylashish manbai. Qolganlari — talabaning O'ZI
# bildirgani (reja §12 ularni ajratishni talab qiladi).
_CONFIRMED_SOURCES = (SurveySource.PLACEMENT,)


def _range(date_from: date | None, date_to: date | None) -> tuple[datetime | None, datetime | None]:
    """Yopiq interval (`date_to` KIRADI) -> yarim ochiq timestamp oralig'i.

    `date_to` ni `<=` bilan solishtirish kunning 00:00 dan keyingi hamma
    narsasini tashlab yuborardi — "bugungi" hisobot bo'sh chiqardi.
    """
    # Kun — TOSHKENT kuni (qaror IN), ish joyi bilan bir xil. UTC bo'lsa
    # Toshkentda 00:00–05:00 dagi hodisalar oldingi kunga tushardi.
    start = datetime.combine(date_from, datetime.min.time(), tzinfo=TZ) if date_from else None
    end = (
        datetime.combine(date_to + timedelta(days=1), datetime.min.time(), tzinfo=TZ)
        if date_to
        else None
    )
    return start, end


def _pct(part: int, whole: int) -> float | None:
    """Foiz. Denominator nol bo'lsa `None` — 0 EMAS (qoida 2)."""
    if not whole:
        return None
    return round(part * 100 / whole, 1)


def _within(stmt: Select, column, start, end) -> Select:
    if start is not None:
        stmt = stmt.where(column >= start)
    if end is not None:
        stmt = stmt.where(column < end)
    return stmt


def _reached(status: CandidacyStatus):
    """Nomzodlik SHU bosqichga YETGANMI — `status_events` bo'yicha.

    `EXISTS` ishlatiladi: bir nomzodlikda bir necha hodisa bo'lishi mumkin
    (masalan qayta urinish), lekin bosqich BIR MARTA sanaladi.
    """
    return exists(
        select(StatusEvent.id).where(
            StatusEvent.entity_type == "application",
            StatusEvent.entity_id == Application.id,
            StatusEvent.new_status == status.value,
        )
    )


# ── 1. Arizalar (reja §12) ────────────────────────────────────────────────

async def requests_report(
    db: AsyncSession, *, date_from: date | None = None, date_to: date | None = None
) -> dict:
    """Arizalar: holat, mas'ul, kechikish, ko'rib chiqish muddati.

    SANA MAYDONI: `submitted_at` — ariza YUBORILGAN payt. `created_at` EMAS:
    qoralama haftalar oldin boshlanishi mumkin va u hali ariza emas.
    Qoralamalar (`submitted_at IS NULL`) hisobotga UMUMAN kirmaydi.
    """
    start, end = _range(date_from, date_to)
    base = EmploymentRequest.submitted_at.is_not(None)

    by_status_stmt = _within(
        select(EmploymentRequest.status, func.count())
        .where(base)
        .group_by(EmploymentRequest.status),
        EmploymentRequest.submitted_at,
        start,
        end,
    )
    by_status = {
        s.value: n for s, n in (await db.execute(by_status_stmt)).all()
    }

    # Mas'ul bo'yicha — biriktirilmaganlar ALOHIDA ko'rinadi ("—"), jimgina
    # yo'qolib ketmasligi kerak: navbatda egasiz ariza turgani muammo.
    #
    # Guruhlash XOM USTUNLAR bo'yicha, `coalesce` bo'yicha EMAS. Sabab:
    # `coalesce(a, b, '—')` ni SELECT va GROUP BY da ikki marta yozganda
    # asyncpg har birini ALOHIDA bind parametr ($1 va $2) qiladi va
    # PostgreSQL ularni boshqa-boshqa ifoda deb ko'rib
    # "must appear in the GROUP BY clause" xatosini beradi. Yorliqni Python
    # tomonida yasash bu tuzoqni butunlay yo'q qiladi.
    by_assignee_stmt = _within(
        select(User.username, User.corporate_email, func.count())
        .select_from(EmploymentRequest)
        .outerjoin(User, User.id == EmploymentRequest.assigned_to)
        .where(base)
        .group_by(User.username, User.corporate_email),
        EmploymentRequest.submitted_at,
        start,
        end,
    )
    by_assignee: dict[str, int] = {}
    for username, email, n in (await db.execute(by_assignee_stmt)).all():
        by_assignee[username or email or "—"] = by_assignee.get(username or email or "—", 0) + n

    now = datetime.now(UTC)
    overdue_stmt = _within(
        select(func.count())
        .select_from(EmploymentRequest)
        .where(
            base,
            EmploymentRequest.due_at.is_not(None),
            EmploymentRequest.due_at < now,
            EmploymentRequest.closed_at.is_(None),
        ),
        EmploymentRequest.submitted_at,
        start,
        end,
    )
    overdue = (await db.execute(overdue_stmt)).scalar_one()

    # O'rtacha ko'rib chiqish vaqti — FAQAT yopilgan arizalar bo'yicha.
    # Yopilmaganlarni 0 deb qo'shsak ko'rsatkich sun'iy yaxshilanardi.
    closed_stmt = _within(
        select(
            func.count(),
            func.avg(
                func.extract("epoch", EmploymentRequest.closed_at - EmploymentRequest.submitted_at)
            ),
        )
        .select_from(EmploymentRequest)
        .where(base, EmploymentRequest.closed_at.is_not(None)),
        EmploymentRequest.submitted_at,
        start,
        end,
    )
    closed_n, avg_seconds = (await db.execute(closed_stmt)).one()

    total = sum(by_status.values())
    return {
        "date_field": t("report.requests_date_field"),
        "denominator": t("report.requests_denominator"),
        "total": total,
        "by_status": by_status,
        "by_assignee": by_assignee,
        "unassigned": by_assignee.get("—", 0),
        "overdue_open": overdue,
        "closed": closed_n,
        "avg_review_hours": (
            round(float(avg_seconds) / 3600, 1) if avg_seconds is not None else None
        ),
        "open_rate_pct": _pct(
            total - by_status.get(RequestStatus.CLOSED.value, 0), total
        ),
    }


# ── 2. Korxonalar (reja §12) ──────────────────────────────────────────────

async def companies_report(
    db: AsyncSession, *, date_from: date | None = None, date_to: date | None = None
) -> dict:
    """Korxonalar: so'rovlar, o'rinlar, yuborilgan nomzodlar, ish boshlaganlar.

    SANA MAYDONI HAR USTUN UCHUN BOSHQA va bu ataylab:
      - so'rovlar (ro'yxatlar): `candidate_lists.created_at`
      - o'rinlar: `jobs.created_at`
      - yuborilganlar: `applications.shared_at`
      - ish boshlaganlar: `applications.started_on`

    Nega bitta sana emas: mart oyida taqdim etilgan nomzod may oyida ishni
    boshlashi mumkin. Bitta sana bilan filtrlasak "may hisobotida ish
    boshlagan 0" chiqardi — hodisa bo'lgan, lekin boshqa oyda qayd etilgan.
    Har ustun O'Z hodisasi bo'yicha sanaladi va bu javobda yozilgan.
    """
    start, end = _range(date_from, date_to)

    lists_stmt = _within(
        select(CandidateList.company_id, func.count()).group_by(CandidateList.company_id),
        CandidateList.created_at,
        start,
        end,
    )
    lists_by_co = dict((await db.execute(lists_stmt)).all())

    seats_stmt = _within(
        select(Job.company_id, func.coalesce(func.sum(Job.headcount), 0))
        .where(Job.company_id.is_not(None))
        .group_by(Job.company_id),
        Job.created_at,
        start,
        end,
    )
    seats_by_co = dict((await db.execute(seats_stmt)).all())

    shared_stmt = _within(
        select(Job.company_id, func.count(func.distinct(Application.id)))
        .select_from(Application)
        .join(Job, Job.id == Application.job_id)
        .where(Job.company_id.is_not(None), Application.shared_at.is_not(None))
        .group_by(Job.company_id),
        Application.shared_at,
        start,
        end,
    )
    shared_by_co = dict((await db.execute(shared_stmt)).all())

    # Ish boshlash korxonasi — `started_company_id`, vakansiya korxonasi EMAS.
    # Talaba boshqa korxonada ishni boshlashi mumkin (masalan guruh ichidagi
    # boshqa yuridik shaxs), va hisobot HAQIQATNI ko'rsatishi kerak.
    started_stmt = _within(
        select(
            Application.started_company_id,
            func.count(func.distinct(Application.id)),
            func.count(func.distinct(Application.student_id)),
        )
        .where(Application.candidacy_status == CandidacyStatus.STARTED)
        .group_by(Application.started_company_id),
        Application.started_on,
        start.date() if start else None,
        end.date() if end else None,
    )
    started_rows = (await db.execute(started_stmt)).all()
    started_by_co = {r[0]: {"events": r[1], "students": r[2]} for r in started_rows}

    ids = {
        *lists_by_co, *seats_by_co, *shared_by_co, *started_by_co,
    } - {None}
    names = dict(
        (await db.execute(select(Company.id, Company.name).where(Company.id.in_(ids)))).all()
    ) if ids else {}

    rows = [
        {
            "company_id": str(cid),
            "company": names.get(cid, "—"),
            "requests": lists_by_co.get(cid, 0),
            "seats": int(seats_by_co.get(cid, 0)),
            "shared_candidacies": shared_by_co.get(cid, 0),
            "started_events": started_by_co.get(cid, {}).get("events", 0),
            "started_students": started_by_co.get(cid, {}).get("students", 0),
        }
        for cid in ids
    ]
    rows.sort(key=lambda r: (-r["started_events"], -r["shared_candidacies"], r["company"]))
    return {
        "date_field": {
            "requests": "candidate_lists.created_at",
            "seats": "jobs.created_at",
            "shared_candidacies": "applications.shared_at",
            "started": "applications.started_on",
        },
        "denominator": "har ustun O'Z hodisasi sanasi bo'yicha — ustunlar bir "
                       "xil to'plamdan olinmagan, foiz sifatida solishtirilmaydi",
        "rows": rows,
    }


# ── 3. Jarayon konversiyasi (reja §12) ────────────────────────────────────

async def funnel_report(
    db: AsyncSession, *, date_from: date | None = None, date_to: date | None = None
) -> dict:
    """Taklif → rozilik → taqdim etish → suhbat → ish boshlash.

    KOGORTA usuli: denominator — shu oraliqda TAKLIF QILINGAN nomzodliklar.
    Keyingi bosqichlar AYNAN SHU to'plam bo'yicha sanaladi, sanadan qat'i
    nazar. Shunda foizlar HAQIQIY konversiya bo'ladi.

    Muqobil usul ("har bosqichni o'z sanasi bilan sanash") foizlarni
    ma'nosiz qilardi: yanvarda taklif qilingan 100 kishi va martda ishni
    boshlagan 5 kishi BOSHQA odamlar, ularning nisbati konversiya emas.

    `INTERNAL` nomzodliklar kogortada YO'Q: `invited_at` bo'sh, ya'ni talabaga
    hech narsa aytilmagan (reja §8 — ichki tayyorlash jim).
    """
    start, end = _range(date_from, date_to)

    stmt = select(
        func.count(func.distinct(Application.id)).label("invited"),
        func.count(func.distinct(Application.student_id)).label("students"),
        func.count(
            func.distinct(case((_reached(CandidacyStatus.CONSENTED), Application.id)))
        ).label("consented"),
        func.count(
            func.distinct(case((_reached(CandidacyStatus.DECLINED), Application.id)))
        ).label("declined"),
        func.count(
            func.distinct(case((_reached(CandidacyStatus.SHARED), Application.id)))
        ).label("shared"),
        func.count(
            func.distinct(case((_reached(CandidacyStatus.INTERVIEW), Application.id)))
        ).label("interview"),
        func.count(
            func.distinct(case((_reached(CandidacyStatus.OFFERED), Application.id)))
        ).label("offered"),
        func.count(
            func.distinct(case((_reached(CandidacyStatus.STARTED), Application.id)))
        ).label("started"),
    ).where(Application.invited_at.is_not(None))
    stmt = _within(stmt, Application.invited_at, start, end)
    r = (await db.execute(stmt)).one()

    invited = r.invited
    stages = [
        {"stage": "INVITED", "count": invited, "pct_of_invited": _pct(invited, invited)},
        {"stage": "CONSENTED", "count": r.consented, "pct_of_invited": _pct(r.consented, invited)},
        {"stage": "DECLINED", "count": r.declined, "pct_of_invited": _pct(r.declined, invited)},
        {"stage": "SHARED", "count": r.shared, "pct_of_invited": _pct(r.shared, invited)},
        {"stage": "INTERVIEW", "count": r.interview, "pct_of_invited": _pct(r.interview, invited)},
        {"stage": "OFFERED", "count": r.offered, "pct_of_invited": _pct(r.offered, invited)},
        {"stage": "STARTED", "count": r.started, "pct_of_invited": _pct(r.started, invited)},
    ]
    return {
        "date_field": t("report.funnel_date_field"),
        "denominator": t("report.funnel_denominator"),
        "stage_source": t("report.funnel_stage_source"),
        "caveat": t("report.funnel_caveat"),
        # Reja §12: noyob talaba, nomzodlik va ish boshlash hodisalari ALOHIDA.
        "unique_students": r.students,
        "candidacies": invited,
        # Shu KOGORTADAN (sanadan qat'i nazar) ish boshlaganlar. `start_events`
        # deb atalmaydi: `unique_counts` da u "shu davrda ish boshlagan" —
        # bir xil kalit ikki ma'noda ekrandagi sonlarni chalkashtirardi.
        "cohort_started": r.started,
        "stages": stages,
    }


# ── 4. Talabalar bandligi (reja §12) ──────────────────────────────────────

async def students_report(db: AsyncSession, *, group_by: str = "program") -> dict:
    """Bandlik: yo'nalish / kurs / bitiruv yili bo'yicha.

    SANA FILTRI YO'Q va bu ataylab: bu HOLAT kesimi ("hozir nechta talaba
    band"), hodisa oqimi emas. Sana bilan filtrlansa "shu oraliqda holati
    o'zgargan talabalar" degan boshqa savolga javob bo'lardi.

    MANBA AJRATILGAN (reja §12): markaz tasdiqlagan joylashish
    (`SurveySource.PLACEMENT` — `STARTED` nomzodlikdan avtomatik) va
    talabaning O'ZI bildirgan bandlik alohida sanaladi. Ikkisi bir xil emas:
    o'zi bildirgani tekshirilmagan.
    """
    # Har talabaning ENG YANGI so'rovnomasi (append-only jadval).
    latest = (
        select(
            EmploymentSurvey.student_id,
            func.max(EmploymentSurvey.created_at).label("t"),
        )
        .group_by(EmploymentSurvey.student_id)
        .subquery()
    )
    newest = (
        select(EmploymentSurvey)
        .join(
            latest,
            and_(
                latest.c.student_id == EmploymentSurvey.student_id,
                latest.c.t == EmploymentSurvey.created_at,
            ),
        )
        .subquery()
    )

    parent = aliased(CatalogItem)
    # Yo'nalish/fakultet katalog ID'si bo'yicha guruhlanadi, nomi keyin SO'ROV
    # TILIDA qo'yiladi. Ilgari `name_uz` bo'yicha guruhlanardi va rus/ingliz
    # tilidagi xodim o'zbekcha nomlarni ko'rardi (bosh sahifa qamrovi esa
    # o'sha yo'nalishni inglizcha ko'rsatardi).
    if group_by == "faculty":
        # Fakultet — yo'nalishning OTA yozuvi (katalogda `parent_id`). Ota
        # belgilanmagan yo'nalish o'zi guruh bo'ladi: aks holda u "—" ga
        # tushib, fakultetlar yig'indisi talabalar sonidan kam chiqardi.
        label_col = func.coalesce(parent.id, CatalogItem.id)
        field = "catalog_items.parent_id (yo'q bo'lsa yo'nalishning o'zi)"
    elif group_by == "course_year":
        # Kurs HISOBLANADI (0023): cohort_year + joriy o'quv yili; 5 = bitirgan.
        label_col = func.coalesce(func.cast(Student.course_year, String), "—")
        field = "students.cohort_year (joriy kurs, 5 = bitirgan)"
    elif group_by == "graduation_year":
        label_col = func.coalesce(func.cast(Student.graduation_year, String), "—")
        field = "students.graduation_year"
    else:
        group_by = "program"
        label_col = Student.program_id
        field = "students.program_id (nomi so'rov tilida)"

    stmt = (
        select(
            label_col.label("label"),
            func.count(func.distinct(Student.id)).label("students"),
            func.count(
                func.distinct(
                    # O'zini o'zi band qilgan ham band (anketa 0022 `SELF_EMPLOYED` yozadi).
                    case((newest.c.status.in_(WORKING), Student.id))
                )
            ).label("employed"),
            func.count(
                func.distinct(
                    case(
                        (
                            and_(
                                newest.c.status.in_(WORKING),
                                newest.c.source == SurveySource.PLACEMENT.value,
                            ),
                            Student.id,
                        )
                    )
                )
            ).label("confirmed"),
            func.count(
                func.distinct(case((newest.c.status == "SEEKING", Student.id)))
            ).label("seeking"),
            func.count(
                func.distinct(case((newest.c.student_id.is_(None), Student.id)))
            ).label("no_survey"),
        )
        .select_from(Student)
        .outerjoin(newest, newest.c.student_id == Student.id)
        .where(Student.archived_at.is_(None))
        .group_by(label_col)
    )
    if group_by == "faculty":
        stmt = stmt.outerjoin(CatalogItem, CatalogItem.id == Student.program_id).outerjoin(
            parent, parent.id == CatalogItem.parent_id
        )

    result = (await db.execute(stmt)).all()
    catalog = group_by in ("program", "faculty")
    names: dict = {}
    if catalog:
        lang = request_language_or(None).value
        ids = {r.label for r in result} - {None}
        names = {
            c.id: c.label(lang)
            for c in (
                await db.execute(select(CatalogItem).where(CatalogItem.id.in_(ids)))
            ).scalars()
        } if ids else {}
    rows = []
    for r in result:
        rows.append(
            {
                "label": names.get(r.label, "—") if catalog else r.label,
                "students": r.students,
                "employed": r.employed,
                # Markaz tasdiqlagani — `employed` ning QISMI
                "employed_confirmed": r.confirmed,
                "employed_self_reported": r.employed - r.confirmed,
                "seeking": r.seeking,
                "no_survey": r.no_survey,
                "employment_rate_pct": _pct(r.employed, r.students),
            }
        )
    # Tartib — ko'rinadigan yorliq bo'yicha ("—" oxirida).
    rows.sort(key=lambda r: (r["label"] == "—", r["label"]))
    return {
        "group_by": group_by,
        # Yorliq QAYSI ustundan kelganini aytamiz: "3" degan yorliq kurs ham,
        # bitiruv yili ham bo'lishi mumkin va o'quvchi buni bilishi kerak.
        "group_field": field,
        "date_field": None,
        "denominator": t("report.students_denominator"),
        # employed_confirmed — `SurveySource.PLACEMENT`; qolgani o'zi bildirgan.
        "source_split": t("report.students_source_split"),
        "rows": rows,
    }


# ── Bosh sahifa: Bandlik / Alumni / Amaliyot (dekan varag'i) ─────────────────

async def course_overview(db: AsyncSession) -> dict:
    """Kurs kesimidagi umumiy ko'rinish: 1–4 kurs, bitirganlar, alumni, amaliyot.

    Bandlik sonlari `students_report(course_year)` bilan BIR XIL manbadan
    (bitta ta'rif: kim "band" — `WORKING`), shuning uchun hisobot sahifasi va
    bosh sahifa bir-biriga zid chiqmaydi. Amaliyot — talabaning ENG so'nggi
    amaliyoti emas, HAR amaliyot qatori: bir talabada bir nechta norma bo'lishi
    mumkin, lekin kurs doirasida bitta talaba bir marta sanaladi (distinct).
    """
    emp = await students_report(db, group_by="course_year")
    by_course = {r["label"]: r for r in emp["rows"]}

    practice: dict[int, dict] = {}
    # Bitta ifoda obyekti: `Student.course_year` har safar yangi bind-parametr beradi va
    # SELECT bilan GROUP BY "turli" ifoda bo'lib qolardi (GroupingError).
    course_expr = Student.course_year
    rows = (await db.execute(
        select(course_expr, StudentPractice.status, func.count(func.distinct(Student.id)))
        .join(StudentPractice, StudentPractice.student_id == Student.id)
        .where(Student.archived_at.is_(None))
        .group_by(course_expr, StudentPractice.status)
    )).all()
    for course, status, n in rows:
        if course is not None:
            practice.setdefault(int(course), {})[status] = n

    def pick(course: int) -> dict:
        r = by_course.get(str(course), {})
        pr = practice.get(course, {})
        total = r.get("students", 0)
        started = sum(pr.values())
        return {
            "course": course,
            "students": total,
            "employed": r.get("employed", 0),
            "seeking": r.get("seeking", 0),
            "employment_rate_pct": r.get("employment_rate_pct", 0),
            "practice": {
                "started": started,
                "active": pr.get("active", 0),
                "completed": pr.get("completed", 0),
                "failed": pr.get("failed", 0),
                "needs_location": pr.get("needs_location", 0),
                "not_started": max(0, total - started),
            },
        }

    alumni_total = by_course.get(str(GRADUATED), {}).get("students", 0)
    filled = await db.scalar(
        select(func.count())
        .select_from(AlumniProfile)
        .join(Student, Student.id == AlumniProfile.student_id)
        .where(
            Student.archived_at.is_(None),
            Student.course_year == GRADUATED,
            AlumniProfile.workplace != "",
        )
    )
    access = await db.scalar(
        select(func.count())
        .select_from(AlumniProfile)
        .join(Student, Student.id == AlumniProfile.student_id)
        .where(
            Student.archived_at.is_(None),
            Student.course_year == GRADUATED,
            AlumniProfile.access_granted.is_(True),
        )
    )
    return {
        "courses": [pick(c) for c in (1, 2, 3, 4)],
        "graduated": pick(GRADUATED),
        "alumni": {"total": alumni_total, "filled": filled or 0, "access": access or 0},
    }


# ── 5. Xodimlar (reja §12) ────────────────────────────────────────────────

async def staff_report(
    db: AsyncSession, *, date_from: date | None = None, date_to: date | None = None
) -> dict:
    """Xodimlar: biriktirilgan vazifalar, bajarish va kechikish.

    SANA MAYDONI: `submitted_at` — ariza biriktirilgan payt emas (u alohida
    saqlanmaydi), balki ariza kelgan payt. Bu chegara javobda yozilgan.
    """
    start, end = _range(date_from, date_to)
    now = datetime.now(UTC)

    stmt = _within(
        select(
            User.username,
            User.corporate_email,
            func.count().label("assigned"),
            func.count(case((EmploymentRequest.closed_at.is_not(None), 1))).label("closed"),
            func.count(
                case(
                    (
                        and_(
                            EmploymentRequest.due_at.is_not(None),
                            EmploymentRequest.closed_at.is_(None),
                            EmploymentRequest.due_at < now,
                        ),
                        1,
                    )
                )
            ).label("overdue"),
            func.avg(
                case(
                    (
                        EmploymentRequest.closed_at.is_not(None),
                        func.extract(
                            "epoch",
                            EmploymentRequest.closed_at - EmploymentRequest.submitted_at,
                        ),
                    )
                )
            ).label("avg_seconds"),
        )
        .select_from(EmploymentRequest)
        .join(User, User.id == EmploymentRequest.assigned_to)
        .where(EmploymentRequest.submitted_at.is_not(None))
        .group_by(User.username, User.corporate_email),
        EmploymentRequest.submitted_at,
        start,
        end,
    )
    rows = [
        {
            "staff": r.username or r.corporate_email,
            "assigned": r.assigned,
            "closed": r.closed,
            "open": r.assigned - r.closed,
            "overdue_open": r.overdue,
            "completion_pct": _pct(r.closed, r.assigned),
            "avg_close_hours": (
                round(float(r.avg_seconds) / 3600, 1) if r.avg_seconds is not None else None
            ),
        }
        for r in (await db.execute(stmt)).all()
    ]
    rows.sort(key=lambda r: (-r["overdue_open"], -r["assigned"]))
    return {
        "date_field": "employment_requests.submitted_at",
        "denominator": "xodimga BIRIKTIRILGAN va shu oraliqda yuborilgan arizalar",
        "caveat": "biriktirish PAYTI alohida saqlanmaydi — ariza kelgan sana "
                  "bo'yicha filtrlanadi",
        "rows": rows,
    }


# ── Noyob sanoq (reja §12 qabul mezoni) ───────────────────────────────────

async def unique_counts(
    db: AsyncSession, *, date_from: date | None = None, date_to: date | None = None
) -> dict:
    """Noyob talaba / nomzodlik / ish boshlash hodisalari — ALOHIDA.

    Reja §12 qabul mezoni: "bir talabani ikki ro'yxatga qo'shish noyob talaba
    sonini oshirmaydi". Shuning uchun ro'yxat a'zoligi bo'yicha ham noyob
    talaba sanaladi: ikki ro'yxatdagi bir talaba — BIR talaba.
    """
    start, end = _range(date_from, date_to)

    members = _within(
        select(
            func.count(func.distinct(CandidateListMember.student_id)),
            func.count(func.distinct(CandidateListMember.id)),
        ).where(CandidateListMember.removed_at.is_(None)),
        CandidateListMember.created_at,
        start,
        end,
    )
    uniq_students_in_lists, memberships = (await db.execute(members)).one()

    cand = _within(
        select(
            func.count(func.distinct(Application.student_id)),
            func.count(func.distinct(Application.id)),
        ).where(Application.invited_at.is_not(None)),
        Application.invited_at,
        start,
        end,
    )
    uniq_students_invited, candidacies = (await db.execute(cand)).one()

    started = _within(
        select(
            func.count(func.distinct(Application.student_id)),
            func.count(func.distinct(Application.id)),
        ).where(Application.candidacy_status == CandidacyStatus.STARTED),
        Application.started_on,
        start.date() if start else None,
        end.date() if end else None,
    )
    uniq_students_started, start_events = (await db.execute(started)).one()

    return {
        "denominator": t("report.unique_denominator"),
        "list_memberships": memberships,
        "unique_students_in_lists": uniq_students_in_lists,
        "candidacies": candidacies,
        "unique_students_invited": uniq_students_invited,
        "start_events": start_events,
        "unique_students_started": uniq_students_started,
    }


# ── 7. Pilot ko'rsatkichlari (12 haftalik reja, 1-bosqich) ────────────────
#
# Reja "boshlang'ich ko'rsatkichlarni o'lchash"ni talab qiladi va qabul
# mezoni aniq: "Hisobotdagi HAR RAQAM boshlang'ich yozuvlarga bog'langan;
# NOMA'LUM natijalar alohida".
#
# Shuning uchun bu yerdagi har o'lchov:
#   - qaysi jadval va ustundan olinganini javobning o'zida aytadi (`manba`),
#   - o'lchab bo'lmagan qatorlarni ALOHIDA sanaydi ("noma'lum"),
#   - bo'sh to'plamda 0 emas, `None` qaytaradi (qoida 2).

async def _shortlist_latency(db: AsyncSession, start, end) -> dict:
    """Vakansiya yaratilganidan BIRINCHI saralashgacha o'tgan vaqt.

    Manba: `jobs.created_at` -> o'sha vakansiyadagi eng erta
    `applications.ai_shortlisted_at`.

    NEGA `created_at`, `published_at` EMAS: koordinatorning ishi vakansiya
    tizimga kirgan paytdan boshlanadi. E'lon qilish esa saralashdan KEYIN
    bo'lishi ham mumkin.

    Saralanmagan vakansiyalar o'rtachaga KIRMAYDI — ular "noma'lum" deb
    alohida sanaladi. Aks holda ular 0 bo'lib o'rtachani pastga tortardi
    yoki cheksiz bo'lib yuqoriga.
    """
    first_shortlist = (
        select(
            Application.job_id.label("job_id"),
            func.min(Application.ai_shortlisted_at).label("first_at"),
        )
        .where(Application.ai_shortlisted_at.is_not(None))
        .group_by(Application.job_id)
        .subquery()
    )
    q = _within(
        select(
            func.count().label("total"),
            func.count(first_shortlist.c.first_at).label("measured"),
            func.percentile_cont(0.5)
            .within_group(
                func.extract("epoch", first_shortlist.c.first_at - Job.created_at)
            )
            .label("median_seconds"),
            func.percentile_cont(0.9)
            .within_group(
                func.extract("epoch", first_shortlist.c.first_at - Job.created_at)
            )
            .label("p90_seconds"),
        ).select_from(Job).outerjoin(first_shortlist, first_shortlist.c.job_id == Job.id),
        Job.created_at,
        start,
        end,
    )
    row = (await db.execute(q)).one()
    to_hours = lambda v: round(float(v) / 3600, 2) if v is not None else None  # noqa: E731
    return {
        "manba": "jobs.created_at -> min(applications.ai_shortlisted_at)",
        "vakansiyalar": row.total,
        "o_lchangan": row.measured,
        "noma_lum": row.total - row.measured,
        "mediana_soat": to_hours(row.median_seconds),
        "p90_soat": to_hours(row.p90_seconds),
    }


async def _employer_feedback(db: AsyncSession, start, end) -> dict:
    """Korxonaga TAQDIM ETILGAN nomzodlardan nechtasida fikr qayd etilgan.

    "Fikr" ikki manbadan biri:
      - nomzodlik SHARED dan KEYINGI bosqichga o'tgan (`status_events`);
      - korxona havolada "qiziqish" bosqan (`employer_access_logs`,
        `action = INTEREST`).

    Ikkalasi ALOHIDA ham ko'rsatiladi: birinchisi koordinator qo'li bilan,
    ikkinchisi korxonaning o'z amali. Ular bir xil emas va aralashtirilsa
    "korxona javob berdimi?" degan savolga javob yo'qoladi.

    4-bosqichdan: korxonaning tuzilgan FIKRI (`employer_feedback`) — uchinchi
    manba. Ta'rif ish joyidagi "korxona javobi kutilmoqda" bloki bilan BIR XIL.

    Javobsiz BEKOR QILINGAN nomzodlik (joriy holat `CANCELLED`) "fikr yo'q"
    ga ham, foiz denominatoriga ham KIRMAYDI — `bekor_qilingan` da alohida.
    Ish joyi uni kutmaydi (u faqat `SHARED` holatni ko'radi); bu yerda esa u
    "fikrsiz" bo'lib abadiy turardi va xodim tuzata olmaydigan son bo'lardi.
    """
    shared = _within(
        select(Application.id, Application.candidacy_status)
        .where(_reached(CandidacyStatus.SHARED)),
        Application.shared_at,
        start,
        end,
    ).subquery()

    after_shared = exists(
        select(StatusEvent.id).where(
            StatusEvent.entity_type == "application",
            StatusEvent.entity_id == shared.c.id,
            StatusEvent.new_status.in_(
                [
                    CandidacyStatus.INTERVIEW.value,
                    CandidacyStatus.OFFERED.value,
                    CandidacyStatus.STARTED.value,
                    CandidacyStatus.REJECTED.value,
                    CandidacyStatus.WITHDRAWN.value,
                ]
            ),
        )
    )
    interest = interest_shown(shared.c.id)
    feedback = exists(
        select(EmployerFeedback.id).where(EmployerFeedback.application_id == shared.c.id)
    )
    answered = after_shared | interest | feedback
    row = (
        await db.execute(
            select(
                func.count().label("shared"),
                func.count().filter(after_shared).label("stage_moved"),
                func.count().filter(interest).label("interest_clicked"),
                func.count().filter(feedback).label("feedback_sent"),
                func.count().filter(answered).label("any_feedback"),
                func.count().filter(
                    ~answered, shared.c.candidacy_status == CandidacyStatus.CANCELLED
                ).label("cancelled"),
            ).select_from(shared)
        )
    ).one()
    expected = row.shared - row.cancelled
    return {
        "manba": "status_events (SHARED dan keyingi bosqich) + employer_access_logs (INTEREST)"
                 " + employer_feedback",
        "taqdim_etilgan": row.shared,
        "bosqich_o_zgargan": row.stage_moved,
        "qiziqish_bosilgan": row.interest_clicked,
        "havola_fikri": row.feedback_sent,
        "fikr_bor": row.any_feedback,
        # Korxona javobidan OLDIN bekor qilingan — javob kutilmaydi.
        "bekor_qilingan": row.cancelled,
        # Fikrsiz qolganlar — ALOHIDA (qabul mezoni: noma'lum natijalar alohida).
        "fikr_yo_q": expected - row.any_feedback,
        # Denominator — javob KUTILGAN nomzodliklar (bekor qilinganlarsiz).
        "foiz": _pct(row.any_feedback, expected),
    }


async def _consent_integrity(db: AsyncSession, start, end) -> dict:
    """ROZILIKSIZ hujjat ochilishi — nol bo'lishi SHART.

    Har MUVAFFAQIYATLI yuklab olish uchun tekshiriladi: o'sha hujjat ID'si
    ochilish PAYTIDA kuchda bo'lgan va havola ro'yxatining korxonasiga
    tegishli rozilikning `allowed_document_ids` ro'yxatida bormi
    (`employer_link_service.DOWNLOAD_CONSENTED`). Bekor qilingandan keyingi
    ochilish — roziliksiz.

    Rad etilgan urinishlar ham sanaladi — ular qo'riqchi ISHLAYOTGANINING
    dalili. Nol rad etish "hammasi joyida" degani emas: hech kim
    urinmagan bo'lishi ham mumkin.
    """
    ok_downloads = select(func.count()).select_from(EmployerAccessLog).where(
        EmployerAccessLog.action == AccessAction.DOWNLOAD,
        SUCCEEDED,
    )
    total = (await db.execute(_within(ok_downloads, EmployerAccessLog.created_at, start, end))).scalar_one()
    uncovered = (
        await db.execute(
            _within(
                select(func.count())
                .select_from(EmployerAccessLog)
                .where(
                    EmployerAccessLog.action == AccessAction.DOWNLOAD,
                    SUCCEEDED,
                    ~DOWNLOAD_CONSENTED,
                ),
                EmployerAccessLog.created_at,
                start,
                end,
            )
        )
    ).scalar_one()
    denied = dict(
        (
            await db.execute(
                _within(
                    select(EmployerAccessLog.outcome, func.count())
                    .where(
                        EmployerAccessLog.action == AccessAction.DOWNLOAD,
                        ~SUCCEEDED,
                    )
                    .group_by(EmployerAccessLog.outcome),
                    EmployerAccessLog.created_at,
                    start,
                    end,
                )
            )
        ).all()
    )
    return {
        "manba": "employer_access_logs (DOWNLOAD) x consent_records (ochilish paytida kuchda,"
                 " ro'yxat korxonasi doirasida, allowed_document_ids)",
        "muvaffaqiyatli_ochilish": total,
        "roziliksiz_ochilish": uncovered,
        "rad_etilgan": denied,
    }


# ── 8. Saralash bosqichlari (12 haftalik reja, 6-bosqich) ────────────────

async def shortlisting_report(
    db: AsyncSession, *, date_from: date | None = None, date_to: date | None = None
) -> dict:
    """AI saralashidan natijagacha: har bosqich, xodim xulosasi, sabablar, suhbatlar.

    Oraliq — `applications.ai_shortlisted_at` (saralash hodisasi) bo'yicha
    KOGORTA: shu oraliqda saralangan nomzodlar keyin qayergacha yetgani,
    sanadan qat'i nazar (voronka bilan bir xil yondashuv).
    """
    start, end = _range(date_from, date_to)
    scored = (
        await db.execute(
            _within(select(func.count()).select_from(AIScoreCache),
                    AIScoreCache.updated_at, start, end)
        )
    ).scalar_one()
    cohort = _within(
        select(Application.id).where(Application.ai_shortlisted_at.is_not(None)),
        Application.ai_shortlisted_at, start, end,
    ).subquery()
    shortlisted = (await db.execute(select(func.count()).select_from(cohort))).scalar_one()

    stages = []
    for st in (CandidacyStatus.INVITED, CandidacyStatus.CONSENTED, CandidacyStatus.SHARED,
               CandidacyStatus.INTERVIEW, CandidacyStatus.OFFERED, CandidacyStatus.STARTED):
        n = (
            await db.execute(
                select(func.count()).select_from(cohort).where(
                    exists(select(StatusEvent.id).where(
                        StatusEvent.entity_type == "application",
                        StatusEvent.entity_id == cohort.c.id,
                        StatusEvent.new_status == st.value,
                    ))
                )
            )
        ).scalar_one()
        stages.append({"stage": st.value, "count": n, "pct_of_shortlisted": _pct(n, shortlisted)})

    # Xodimning OXIRGI xulosasi (3-bosqich) — AI tavsiyasining sifat signali.
    last_verdict = (
        select(AssessmentOverride.application_id, AssessmentOverride.status,
               func.row_number().over(
                   partition_by=AssessmentOverride.application_id,
                   order_by=AssessmentOverride.created_at.desc(),
               ).label("rn"))
        .where(AssessmentOverride.key == "verdict",
               AssessmentOverride.application_id.in_(select(cohort.c.id)))
        .subquery()
    )
    verdicts = dict(
        (await db.execute(
            select(last_verdict.c.status, func.count())
            .where(last_verdict.c.rn == 1).group_by(last_verdict.c.status)
        )).all()
    )
    reasons = dict(
        (await db.execute(
            _within(
                select(Application.outcome_reason_code, func.count())
                .where(Application.outcome_reason_code.is_not(None))
                .group_by(Application.outcome_reason_code),
                Application.outcome_recorded_at, start, end,
            )
        )).all()
    )
    employer_reasons = dict(
        (await db.execute(
            _within(
                select(EmployerFeedback.reason_code, func.count())
                .where(EmployerFeedback.decision == "REJECTED")
                .group_by(EmployerFeedback.reason_code),
                EmployerFeedback.created_at, start, end,
            )
        )).all()
    )
    interviews = dict(
        (await db.execute(
            _within(select(Interview.status, func.count()).group_by(Interview.status),
                    Interview.scheduled_at, start, end)
        )).all()
    )
    return {
        "date_field": "applications.ai_shortlisted_at (kogorta)",
        "denominator": "shu oraliqda AI saralagan nomzodliklar",
        "manba": {
            "ai_baholangan": "ai_score_cache (updated_at)",
            "bosqichlar": "status_events",
            "xodim_xulosasi": "assessment_overrides (key = verdict, oxirgisi)",
            "rad_sabablari": "applications.outcome_reason_code (outcome_recorded_at)",
            "korxona_rad_sabablari": "employer_feedback (decision = REJECTED)",
            "suhbatlar": "interviews (scheduled_at)",
        },
        "ai_baholangan": scored,
        "saralangan": shortlisted,
        "stages": stages,
        "xodim_xulosasi": {
            "SUITABLE": verdicts.get("SUITABLE", 0),
            "NEEDS_INFO": verdicts.get("NEEDS_INFO", 0),
            "NOT_SUITABLE": verdicts.get("NOT_SUITABLE", 0),
            # Xodim hali xulosa qo'ymagan — ALOHIDA (noma'lum natija).
            "xulosasiz": shortlisted - sum(verdicts.values()),
        },
        "rad_sabablari": [{"reason": k, "count": v} for k, v in sorted(reasons.items())],
        "korxona_rad_sabablari": [
            {"reason": k, "count": v} for k, v in sorted(employer_reasons.items())
        ],
        "suhbatlar": {st: interviews.get(st, 0)
                      for st in ("SCHEDULED", "DONE", "NO_SHOW", "CANCELLED")},
    }


async def _placements(db: AsyncSession, start, end) -> dict:
    """Ish boshlash — KIM TASDIQLAGANI bo'yicha (reja §12, 6-bosqich).

    "Tasdiqlangan" — markaz xodimi qayd etgan (`outcome_source = STAFF`).
    Korxona yoki talaba aytgani ham sanaladi, lekin ALOHIDA: ular
    tekshirilmagan.
    """
    rows = dict(
        (await db.execute(
            _within(
                select(func.coalesce(Application.outcome_source, "—"), func.count())
                .where(Application.candidacy_status == CandidacyStatus.STARTED)
                .group_by(Application.outcome_source),
                Application.started_on,
                start.date() if start else None, end.date() if end else None,
            )
        )).all()
    )
    return {
        "manba": "applications (candidacy_status = STARTED, outcome_source, started_on)",
        "jami": sum(rows.values()),
        "tasdiqlangan": rows.get("STAFF", 0),
        "korxona_aytgan": rows.get("EMPLOYER", 0),
        "talaba_aytgan": rows.get("STUDENT", 0),
        "manbasi_noma_lum": rows.get("—", 0),
    }


async def pilot_report(
    db: AsyncSession, *, date_from: date | None = None, date_to: date | None = None
) -> dict:
    """Pilot ko'rsatkichlari — BOSHLANG'ICH o'lchov va keyingi taqqoslash.

    Bir xil funksiya ikki maqsadga xizmat qiladi: pilot boshlanishidan
    oldin chaqirilsa "boshlang'ich", keyin chaqirilsa "joriy" holat.
    Taqqoslash shu sababli ADOLATLI bo'ladi — ikki xil hisoblash usuli
    emas, bitta usul ikki sanada.
    """
    start, end = _range(date_from, date_to)
    return {
        "oraliq": {"dan": date_from.isoformat() if date_from else None,
                   "gacha": date_to.isoformat() if date_to else None},
        "saralash_vaqti": await _shortlist_latency(db, start, end),
        "korxona_fikri": await _employer_feedback(db, start, end),
        "rozilik_yaxlitligi": await _consent_integrity(db, start, end),
        "joylashish": await _placements(db, start, end),
        "voronka": await funnel_report(db, date_from=date_from, date_to=date_to),
    }


# ── Umumiy hisobot (0025, tashkilot) ─────────────────────────────────────

async def summary_report(
    db: AsyncSession, *, date_from: date | None = None, date_to: date | None = None
) -> dict:
    """Rahbar uchun BITTA jadval: davr bo'yicha bo'lim faoliyati.

    Universitet rahbariyatiga beriladigan oylik/choraklik hisobot uchun:
    ilgari buning uchun yettita hisobotni alohida ochib, sonlarni qo'lda
    yig'ish kerak edi.

    Har qator: bo'lim, ko'rsatkich kodi, yorliq (so'rov tilida), qiymat.
    "Hozir" ko'rsatkichlari sanaga bog'liq emas va yorlig'ida aytiladi.

    NOMZODLIKLAR — DAVR HODISALARI, voronka kogortasi EMAS: "shu oyda nima
    bo'ldi" degan savol. Taklif (`invited_at`) va ish boshlash (`started_on`)
    `unique_counts` dan; taqdim etish, suhbat va taklif — shu bosqichga
    davrda O'TGAN nomzodliklar (`status_events.created_at`). Ilgari bu
    qatorlar voronkadan (shu davrda TAKLIF QILINGANLAR kogortasi) olinardi:
    aprelda taklif qilinib mayda ishga kirgan talaba may hisobotida "Ish
    boshlagan = 0" bo'lib chiqardi. Bandlik — `students_report` dan.
    """
    start, end = _range(date_from, date_to)
    now = datetime.now(UTC)
    req = EmploymentRequest
    open_req = req.status.not_in((RequestStatus.CLOSED, RequestStatus.DRAFT))

    received = (await db.execute(_within(
        select(func.count()).select_from(req).where(req.submitted_at.is_not(None)),
        req.submitted_at, start, end,
    ))).scalar_one()
    closed, close_secs = (await db.execute(_within(
        select(
            func.count(),
            func.avg(func.extract("epoch", req.closed_at - req.submitted_at)),
        ).where(req.closed_at.is_not(None), req.submitted_at.is_not(None)),
        req.closed_at, start, end,
    ))).one()
    open_now, overdue_now = (await db.execute(
        select(
            func.count(),
            func.count(case((and_(req.due_at.is_not(None), req.due_at < now), 1))),
        ).select_from(req).where(open_req)
    )).one()

    counts = await unique_counts(db, date_from=date_from, date_to=date_to)
    # Bosqichga davrda O'TGAN nomzodliklar: qayta urinishda bir nomzodlikda
    # ikki hodisa bo'lishi mumkin — nomzodlik BIR marta sanaladi.
    moved = dict((await db.execute(_within(
        select(StatusEvent.new_status, func.count(func.distinct(StatusEvent.entity_id)))
        .where(
            StatusEvent.entity_type == "application",
            StatusEvent.new_status.in_(("SHARED", "INTERVIEW", "OFFERED")),
        )
        .group_by(StatusEvent.new_status),
        StatusEvent.created_at, start, end,
    ))).all())
    students = await students_report(db, group_by="program")
    total_students = sum(r["students"] for r in students["rows"])
    employed = sum(r["employed"] for r in students["rows"])

    lists_shared = (await db.execute(_within(
        select(func.count()).select_from(CandidateList).where(CandidateList.shared_at.is_not(None)),
        CandidateList.shared_at, start, end,
    ))).scalar_one()

    staff_total, staff_2fa, staff_seen = (await db.execute(
        select(
            func.count(),
            func.count(User.totp_enabled_at),
            func.count(case((User.last_login_at >= now - timedelta(days=30), 1))),
        ).where(User.role != UserRole.STUDENT, User.is_active.is_(True))
    )).one()

    asked = (await db.execute(_within(
        select(func.count()).select_from(Approval), Approval.created_at, start, end,
    ))).scalar_one()
    decided = dict((await db.execute(_within(
        select(Approval.status, func.count())
        .where(Approval.decided_at.is_not(None))
        .group_by(Approval.status),
        Approval.decided_at, start, end,
    ))).all())
    decide_secs = (await db.execute(_within(
        select(func.avg(func.extract("epoch", Approval.decided_at - Approval.created_at)))
        .where(Approval.status.in_((ApprovalStatus.APPROVED.value, ApprovalStatus.REJECTED.value))),
        Approval.decided_at, start, end,
    ))).scalar_one()
    pending_now = (await db.execute(
        select(func.count()).select_from(Approval)
        .where(Approval.status == ApprovalStatus.PENDING.value)
    )).scalar_one()

    def hours(secs) -> float | None:
        return round(float(secs) / 3600, 1) if secs is not None else None

    data = [
        ("requests", "received", received),
        ("requests", "closed", closed),
        ("requests", "avg_close_hours", hours(close_secs)),
        ("requests", "open_now", open_now),
        ("requests", "overdue_now", overdue_now),
        ("candidacies", "invited", counts["candidacies"]),
        ("candidacies", "shared", moved.get("SHARED", 0)),
        ("candidacies", "interview", moved.get("INTERVIEW", 0)),
        ("candidacies", "offered", moved.get("OFFERED", 0)),
        ("candidacies", "started", counts["start_events"]),
        ("candidacies", "lists_shared", lists_shared),
        ("employment", "students_now", total_students),
        ("employment", "employed_now", employed),
        ("employment", "employment_rate_now", _pct(employed, total_students)),
        ("approvals", "requested", asked),
        ("approvals", "approved", decided.get(ApprovalStatus.APPROVED.value, 0)),
        ("approvals", "rejected", decided.get(ApprovalStatus.REJECTED.value, 0)),
        ("approvals", "avg_decision_hours", hours(decide_secs)),
        ("approvals", "pending_now", pending_now),
        ("staff", "active_now", staff_total),
        ("staff", "with_2fa_now", staff_2fa),
        ("staff", "seen_30d", staff_seen),
    ]
    return {
        # Kalit ham ekranda chiqadi — u ham so'rov tilida (bo'lim nomi).
        "date_field": {
            t(f"summary.section_{sec}"): t(f"summary.date_{sec}")
            for sec in ("requests", "candidacies", "approvals")
        },
        "denominator": t("summary.denominator"),
        "rows": [
            {
                "section": t(f"summary.section_{sec}"),
                "key": f"{sec}.{key}",
                "label": t(f"summary.{sec}_{key}"),
                "value": value,
            }
            for sec, key, value in data
        ],
    }
