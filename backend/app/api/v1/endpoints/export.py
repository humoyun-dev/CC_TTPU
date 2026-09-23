"""QR-kodli rasmiy "Nomzodlar Dosyesi" (PDF) — bir vakansiya bo'yicha saralangan
talabalar.

O'ZGARTIRILGAN XATTI-HARAKAT (0005): dosye generatsiyasi endi nomzodlik holatini
O'ZGARTIRMAYDI. Ilgari SHORTLISTED -> RECOMMENDED o'tishi shu yerda bo'lardi, ya'ni
PDF yaratilishi "korxonaga taqdim etildi" degan ma'noni bildirardi. Reja §8 buni
taqiqlaydi: korxonaga taqdim etish amali ROZILIKNI SERVERDA TEKSHIRISHI shart va
aynan shu payt kuzatuv boshlanadi. Holat o'zgarishi `candidate_list_service`
dagi taqdim etish amalida.

ROZILIK (Bosqich 4, qarorlar U–W): dosyega FAQAT shu vakansiya/korxona doirasida
KUCHDA rozilik bergan talabalar kiradi, va har talabaning maydonlari o'sha
roziligining `allowed_fields` i bilan cheklanadi. Ilgari bu yerda hech qanday
tekshiruv yo'q edi: `ai_shortlisted_at IS NOT NULL` sharti tufayli INTERNAL
nomzod — talabaga hech narsa aytilmagan, rozilik so'ralmagan odam — to'liq ismi
va talaba ID'si bilan korxonaga beriladigan RASMIY hujjatga tushardi.
"""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import audit
from app.core.audit import ClientIP
from app.core.database import get_db
from app.core.permissions import Perm, require_perm
from app.models.application import Application
from app.models.enums import CandidacyStatus
from app.models.job import Job
from app.models.student import Student
from app.models.user import User
from app.services import consent_service, dossier_service, job_service

router = APIRouter()  # RBAC handler param dep'ida

Officer = Annotated[User, Depends(require_perm(Perm.DOSSIER_EXPORT))]
DB = Annotated[AsyncSession, Depends(get_db)]

# Dosyeda kim chiqadi: FAQAT korxonaga TAQDIM ETILGAN (yoki undan keyin
# ilgarilagan) nomzodlar.
#
# Ilgari shart `ai_shortlisted_at IS NOT NULL` ni HAM qabul qilardi va bu
# ikkita teshik ochardi:
#   1. AI saralagan, lekin talabaga hech narsa aytilmagan `INTERNAL` nomzod
#      PDF'ga tushardi. Rozilik qo'riqchisi (Bosqich 4) buni faqat qisman
#      to'sadi: korxona doirasidagi (`job_id IS NULL`) roziligi bor talaba
#      BOSHQA vakansiya bo'yicha ham INTERNAL holatda eksport qilinardi.
#   2. Eksport `status_event` yozmaydi va talabaga xabar yubormaydi (bu
#      ataylab — taqdim etish `candidate_list_service.share()` da). Ya'ni
#      INTERNAL nomzod eksport qilinsa, ma'lumot korxonaga ketardi-yu,
#      tizimda "taqdim etildi" qaydi ham, talabaga xabar ham bo'lmasdi.
#
# Endi dosye — TAQDIM ETILGAN ro'yxatning rasmiylashtirilgan ko'rinishi:
# avval ro'yxat `share()` qilinadi (holat, vaqt va xabar shunda yoziladi),
# keyin PDF olinadi.
_ELIGIBLE_STATUSES = (
    CandidacyStatus.SHARED,
    CandidacyStatus.INTERVIEW,
    CandidacyStatus.OFFERED,
    CandidacyStatus.STARTED,
)


@router.post(
    "/jobs/{job_id}/dossier.pdf",
    responses={
        200: {"content": {"application/pdf": {}}, "description": "Nomzodlar Dosyesi PDF"},
        404: {"description": "Vakansiya yoki saralangan nomzod topilmadi"},
    },
)
async def generate_dossier(
    job_id: uuid.UUID,
    officer: Officer,
    db: DB,
    ip: ClientIP,
    student_ids: Annotated[list[uuid.UUID] | None, Query()] = None,
) -> Response:
    # POST — GET emas: audit yozadi va PII'li hujjat yaratadi; brauzer prefetch
    # yoki havola skaneri uni tasodifan chaqirmasin.
    # `job_service.visible_jobs` ISHLATILADI, o'z `select(Job)` i emas: ilgari
    # bu yerda mustaqil so'rov bor edi va u ko'rinish filtrini chetlab o'tardi.
    # Aynan shu naqsh — "yana bitta joyda yana bitta select" — filtr unutilishiga
    # olib keladi.
    job = (
        await db.execute(
            job_service.visible_jobs(officer)
            .options(selectinload(Job.target_program))
            .where(Job.id == job_id)
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Vakansiya topilmadi")

    q = (
        select(Application)
        .options(
            selectinload(Application.student).selectinload(Student.skills),
            # Yo'nalish nomi PDF'ga kiradi — yuklanmasa lazy load MissingGreenlet.
            selectinload(Application.student).selectinload(Student.program),
        )
        .where(
            Application.job_id == job_id,
            Application.candidacy_status.in_(_ELIGIBLE_STATUSES),
        )
        .order_by(Application.match_score.desc().nulls_last())
    )
    if student_ids:
        q = q.where(Application.student_id.in_(student_ids))
    apps = list((await db.execute(q)).scalars())
    if not apps:
        # Xabar ANIQ sabab aytadi: "saralangan nomzod yo'q" deyilsa xodim
        # saralashni qayta yugurtirishga urinardi, aslida qilinadigan ish
        # boshqa — ro'yxatni taqdim etish.
        raise HTTPException(
            status_code=404,
            detail="Bu vakansiya bo'yicha korxonaga taqdim etilgan nomzod yo'q "
                   "— avval nomzodlar ro'yxatini taqdim eting",
        )

    # ROZILIK TEKSHIRUVI — bitta so'rovda (N+1 emas: dosyeda 50 nomzod bo'lishi
    # mumkin). Doira: shu vakansiya YOKI shu vakansiyaning korxonasi.
    consents = await consent_service.active_for_many(
        db, [a.student_id for a in apps], company_id=job.company_id, job_id=job.id
    )
    candidates = []
    for a in apps:
        consent = consents.get(a.student_id)
        if consent is None:
            # Rozilik yo'q -> nomzod dosyega KIRMAYDI. Butun so'rov rad
            # etilmaydi: xodim 10 nomzod tanlab, 3 tasi hali javob bermagan
            # bo'lsa qolgan 7 tasi bilan ishlashi kerak. Nechtasi chiqarilgani
            # javob sarlavhasida va auditda — jimgina kamayib qolmasin.
            continue
        candidates.append(
            consent_service.filter_for_employer(
                {
                    "name": f"{a.student.first_name} {a.student.last_name}",
                    "student_id_number": a.student.student_id_number,
                    "program": a.student.program.name_uz,
                    "current_gpa": (
                        float(a.student.current_gpa) if a.student.current_gpa is not None else None
                    ),
                    "graduation_year": a.student.graduation_year,
                    "language_level": (
                        a.student.language_level.value if a.student.language_level else None
                    ),
                    "verified_skills": [
                        s.skill_name for s in a.student.skills if s.is_verified
                    ],
                    # `match_score` / `ai_reasoning` ATAYLAB uzatilmaydi: ular
                    # standart rozilik to'plamida yo'q (qaror V) va
                    # `filter_for_employer` ularni baribir chiqarib tashlardi.
                    # Bu yerda ham yozmaslik — qo'sh himoya emas, aniqlik:
                    # o'quvchi "nega ko'rinmaydi" deb izlamasin.
                },
                consent,
            )
        )

    excluded = len(apps) - len(candidates)
    if not candidates:
        # 404 "saralangan nomzodlar yo'q" DEMAYMIZ: xodim saralash bo'sh deb
        # o'ylab qayta saralashga urinardi. Sabab boshqa — rozilik yo'q.
        raise HTTPException(
            status_code=409,
            detail=f"Hech bir nomzodda kuchda rozilik yo'q ({len(apps)} nomzod "
                   "tekshirildi) — avval rozilik so'rang",
        )
    pdf = dossier_service.build_pdf(
        job={
            "id": str(job.id),
            "title": job.title,
            "company_name": job.company_name,
            "target_program": job.target_program.name_uz,
            "min_gpa": float(job.min_gpa),
            "min_language_level": job.min_language_level.value if job.min_language_level else None,
        },
        candidates=candidates,
    )

    # Holat O'ZGARTIRILMAYDI — modul docstring'idagi izohga qarang.
    audit.record(
        db, action="dossier.export", actor=officer, target_type="job", target_id=job_id,
        meta={
            "candidates": len(candidates),
            "eligible": len(apps),
            # Rozilik yo'qligi sababli chiqarilganlar soni — nizo chiqsa
            # "kim kirgan/kirmagan" savoliga javob shu yerda.
            "excluded_no_consent": excluded,
        },
        ip=ip,
    )
    await db.flush()

    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="ttpu_dossier_{job_id}.pdf"',
            # Chiqarilganlar soni PDF ICHIGA yozilmaydi — PDF korxonaga ketadi
            # va "3 nomzod chiqarildi" ichki ma'lumot. UI shu sarlavhani
            # o'qib xodimga ko'rsatadi.
            "X-TTPU-Excluded-No-Consent": str(excluded),
        },
    )
