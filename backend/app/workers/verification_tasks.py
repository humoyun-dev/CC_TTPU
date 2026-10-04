"""1-oqim (Path A): hujjat verifikatsiyasi.

MinIO -> (RESUME_CV bo'lsa matn tozalash) -> Gemini multimodal -> ism mosligi
backend'da -> confidence chegaralari -> student_documents yangilanadi ->
tasdiqlangan sertifikatdan ko'nikma / til darajasi -> Telegram bildirishnoma.

PII: modelга talabaning ismi AYTILMAYDI. `extracted_name` bazadagi haqiqiy
first_name/last_name bilan shu yerda solishtiriladi.
"""
from __future__ import annotations

import json
import logging
import mimetypes
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx
from google.genai.errors import APIError
from sqlalchemy import select, update
from sqlalchemy.orm import selectinload
from starlette.concurrency import run_in_threadpool

from app.ai_pipeline.factory import get_ai_provider
from app.core import notifications, storage
from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.i18n import t
from app.models.enums import CEFR_RANK, CEFRLevel, DocStatus, DocType, SkillSource
from app.models.document import StudentDocument
from app.models.student import Student, StudentLanguage, StudentSkill
from app.services import skill_catalog
from app.services.lang_level import parse_cefr
from app.services.registry_service import name_matches  # noqa: F401 — testlar vt.name_matches
from app.services.skill_catalog import canonical, key
from app.workers.celery_app import celery_app, run_async

logger = logging.getLogger("ttpu.verify")


def _cv_criteria(res, ats: float | None) -> dict:
    """CV uchun uchta mezon. Shaxsga tegishlilik CV'da TEKSHIRILMAYDI.

    Sabab: CV'ni talabaning o'zi yuklaydi va undagi ism har xil yozilishi
    mumkin (taxallus, qisqartma). Sertifikatda esa ism MOSLIGI muhim —
    u boshqa odamning hujjati bo'lishi mumkin. Shuning uchun CV'da
    `person_match` `None` ("tekshirilmadi"), `False` EMAS.
    """
    return {
        "ats_score": ats,
        "person_match": None,
        "authenticity": {"tampered": False, "reason": None},
        "confidence": ats,
    }


def decide_document_status(
    *, confidence: float | None, name_ok: bool, tampered: bool
) -> tuple[DocStatus, str | None]:
    """Toza qaror funksiyasi. (status, i18n_sabab_kaliti) qaytaradi.

    Ism mos kelmasligi -> AVTOMATIK RAD ETILMAYDI (o'zbek ismlarida translit/
    apostrof/patronim farqlari ko'p) -> mas'ul xodim qo'lda ko'rib chiqadi.
    """
    if not name_ok:
        return DocStatus.NEEDS_REVIEW, "verify.name_mismatch"
    if tampered:
        return DocStatus.REJECTED, "verify.tampered"
    c = confidence if confidence is not None else 0.0
    if c >= settings.DOC_VERIFY_AUTO_THRESHOLD:
        return DocStatus.AI_VERIFIED, None
    if c >= settings.DOC_VERIFY_REVIEW_THRESHOLD:
        return DocStatus.NEEDS_REVIEW, "verify.low_confidence"
    return DocStatus.REJECTED, "verify.low_confidence"


@dataclass
class _Outcome:
    status: DocStatus
    reason: str | None
    extracted: dict
    confidence: float | None = None
    anomaly: bool = False
    # UCHTA MEZON ALOHIDA (reja §13: "ATS sifati, shaxsga tegishlilik va
    # sertifikat haqiqiyligini alohida mezon qil").
    #
    # `decide_document_status` ularni allaqachon alohida KIRISH sifatida
    # oladi, lekin natija bitta status + bitta sababga yig'ilardi. Ya'ni
    # ism mos kelmagan hujjatda tekshiruvchi ATS ballini KO'RMASDI va
    # "sifati qanday ekan?" degan savolga javob topmasdi.
    criteria: dict = field(default_factory=dict)
    new_skills: list[str] = field(default_factory=list)  # is_verified=False bilan qo'shiladi
    verified_skill: str | None = None                    # is_verified=True
    cefr: str | None = None                              # CEFRLevel.value
    language_code: str | None = None                     # ISO 639-1 (0022)


async def _analyze(doc: StudentDocument, student: Student, lang: str) -> _Outcome:
    key = storage.object_key(doc.file_path)
    try:
        data = await run_in_threadpool(storage.get_document_bytes, key)
    except Exception as exc:  # noqa: BLE001
        logger.exception("MinIO'dan fayl olinmadi: %s", doc.id)
        return _Outcome(DocStatus.NEEDS_REVIEW, t("verify.ai_error", lang), {"error": f"storage: {exc}"})

    mime = doc.content_type or mimetypes.guess_type(key)[0] or "application/pdf"
    provider = get_ai_provider()

    try:
        if doc.doc_type == DocType.RESUME_CV:
            res = await provider.parse_resume(file_bytes=data, mime_type=mime, language=lang)
            # CV'dan chiqarilgan ALOQA MA'LUMOTLARI SAQLANMAYDI (reja §13:
            # "faqat minimal zarur ma'lumotni yubor" — saqlashga ham shu
            # tegishli).
            #
            # `emails`/`phones` butun kodda HECH QAYERDA o'qilmaydi
            # (grep: nol chaqiruvchi), lekin `ai_extracted_data` ga tushib
            # `DocumentOut` da chiqardi. Ya'ni talabaning aloqa ma'lumoti
            # rozilik doirasidan TASHQARIDA, JSONB ichida ikkinchi nusxa
            # bo'lib yotardi — kelajakdagi har qanday yangi ko'rinish uni
            # bilmasdan oshkor qilishi mumkin edi.
            res.emails = []
            res.phones = []
            # `raw` — modelning XOM javobi, ya'ni o'sha aloqa ma'lumotlarining
            # asl nusxasi; `model_dump` uni `ai_extracted_data` ga olib kirardi.
            # Tuzilgan maydonlar uni to'liq takrorlaydi va `raw` ni hech kim o'qimaydi.
            res.raw = {}
            ats = res.ats_score
            # past sifatli / CV bo'lmagan fayl -> qo'lда ko'rib chiqish, ko'nikma import qilinmaydi
            if ats is None or ats < settings.DOC_VERIFY_REVIEW_THRESHOLD:
                return _Outcome(
                    status=DocStatus.NEEDS_REVIEW,
                    reason=t("verify.low_confidence", lang),
                    extracted=res.model_dump(mode="json"),
                    confidence=ats,
                    criteria=_cv_criteria(res, ats),
                )
            return _Outcome(
                status=DocStatus.AI_VERIFIED,
                reason=None,
                extracted=res.model_dump(mode="json"),
                confidence=ats,
                new_skills=[s for s in res.skills if s.strip()][:30],
                criteria=_cv_criteria(res, ats),
            )

        res = await provider.verify_document(
            file_bytes=data, mime_type=mime, doc_type=doc.doc_type, language=lang
        )
        name_ok = name_matches(res.extracted_name, student.first_name, student.last_name)
        status, reason_key = decide_document_status(
            confidence=res.confidence_score, name_ok=name_ok, tampered=bool(res.is_visually_tampered)
        )
        if reason_key == "verify.tampered" and res.anomaly_reason:
            reason = res.anomaly_reason
        else:
            reason = t(reason_key, lang) if reason_key else None

        out = _Outcome(
            status=status,
            reason=reason,
            extracted=res.raw or res.model_dump(mode="json"),
            confidence=res.confidence_score,
            anomaly=bool(res.is_visually_tampered),
            criteria={
                # ATS sertifikatga tegishli EMAS — `None`, 0 emas: "o'lchanmadi"
                # va "past" boshqa narsalar.
                "ats_score": None,
                "person_match": name_ok,
                "authenticity": {
                    "tampered": bool(res.is_visually_tampered),
                    "reason": res.anomaly_reason,
                },
                "confidence": res.confidence_score,
            },
        )
        if status == DocStatus.AI_VERIFIED:
            if doc.doc_type == DocType.ENGINEERING_CERTIFICATE and res.certificate_type:
                out.verified_skill = res.certificate_type.strip()[:100]
            elif doc.doc_type == DocType.LANGUAGE_CERTIFICATE:
                out.cefr, out.language_code = language_result(res)
        return out
    except NotImplementedError:
        raise  # lokal provayder tayyor emas — Celery xatoni ko'rsatsin
    except (APIError, httpx.HTTPError, TimeoutError, RuntimeError, ValueError,
            json.JSONDecodeError) as exc:
        # kutilgan AI infratuzilma / javob xatosi -> qo'lда ko'rib chiqish
        logger.warning("AI verifikatsiya xatosi (%s): %s", doc.id, exc)
        # Faqat xato TURI saqlanadi: pydantic xatosining matni `input_value`
        # (modelning javobi, CV kontaktlari bilan) ni o'z ichiga oladi va
        # `ai_extracted_data` orqali bazaga tushardi (reja §13).
        return _Outcome(DocStatus.NEEDS_REVIEW, t("verify.ai_error", lang), {"error": type(exc).__name__})
    except Exception as exc:  # noqa: BLE001 — kutilmagan kod xatosi: log + navbatga, lekin boshqa sabab bilan
        logger.exception("Verifikatsiyada ichki xatolik: %s", doc.id)
        return _Outcome(
            DocStatus.NEEDS_REVIEW, t("verify.internal_error", lang),
            {"error": type(exc).__name__},   # matni logда (yuqorida) — bazaga emas
        )


def language_result(res) -> tuple[str | None, str | None]:
    """(CEFR, til kodi) — model javobidan, TEKSHIRILGAN holda.

    Modelning `cefr_level` i faqat haqiqiy CEFR qiymati bo'lsa olinadi; aks
    holda eski yo'l (IELTS/TOEFL/Duolingo balini o'zimiz o'tkazamiz). Til kodi
    ikki harfli ISO bo'lishi shart — "English" kabi so'z kelsa `None`.
    """
    raw = (res.cefr_level or "").strip().upper()
    if raw in {lvl.value for lvl in CEFRLevel}:
        cefr = raw
    else:
        parsed = parse_cefr(res.certificate_type, res.score_or_grade)
        cefr = parsed.value if parsed else None
    code = (res.language_code or "").strip().lower()
    return cefr, code if len(code) == 2 and code.isalpha() else None


def _apply_side_effects(
    student: Student, out: _Outcome, *, document_id=None, amap: dict | None = None
) -> None:
    """Tasdiqlangan hujjatdan ko'nikma / til darajasi (3-bosqich: manba + dalil).

    Nomlar katalog orqali kanonik shaklga keltiriladi (`amap`), aks holda
    CV'dagi "python3" talabaning "Python" ko'nikmasi bilan birlashmasdi.
    CV'dan kelgan ko'nikma `source=CV` — talaba uni ko'radi va noto'g'ri
    o'qilgan bo'lsa o'chiradi. Sertifikatdan kelgani `CERTIFICATE` va
    hujjatga bog'lanadi — izohli saralashda aynan shu DALIL ko'rsatiladi.
    """
    amap = amap or {}
    existing = {key(s.skill_name): s for s in student.skills}
    for raw in out.new_skills:
        name = canonical(raw, amap)[:100]
        if key(name) not in existing:
            skill = StudentSkill(
                skill_name=name, proficiency_level="—", is_verified=False,
                source=SkillSource.CV.value,
            )
            student.skills.append(skill)
            existing[key(name)] = skill
    if out.verified_skill:
        name = canonical(out.verified_skill, amap)[:100]
        cur = existing.get(key(name))
        if cur is None:
            cur = StudentSkill(skill_name=name, proficiency_level="—")
            student.skills.append(cur)
        cur.is_verified = True
        cur.source = SkillSource.CERTIFICATE.value
        cur.source_document_id = document_id
    if out.cefr:
        new_level = CEFRLevel(out.cefr)
        if out.language_code:
            _upsert_language(student, out.language_code, new_level, document_id)
        # `language_level` — vakansiyadagi `min_language_level` bilan
        # solishtiriladi, u esa INGLIZ tili (o'qish tili). Rus yoki koreys B2
        # ingliz talabini qondirmasin: faqat `en` yoki til noma'lum (eski
        # IELTS/TOEFL oqimi) yangilaydi.
        if out.language_code in (None, "en") and (
            student.language_level is None
            or CEFR_RANK[new_level] > CEFR_RANK[student.language_level]
        ):
            student.language_level = new_level


def _upsert_language(student: Student, code: str, level: CEFRLevel, document_id) -> None:
    """Tasdiqlangan til darajasi — til bo'yicha BITTA qator, eng yuqorisi qoladi."""
    cur = next((x for x in student.languages if x.language_code == code), None)
    if cur is None:
        student.languages.append(StudentLanguage(
            language_code=code, level=level, is_verified=True, source_document_id=document_id,
        ))
    elif not cur.is_verified or CEFR_RANK[level] > CEFR_RANK[cur.level]:
        cur.level, cur.is_verified, cur.source_document_id = level, True, document_id


async def run_verification(document_id: str) -> dict:
    async with AsyncSessionLocal() as db:
        doc = (
            await db.execute(
                select(StudentDocument)
                .options(
                    selectinload(StudentDocument.student).selectinload(Student.user),
                    selectinload(StudentDocument.student).selectinload(Student.skills),
                    selectinload(StudentDocument.student).selectinload(Student.languages),
                )
                .where(StudentDocument.id == document_id)
                .with_for_update()  # bir vaqtda ikki worker bir hujjatni ishlamasin
            )
        ).scalar_one_or_none()
        if doc is None:
            return {"document_id": document_id, "status": "not_found"}
        if doc.status != DocStatus.PENDING:
            return {"document_id": document_id, "status": "skipped", "current": doc.status.value}

        student = doc.student
        user = student.user
        out = await _analyze(doc, student, user.language.value)

        doc.status = out.status
        doc.review_notes = out.reason
        # Uchta mezon `_criteria` kalitida — model xom javobidan AJRATIB.
        # Prefiks `_` ataylab: bu bizning hisoblagan qiymatimiz, modelning
        # chiqargani emas.
        extracted = dict(out.extracted or {})
        extracted["_criteria"] = out.criteria
        doc.ai_extracted_data = extracted
        doc.ai_confidence_score = out.confidence
        doc.ai_anomaly_detected = out.anomaly
        _apply_side_effects(
            student, out, document_id=doc.id, amap=await skill_catalog.alias_map(db)
        )
        await notifications.notify_document_result(db, user, doc)   # navbat, shu tranzaksiyada
        await db.commit()
        return {
            "document_id": document_id,
            "status": out.status.value,
            "confidence": out.confidence,
        }


@celery_app.task(name="app.workers.verification_tasks.verify_document")
def verify_document(document_id: str) -> dict:
    return run_async(run_verification(document_id))


# Worker hujjatni odatda soniyalarda oladi; shundan ko'p PENDING turgan hujjat
# navbatga TUSHMAGAN (yoki worker o'rtada o'lgan) hisoblanadi.
_STALE_PENDING = timedelta(minutes=30)
# Shundan eski PENDING — qayta navbat yordam bermagan ("zaharli" hujjat).
_GIVE_UP_PENDING = timedelta(hours=24)
_REQUEUE_BATCH = 100


async def _requeue_stale_pending() -> int:
    """Osilib qolgan PENDING hujjatlarni qayta navbatga qo'yadi.

    `document_service.enqueue_verification` broker xatosini yutadi (yuklash
    yiqilmasin) — keyin hujjat ABADIY PENDING qolardi: xodim navbatida yo'q,
    talaba "tekshirilmoqda" ni ko'raverardi. Takror navbat XAVFSIZ:
    `run_verification` qatorni qulflaydi va PENDING bo'lmasa o'tkazib yuboradi.

    Zaharli hujjat (tekshiruv har safar commitdan oldin yiqilsa) har tikda AI
    chaqirmasin: bir kundan eski PENDING xodim navbatiga (NEEDS_REVIEW) o'tadi.
    """
    now = datetime.now(UTC)
    cutoff = now - _STALE_PENDING
    async with AsyncSessionLocal() as db:
        await db.execute(
            update(StudentDocument)
            .where(
                StudentDocument.status == DocStatus.PENDING,
                StudentDocument.created_at < now - _GIVE_UP_PENDING,
            )
            .values(status=DocStatus.NEEDS_REVIEW, review_notes=t("verify.ai_error"))
        )
        await db.commit()
        ids = (
            await db.execute(
                select(StudentDocument.id)
                .where(StudentDocument.status == DocStatus.PENDING, StudentDocument.created_at < cutoff)
                .order_by(StudentDocument.created_at)
                .limit(_REQUEUE_BATCH)
            )
        ).scalars().all()
    for doc_id in ids:
        verify_document.delay(str(doc_id))
    if ids:
        logger.warning("%s ta osilib qolgan PENDING hujjat qayta navbatga qo'yildi", len(ids))
    return len(ids)


@celery_app.task(name="app.workers.verification_tasks.requeue_stale_documents")
def requeue_stale_documents() -> int:
    return run_async(_requeue_stale_pending())
