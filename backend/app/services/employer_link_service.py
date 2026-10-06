"""Korxona uchun muddatli havola — parolsiz, lekin qat'iy tekshiruvli (reja §10).

Korxona uchun to'liq akkaunt tizimi birinchi relizga kirmaydi (reja §3), shu
havola yetarli. Lekin "parolsiz" degani "tekshiruvsiz" degani EMAS — bu modul
butunlay shu farq ustiga qurilgan.

ASOSIY QOIDA: **har bir amal** (ko'rish, yuklab olish, qiziqish bildirish)
to'rt narsani QAYTADAN tekshiradi:

  1. havola o'zi (mavjud, muddati o'tmagan, bekor qilinmagan);
  2. nomzodning ro'yxatdagi a'zoligi (olib tashlanmagan);
  3. nomzodlikning TAQDIM ETILGAN holati;
  4. talabaning HOZIRGI roziligi.

Bir marta tekshirib "keyin ishonaverish" bu yerda eng xavfli naqsh bo'lardi:
talaba roziligini bekor qilgandan keyin ham havola ishlab turardi.

TOKEN: `secrets.token_urlsafe(32)` — 256 bit entropiya. Bazada faqat SHA-256
xeshi saqlanadi, xom token FAQAT yaratilgan paytda bir marta qaytariladi.
Auditga va jurnalga token XOM KO'RINISHDA YOZILMAYDI (reja §10) — faqat
havola ID'si va `token_prefix`.

HAVOLA TOKENI KORXONANI AUTENTIFIKATSIYA QILMAYDI. Jurnal "havola ochildi"
degan hodisani yozadi, "falonchi HR ko'rdi" degani emas. Bu javob payloadida
ham aniq yozilgan, chunki hisobotда noto'g'ri talqin qilinishi oson.
"""
from __future__ import annotations

import hashlib
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import String, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import audit
from app.core.config import settings
from app.models.company import EmployerAccessLink, EmployerAccessLog
from app.models.document import StudentDocument
from app.models.enums import AccessAction, CandidacyStatus, DocStatus, DocType, ListStatus
from app.models.placement import CandidateList, CandidateListMember, ConsentRecord
from app.models.student import Student
from app.models.user import User
from app.services import candidate_list_service, consent_service

logger = logging.getLogger("ttpu.employer_link")

# Korxonaga KO'RSATILADIGAN nomzodlik holatlari. `CONSENTED` YO'Q: rozilik
# berilgan, lekin xodim hali taqdim etmagan nomzod korxonaga ko'rinmasligi
# kerak — taqdim etish qarori xodimда (reja §8).
_VISIBLE = (
    CandidacyStatus.SHARED,
    CandidacyStatus.INTERVIEW,
    CandidacyStatus.OFFERED,
    CandidacyStatus.STARTED,
)

# Muvaffaqiyatli urinish — `record()` shuni yozadi.
OUTCOME_OK = "ok"
# Hisobotlar uchun YAGONA shart. Ilgari hisobot muvaffaqiyatni `outcome IS NULL`
# deb qidirardi, `record()` esa "ok" yozardi: yuklab olishlar "rad etilgan"
# bo'lib sanalar, "roziliksiz ochilish" KPI'si esa HAR DOIM 0 edi (E2E, 2026-09-30).
# NULL — eski qatorlar uchun.
SUCCEEDED = or_(EmployerAccessLog.outcome.is_(None), EmployerAccessLog.outcome == OUTCOME_OK)


def interest_shown(application_id):
    """Korxona AYNAN SHU nomzodlikka qiziqish bildirganmi — hisobotlar va ish
    joyi uchun YAGONA shart (`application_id` — tashqi so'rov ustuni).

    Ilgari uch joyda faqat talaba ID'si solishtirilardi: rad etilgan urinish
    (`no_active_consent` va h.k. ham jurnalga yoziladi) va talaba taqdim
    etilgan BOSHQA korxonaning bosishi ham shu nomzodlikka "javob" bo'lib
    sanalardi. Endi: muvaffaqiyatli `INTEREST`, va havola shu nomzodlik a'zo
    bo'lgan ro'yxatniki.
    """
    return exists(
        select(EmployerAccessLog.id)
        .join(EmployerAccessLink, EmployerAccessLink.id == EmployerAccessLog.access_link_id)
        .join(
            CandidateListMember,
            CandidateListMember.candidate_list_id == EmployerAccessLink.candidate_list_id,
        )
        .where(
            EmployerAccessLog.action == AccessAction.INTEREST,
            SUCCEEDED,
            CandidateListMember.candidacy_id == application_id,
            EmployerAccessLog.target_id == func.cast(CandidateListMember.student_id, String),
        )
    )


# Yuklab olingan hujjat (`EmployerAccessLog`, tashqi so'rovda) ochilish PAYTIDA
# va havola ro'yxatining KORXONASI uchun kuchda bo'lgan rozilik bilan
# qoplanganmi. Ilgari istalgan rozilik qatori yetardi — bekor qilingandan
# keyingi yoki boshqa korxonaga berilgan rozilik ham "roziliksiz ochilish"
# ni yashirardi. Doira — `consent_service.active_for` bilan bir xil (qaror U).
DOWNLOAD_CONSENTED = exists(
    select(ConsentRecord.id)
    .select_from(EmployerAccessLink)
    .join(CandidateList, CandidateList.id == EmployerAccessLink.candidate_list_id)
    .where(
        EmployerAccessLink.id == EmployerAccessLog.access_link_id,
        # `allowed_document_ids` — JSONB massiv: `@>` "shu ID ro'yxatda bormi".
        ConsentRecord.allowed_document_ids.op("@>")(
            func.jsonb_build_array(EmployerAccessLog.target_id)
        ),
        ConsentRecord.granted_at <= EmployerAccessLog.created_at,
        or_(
            ConsentRecord.revoked_at.is_(None),
            ConsentRecord.revoked_at > EmployerAccessLog.created_at,
        ),
        consent_service._scope_filter(CandidateList.company_id, CandidateList.job_id),
    )
)

# Rad etish sabablari — jurnalga yoziladi (`EmployerAccessLog.outcome`).
# Bloklangan urinish ham hodisa: "kim nimaga urindi" savoliga javob kerak.
DENY_LINK = "link_invalid"
DENY_EXPIRED = "link_expired"
DENY_REVOKED = "link_revoked"
DENY_NOT_MEMBER = "not_a_member"
DENY_NOT_SHARED = "not_shared"
DENY_NO_CONSENT = "no_active_consent"
DENY_DOC_NOT_ALLOWED = "document_not_in_consent"
DENY_DOC_NOT_VERIFIED = "document_not_staff_verified"
DENY_DOC_WRONG_OWNER = "document_belongs_to_another_student"


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


# ── Xodim tomoni: yaratish, rotatsiya, bekor qilish ───────────────────────

async def issue(
    db: AsyncSession,
    officer: User,
    clist: CandidateList,
    *,
    ttl_days: int | None = None,
    rotated_from: EmployerAccessLink | None = None,
    ip: str | None = None,
) -> tuple[EmployerAccessLink, str]:
    """Havola yaratadi va (yozuv, XOM TOKEN) qaytaradi.

    Xom token FAQAT shu qaytishda mavjud — boshqa hech qayerda saqlanmaydi.
    Chaqiruvchi uni foydalanuvchiga bir marta ko'rsatishi kerak.
    """
    if clist.status is not ListStatus.SHARED:
        # Taqdim etilmagan ro'yxat uchun havola berish "hali qaror
        # qabul qilinmagan" nomzodlarni korxonaga ochib qo'yardi.
        raise HTTPException(
            status_code=409,
            detail="Havola faqat TAQDIM ETILGAN ro'yxat uchun beriladi",
        )

    active = (
        await db.execute(
            select(func.count())
            .select_from(EmployerAccessLink)
            .where(
                EmployerAccessLink.candidate_list_id == clist.id,
                EmployerAccessLink.revoked_at.is_(None),
                EmployerAccessLink.expires_at > datetime.now(UTC),
            )
        )
    ).scalar_one()
    if active >= settings.EMPLOYER_LINK_MAX_ACTIVE:
        raise HTTPException(
            status_code=409,
            detail=f"Bu ro'yxatda {active} ta faol havola bor "
                   f"(chegara {settings.EMPLOYER_LINK_MAX_ACTIVE}) — "
                   "avval eskisini bekor qiling",
        )

    raw = secrets.token_urlsafe(32)
    link = EmployerAccessLink(
        candidate_list_id=clist.id,
        token_hash=_hash(raw),
        # Prefiks SIR EMAS va tokenning O'ZI emas: UI'da havolalarni ajratish
        # uchun. Token 43+ belgidan iborat, 12 belgi uni tiklashga yaramaydi.
        token_prefix=raw[:12],
        expires_at=datetime.now(UTC)
        + timedelta(days=ttl_days or settings.EMPLOYER_LINK_TTL_DAYS),
        rotated_from_id=rotated_from.id if rotated_from else None,
        created_by=officer.id,
    )
    db.add(link)
    await db.flush()
    await db.refresh(link, ["created_at", "updated_at"])
    audit.record(
        db,
        action="employer_link.issue",
        actor=officer,
        target_type="candidate_list",
        target_id=clist.id,
        # DIQQAT: XOM TOKEN AUDITGA YOZILMAYDI (reja §10). Faqat havola ID'si
        # va prefiks — ular bilan havolani aniqlash mumkin, ochish mumkin emas.
        meta={"link_id": str(link.id), "prefix": link.token_prefix},
        ip=ip,
    )
    return link, raw


async def rotate(
    db: AsyncSession,
    officer: User,
    link: EmployerAccessLink,
    *,
    ttl_days: int | None = None,
    ip: str | None = None,
) -> tuple[EmployerAccessLink, str]:
    """Eskisini bekor qilib, yangisini beradi. Zanjir `rotated_from_id` da.

    Rotatsiya bekor qilishdan FARQ QILADI: korxona ishlashni davom ettiradi,
    faqat yangi havola bilan. Eski havola darhol o'ladi — aks holda
    rotatsiyaning ma'nosi qolmasdi.
    """
    clist = await candidate_list_service.get_or_404(db, link.candidate_list_id)
    await revoke(db, officer, link, reason="rotated", ip=ip)
    return await issue(
        db, officer, clist, ttl_days=ttl_days, rotated_from=link, ip=ip
    )


async def revoke(
    db: AsyncSession,
    officer: User,
    link: EmployerAccessLink,
    *,
    reason: str = "manual",
    ip: str | None = None,
) -> EmployerAccessLink:
    if link.revoked_at is not None:
        return link
    link.revoked_at = datetime.now(UTC)
    link.revoked_by = officer.id
    await db.flush()
    audit.record(
        db,
        action="employer_link.revoke",
        actor=officer,
        target_type="candidate_list",
        target_id=link.candidate_list_id,
        meta={"link_id": str(link.id), "reason": reason},
        ip=ip,
    )
    return link


async def list_links(
    db: AsyncSession, list_id: uuid.UUID
) -> list[EmployerAccessLink]:
    return list(
        (
            await db.execute(
                select(EmployerAccessLink)
                .where(EmployerAccessLink.candidate_list_id == list_id)
                .order_by(EmployerAccessLink.created_at.desc())
            )
        ).scalars()
    )


async def logs_for(
    db: AsyncSession, link_id: uuid.UUID, *, limit: int = 100
) -> list[EmployerAccessLog]:
    return list(
        (
            await db.execute(
                select(EmployerAccessLog)
                .where(EmployerAccessLog.access_link_id == link_id)
                .order_by(EmployerAccessLog.created_at.desc())
                .limit(limit)
            )
        ).scalars()
    )


# ── Korxona tomoni: har amalda qayta tekshiruv ────────────────────────────

def record(
    db: AsyncSession,
    link: EmployerAccessLink,
    action: AccessAction,
    *,
    target_type: str | None = None,
    target_id: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    outcome: str | None = None,
) -> None:
    """Jurnalga yozadi — MUVAFFAQIYATLI ham, BLOKLANGAN urinish ham.

    Commit QILMAYDI: chaqiruvchining tranzaksiyasiga qo'shiladi (`audit.record`
    bilan bir xil naqsh). Jurnal "havola ochildi" hodisasini yozadi — aniq HR
    shaxsining ko'rganini TASDIQLAMAYDI (reja §10).
    """
    db.add(
        EmployerAccessLog(
            access_link_id=link.id,
            action=action,
            target_type=target_type,
            target_id=target_id,
            ip=ip,
            user_agent=(user_agent or "")[:512] or None,
            outcome=outcome or OUTCOME_OK,
        )
    )


async def resolve(db: AsyncSession, raw_token: str) -> EmployerAccessLink:
    """Xom tokendan havolani topadi va HOLATINI tekshiradi.

    Muddati o'tgan / bekor qilingan havola uchun **410 Gone** qaytariladi,
    mavjud bo'lmagani uchun **404**. Farq qilishdan xavf yo'q: tokenni
    ko'rgan odam uni allaqachon bilgan, ya'ni "bu token bir vaqtda ishlagan"
    degan ma'lumot unga yangilik emas. Buning o'rniga korxona nima
    qilishi kerakligini ANIQ biladi (yangi havola so'rash).
    """
    # Korxona va vakansiya munosabatlari SHU YERDA yuklanadi: javob ularning
    # nomlarini o'qiydi va async sessiyada lazy load `MissingGreenlet` beradi.
    link = (
        await db.execute(
            select(EmployerAccessLink)
            .options(
                selectinload(EmployerAccessLink.candidate_list).selectinload(
                    CandidateList.company
                ),
                selectinload(EmployerAccessLink.candidate_list).selectinload(
                    CandidateList.job
                ),
            )
            .where(EmployerAccessLink.token_hash == _hash(raw_token))
        )
    ).scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=404, detail="@employer.link_not_found")
    if link.revoked_at is not None:
        record(db, link, AccessAction.VIEW, outcome=DENY_REVOKED)
        await db.commit()
        raise HTTPException(status_code=410, detail="@employer.link_revoked")
    if link.candidate_list.status is ListStatus.CLOSED:
        # Ro'yxat yopilgan — havolasi ham yopiq. Ilgari `close()` havolaga
        # tegmasdi va yopilgan ro'yxat muddati tugaguncha nomzodlarni
        # (shaxsiy ma'lumot) ko'rsataverardi.
        record(db, link, AccessAction.VIEW, outcome=DENY_REVOKED)
        await db.commit()
        raise HTTPException(status_code=410, detail="@employer.link_revoked")
    if link.expires_at <= datetime.now(UTC):
        record(db, link, AccessAction.VIEW, outcome=DENY_EXPIRED)
        await db.commit()
        raise HTTPException(status_code=410, detail="@employer.link_expired")
    return link


async def _member_or_deny(
    db: AsyncSession, link: EmployerAccessLink, student_id: uuid.UUID
) -> tuple[CandidateListMember | None, str | None]:
    """A'zolik + taqdim etish holati. `(a\'zo, rad_sababi)`.

    `removed_at IS NULL` filtri SO'ROVDA, Python'da emas. Olib tashlangan
    a'zolik DELETE qilinmaydi — u tarix bo'lib qoladi (reja §8) — va shu
    talaba ro'yxatga QAYTA qo'shilishi mumkin. Ya'ni (ro'yxat, talaba)
    juftligida bir nechta qator bo'ladi va filtrsiz `scalar_one_or_none()`
    `MultipleResultsFound` bilan portlab, korxonaning BUTUN sahifasini 500
    qilardi (tashqi tekshiruv topilmasi).

    Bazadagi `uq_list_member_active` (qismli UNIQUE, `WHERE removed_at IS
    NULL`) bu yerda YETARLI EMAS: u ikki FAOL qatorni to'xtatadi, lekin
    "olib tashlangan + faol" juftligiga ruxsat beradi — nuqson aynan
    shundan chiqadi.
    """
    member = (
        await db.execute(
            select(CandidateListMember)
            .options(
                selectinload(CandidateListMember.candidacy),
                selectinload(CandidateListMember.student),
            )
            .where(
                CandidateListMember.candidate_list_id == link.candidate_list_id,
                CandidateListMember.student_id == student_id,
                CandidateListMember.removed_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if member is None:
        return None, DENY_NOT_MEMBER
    if member.candidacy is None or member.candidacy.candidacy_status not in _VISIBLE:
        return member, DENY_NOT_SHARED
    return member, None


async def visible_candidates(
    db: AsyncSession, link: EmployerAccessLink
) -> list[dict]:
    """Korxona KO'RADIGAN nomzodlar — rozilik bilan cheklangan maydonlar.

    Rozilik HAR SO'ROVDA qaytadan o'qiladi. A'zolik holatiga ishonilmaydi:
    talaba roziligini bekor qilgan bo'lishi mumkin va nomzodlik `SHARED` da
    qolib ketardi.
    """
    clist = link.candidate_list
    members = [
        m
        for m in (
            await db.execute(
                select(CandidateListMember)
                .options(
                    selectinload(CandidateListMember.candidacy),
                    # Talabaning yo'nalishi va ko'nikmalari javobga kiradi —
                    # ular ham eager yuklanishi kerak.
                    selectinload(CandidateListMember.student).selectinload(
                        Student.program
                    ),
                    selectinload(CandidateListMember.student).selectinload(
                        Student.skills
                    ),
                )
                .where(
                    CandidateListMember.candidate_list_id == clist.id,
                    CandidateListMember.removed_at.is_(None),
                )
            )
        ).scalars()
        if m.candidacy is not None and m.candidacy.candidacy_status in _VISIBLE
    ]
    consents = await consent_service.active_for_many(
        db,
        [m.student_id for m in members],
        company_id=clist.company_id,
        job_id=clist.job_id,
    )

    # Korxonaning O'Z fikri va kelishilgan suhbat (4-bosqich): korxona nima
    # yuborganini va qachon kutilayotganini ko'radi — telefon qilib so'ramaydi.
    from app.services import hiring_service

    app_ids = [m.candidacy.id for m in members]
    feedback = await hiring_service.latest_feedback(db, app_ids)
    interviews = await hiring_service.interviews_for(db, app_ids)

    out: list[dict] = []
    for m in members:
        consent = consents.get(m.student_id)
        if consent is None:
            # Roziligi bekor qilingan nomzod ro'yxatdan TUSHADI (reja §10
            # qabul mezoni). Uning o'rniga "rozilik bekor qilindi" deb ham
            # yozmaymiz — bu ham ma'lumot.
            continue
        st = m.student
        payload = consent_service.filter_for_employer(
            {
                "name": f"{st.first_name} {st.last_name}",
                "student_id_number": st.student_id_number,
                "program": st.program.name_uz if st.program else None,
                "current_gpa": float(st.current_gpa) if st.current_gpa is not None else None,
                "graduation_year": st.graduation_year,
                "language_level": (
                    st.language_level.value if st.language_level else None
                ),
                "verified_skills": [s.skill_name for s in st.skills if s.is_verified],
            },
            consent,
        )
        payload["student_id"] = str(st.id)
        # Hujjatlar: FAQAT rozilikda aniq sanab o'tilganlari. v1 rozilik matni
        # hujjatlarni QOPLAMAYDI, ya'ni bu ro'yxat odatda BO'SH bo'ladi —
        # reja §10: "Birinchi relizda roziliksiz asl CV'ni ochma".
        payload["documents"] = await _allowed_documents(db, st.id, consent)
        last = (feedback.get(m.candidacy.id) or [None])[0]
        payload["feedback"] = (
            {"decision": last.decision, "created_at": last.created_at.isoformat()}
            if last else None
        )
        upcoming = [iv for iv in interviews.get(m.candidacy.id, []) if iv.status == "SCHEDULED"]
        payload["interview"] = (
            {
                "scheduled_at": upcoming[0].scheduled_at.isoformat(),
                "format": upcoming[0].format,
                "location": upcoming[0].location,
            }
            if upcoming else None
        )
        out.append(payload)
    return out


async def _allowed_documents(
    db: AsyncSession, student_id: uuid.UUID, consent
) -> list[dict]:
    allowed = [x for x in (consent.allowed_document_ids or []) if x]
    if not allowed:
        return []
    try:
        ids = [uuid.UUID(x) for x in allowed]
    except (ValueError, TypeError):
        logger.warning("rozilik %s: allowed_document_ids buzuq", consent.id)
        return []
    docs = (
        await db.execute(
            select(StudentDocument).where(
                StudentDocument.id.in_(ids),
                # Hujjat AYNAN shu talabaga tegishli bo'lishi shart: rozilikka
                # boshqa talabaning hujjat ID'si yozilgan bo'lsa ochilmaydi.
                StudentDocument.student_id == student_id,
                # Faqat XODIM tasdiqlagan hujjat. `AI_VERIFIED` o'zi yetarli
                # emas — AI avtomatik tasdiqlagan hujjatda `verified_by` bo'sh
                # qoladi. Qaror I: korxonaga faqat xodim tasdiqlagan ma'lumot.
                StudentDocument.status == DocStatus.AI_VERIFIED,
                StudentDocument.verified_by.is_not(None),
                # `StudentDocument.is_shareable` bilan BIR XIL (0022).
                StudentDocument.doc_type != DocType.EMPLOYMENT_PROOF,
            )
        )
    ).scalars()
    return [
        {"id": str(d.id), "doc_type": d.doc_type.value, "content_type": d.content_type}
        for d in docs
    ]


async def candidate_access(
    db: AsyncSession, link: EmployerAccessLink, student_id: uuid.UUID
):
    """Korxona SHU nomzodga murojaat qila oladimi? `(rozilik, rad_sababi)`.

    Uchta tekshiruv BITTA joyda: a'zolik, taqdim etish holati va JORIY
    rozilik. Har bir korxona yo'li (ko'rish, yuklab olish, qiziqish) shu
    funksiyadan o'tadi — aks holda uchta yo'lda uchta nusxa paydo bo'lardi va
    to'rtinchi yo'l qo'shilganda biri unutilardi.
    """
    _member, consent, deny = await _access(db, link, student_id)
    return consent, deny


async def member_access(
    db: AsyncSession, link: EmployerAccessLink, student_id: uuid.UUID
) -> tuple[CandidateListMember | None, str | None]:
    """`candidate_access` bilan BIR XIL tekshiruv, lekin a'zoni qaytaradi —
    korxona fikri nomzodlikka (`member.candidacy`) bog'lanadi (4-bosqich)."""
    member, _consent, deny = await _access(db, link, student_id)
    return member, deny


async def _access(db: AsyncSession, link: EmployerAccessLink, student_id: uuid.UUID):
    """`(a'zo, rozilik, rad_sababi)` — barcha korxona yo'llarining YAGONA tekshiruvi."""
    member, deny = await _member_or_deny(db, link, student_id)
    if deny is not None:
        return None, None, deny
    clist = link.candidate_list
    consent = await consent_service.active_for(
        db, student_id, company_id=clist.company_id, job_id=clist.job_id
    )
    if consent is None:
        return None, None, DENY_NO_CONSENT
    return member, consent, None


async def document_or_deny(
    db: AsyncSession,
    link: EmployerAccessLink,
    student_id: uuid.UUID,
    document_id: uuid.UUID,
) -> tuple[StudentDocument | None, str | None]:
    """Yuklab olish uchun hujjat. `(hujjat, rad_sababi)`.

    To'rtta tekshiruv: a'zolik + taqdim etish + rozilik (`candidate_access`),
    keyin hujjatning o'zi. Har biri alohida sabab qaytaradi va sabab JURNALGA
    yoziladi — korxonaga esa bir xil 404 ketadi (qaysi tekshiruv ishlaganini
    bilmasin).
    """
    consent, deny = await candidate_access(db, link, student_id)
    if deny is not None:
        return None, deny

    if str(document_id) not in {str(x) for x in (consent.allowed_document_ids or [])}:
        # Reja §10: "Link orqali document ID almashtirish bilan boshqa hujjat
        # ochilmasin". Ro'yxatda yo'q ID — darhol rad.
        return None, DENY_DOC_NOT_ALLOWED

    doc = await db.get(StudentDocument, document_id)
    if doc is None or doc.student_id != student_id:
        return None, DENY_DOC_WRONG_OWNER
    if doc.status is not DocStatus.AI_VERIFIED or doc.verified_by is None:
        return None, DENY_DOC_NOT_VERIFIED
    return doc, None
