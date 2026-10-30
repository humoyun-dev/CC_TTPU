"""Ruxsat matritsasi — rol -> amal. Yagona haqiqat manbai (reja §5).

Nega alohida modul: ilgari rol ro'yxatlari endpointlar bo'ylab tarqab ketgan edi
(`require_roles(PLACEMENT_OFFICER, SUPER_ADMIN)` har joyda takrorlanardi). Natijada
TEXNIK administrator avtomatik ravishda BARCHA biznes vakolatiga ega bo'lib qolgan.
Reja §5 buni aniq taqiqlaydi: "Texnik adminning biznes vakolatini avtomatik
kengaytirma".

O'ZGARTIRILGAN XATTI-HARAKAT: `SUPER_ADMIN` endi vakansiya yaratish, hujjat
ko'rib chiqish, nomzod PII'sini o'qish va dosye eksport qilish huquqiga EGA EMAS.
Bu amallar `PLACEMENT_OFFICER` ga tegishli. Seed ikkala hisobni yaratadi
(`admin` = officer, `super` = texnik), shuning uchun tizim ishlashdan to'xtamaydi.

TALABA bu matritsada yo'q: u o'z ma'lumotiga EGALIK tekshiruvi orqali kiradi
(`student_id == user.student.id`), rol orqali emas. Egalik tekshiruvini permission
bilan almashtirib bo'lmaydi — aks holda bir talaba boshqasining arizasini ko'rardi.
"""
from __future__ import annotations

import enum
from typing import Annotated

from fastapi import Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.i18n import t
from app.core.security import get_current_user
from app.models.enums import UserRole
from app.models.user import User


class Perm(str, enum.Enum):
    """Biznes amallari. Nom = "obyekt_amal" (ruxsat, endpoint emas)."""

    # Vakansiya
    JOB_WRITE = "JOB_WRITE"
    JOB_READ_PRIVATE = "JOB_READ_PRIVATE"      # PRIVATE vakansiyani ko'rish
    # Nomzodlar
    CANDIDATE_READ = "CANDIDATE_READ"          # PII bilan nomzod ro'yxati
    SHORTLIST_RUN = "SHORTLIST_RUN"
    CANDIDACY_OUTCOME = "CANDIDACY_OUTCOME"    # suhbat/taklif/ish boshlash qaydi
    # Ariza va profil
    REQUEST_REVIEW = "REQUEST_REVIEW"
    PROFILE_VERIFY = "PROFILE_VERIFY"          # o'zi aytgan ma'lumotni tasdiqlash
    STUDENT_MESSAGE = "STUDENT_MESSAGE"        # tanlangan talabalarga botda xabar (0022)
    DOCUMENT_REVIEW = "DOCUMENT_REVIEW"
    # Korxona va ro'yxat
    COMPANY_WRITE = "COMPANY_WRITE"
    LIST_MANAGE = "LIST_MANAGE"
    LIST_SHARE = "LIST_SHARE"                  # korxonaga TAQDIM ETISH
    DOSSIER_EXPORT = "DOSSIER_EXPORT"
    # Rahbariyat
    REPORT_READ = "REPORT_READ"
    # Rahbar tasdig'i (0025): ariza yopish va ro'yxatni korxonaga taqdim
    # etish so'rovlari bo'yicha qaror. Nomi tarixiy (dastlab faqat yopish).
    CLOSURE_APPROVE = "CLOSURE_APPROVE"
    STAFF_TASK_ASSIGN = "STAFF_TASK_ASSIGN"
    # Texnik
    AUDIT_READ = "AUDIT_READ"
    USER_ADMIN = "USER_ADMIN"
    CATALOG_WRITE = "CATALOG_WRITE"
    KNOWLEDGE_MANAGE = "KNOWLEDGE_MANAGE"      # bilim bazasi hujjatlari (qaror LE)
    KNOWLEDGE_ASK = "KNOWLEDGE_ASK"            # xodim savol-javobi
    STUDENT_EDIT = "STUDENT_EDIT"              # talaba ma'lumotlarini tahrirlash (qaror LG)
    REGISTRY_IMPORT = "REGISTRY_IMPORT"        # talabalar reestrini yuklash (qaror LH)
    # Majburiy amaliyot (qaror LO): kuzatish va normani belgilash. Soatni
    # qo'lda o'zgartirish ruxsati YO'Q — soatni faqat tizim yozadi.
    PRACTICE_READ = "PRACTICE_READ"
    PRACTICE_MANAGE = "PRACTICE_MANAGE"


_OFFICER = UserRole.PLACEMENT_OFFICER
_HEAD = UserRole.DEPARTMENT_HEAD
_ADMIN = UserRole.SUPER_ADMIN

# Matritsa. Ro'yxatda yo'q rol = RAD ETILADI (oq ro'yxat, qora ro'yxat emas).
MATRIX: dict[Perm, frozenset[UserRole]] = {
    Perm.JOB_WRITE: frozenset({_OFFICER}),
    Perm.JOB_READ_PRIVATE: frozenset({_OFFICER, _HEAD}),
    Perm.CANDIDATE_READ: frozenset({_OFFICER, _HEAD}),
    Perm.SHORTLIST_RUN: frozenset({_OFFICER}),
    Perm.CANDIDACY_OUTCOME: frozenset({_OFFICER}),
    Perm.REQUEST_REVIEW: frozenset({_OFFICER}),
    Perm.PROFILE_VERIFY: frozenset({_OFFICER}),
    Perm.STUDENT_MESSAGE: frozenset({_OFFICER}),
    Perm.DOCUMENT_REVIEW: frozenset({_OFFICER}),
    Perm.COMPANY_WRITE: frozenset({_OFFICER}),
    Perm.LIST_MANAGE: frozenset({_OFFICER}),
    Perm.LIST_SHARE: frozenset({_OFFICER}),
    Perm.DOSSIER_EXPORT: frozenset({_OFFICER}),
    Perm.REPORT_READ: frozenset({_OFFICER, _HEAD}),
    Perm.CLOSURE_APPROVE: frozenset({_HEAD}),
    Perm.STAFF_TASK_ASSIGN: frozenset({_HEAD}),
    # Audit — rahbar ham, texnik ham o'qiydi; YOZISH huquqi hech kimda yo'q.
    Perm.AUDIT_READ: frozenset({_HEAD, _ADMIN}),
    Perm.USER_ADMIN: frozenset({_ADMIN}),
    # Yo'nalish/viloyat/soha ro'yxati — AKADEMIK TUZILMA, ya'ni biznes ma'lumoti:
    # egasi bo'lim rahbari. Texnik admin ham ATAYLAB qoldirilgan (avtomatik
    # emas — reja §5 "avtomatik kengaytirma" deydi): bo'sh katalogni ishga
    # tushirish va buzilganini tuzatish tizim sozlash vazifasi.
    Perm.CATALOG_WRITE: frozenset({_HEAD, _ADMIN}),
    Perm.KNOWLEDGE_MANAGE: frozenset({_OFFICER, _HEAD}),
    Perm.KNOWLEDGE_ASK: frozenset({_OFFICER, _HEAD}),
    Perm.STUDENT_EDIT: frozenset({_OFFICER, _HEAD}),
    # Egasi (2026-10-15): reestrni BARCHA xodimlar yuklaydi, texnik admin ham (qaror LJ).
    # Bu `SUPER_ADMIN`ning biznes ruxsatlarini avtomatik kengaytirmaslik qoidasidan ataylab
    # istisno: talaba ma'lumotini ko'rish/tahrirlash unga hamon yopiq.
    Perm.REGISTRY_IMPORT: frozenset({_OFFICER, _HEAD, _ADMIN}),
    # Talabaning PII'si (ism, ID) ko'rinadi — texnik admin kirmaydi.
    Perm.PRACTICE_READ: frozenset({_OFFICER, _HEAD}),
    Perm.PRACTICE_MANAGE: frozenset({_OFFICER, _HEAD}),
}


def has_perm(role: UserRole, perm: Perm) -> bool:
    return role in MATRIX.get(perm, frozenset())


def perms_for(role: UserRole) -> list[str]:
    """Rolning BARCHA ruxsatlari — UI shu ro'yxatga qarab ekran ko'rsatadi.

    Nega kerak: admin UI ilgari rollarni QO'LDA sanab tekshirardi
    (`role !== "PLACEMENT_OFFICER" && role !== "SUPER_ADMIN"`), ya'ni matritsa
    ikki joyda yashardi. Natijada `CATALOG_WRITE` ruxsati bor `DEPARTMENT_HEAD`
    umuman tizimga kira olmasdi — matritsa unga huquq bergan, UI esa eshikni
    yopgan. Endi UI rolni emas, IMKONIYATNI tekshiradi va matritsa yagona
    manba bo'lib qoladi.
    """
    return sorted(p.value for p, roles in MATRIX.items() if role in roles)


def require_perm(perm: Perm):
    """`Depends(require_perm(Perm.JOB_WRITE))` — 403 bersa sabab loglanmaydi."""

    async def _dep(
        user: Annotated[User, Depends(get_current_user)],
        db: Annotated[AsyncSession, Depends(get_db)],
    ) -> User:
        if not has_perm(user.role, perm):
            raise HTTPException(status_code=403, detail=t("auth.forbidden", user.language))
        return user

    return _dep


def require_any_perm(*perms: Perm):
    """Sanab o'tilgan ruxsatlardan BIRORTASI yetarli.

    Kerak bo'lgan aniq holat: arizalar navbatini `REQUEST_REVIEW` (officer)
    o'qiydi, lekin arizani BOSHQA odamga tayinlash `STAFF_TASK_ASSIGN`
    (rahbar) da (qaror R). Navbat faqat `REQUEST_REVIEW` bilan qo'riqlansa,
    tayinlash huquqi bor rahbar navbatni KO'RA OLMAY qolardi — ya'ni tayinlash
    endpointi UI orqali erishib bo'lmaydigan holatda turardi (ID'ni qaydan
    olsin?). Ruxsatni kengaytirmaymiz, faqat mavjud huquqni ERISHILADIGAN
    qilamiz.
    """

    async def _dep(
        user: Annotated[User, Depends(get_current_user)],
        db: Annotated[AsyncSession, Depends(get_db)],
    ) -> User:
        if not any(has_perm(user.role, p) for p in perms):
            raise HTTPException(status_code=403, detail=t("auth.forbidden", user.language))
        return user

    return _dep


if __name__ == "__main__":  # ponytail: freymvorksiz self-check
    # Reja §5: texnik adminning biznes vakolati AVTOMATIK kengaymasin.
    business = (
        Perm.JOB_WRITE, Perm.CANDIDATE_READ, Perm.SHORTLIST_RUN, Perm.DOCUMENT_REVIEW,
        Perm.DOSSIER_EXPORT, Perm.LIST_SHARE, Perm.CANDIDACY_OUTCOME,
        Perm.REQUEST_REVIEW, Perm.PROFILE_VERIFY, Perm.COMPANY_WRITE, Perm.LIST_MANAGE,
        Perm.STUDENT_MESSAGE, Perm.STUDENT_EDIT, Perm.PRACTICE_READ, Perm.PRACTICE_MANAGE,
    )
    for p in business:
        assert not has_perm(UserRole.SUPER_ADMIN, p), f"texnik admin {p} ni olmasin"
    # Talabada hech qanday xodim vakolati yo'q.
    for p in Perm:
        assert not has_perm(UserRole.STUDENT, p), f"talaba {p} ni olmasin"
    # Har bir Perm matritsada bor (unutib qoldirilgan ruxsat 403 bo'lib qolmasin).
    assert set(MATRIX) == set(Perm), "MATRIX va Perm mos kelmadi"
    # Officer biznesni bajaradi, rahbar hisobotni ko'radi.
    assert has_perm(UserRole.PLACEMENT_OFFICER, Perm.JOB_WRITE)
    assert has_perm(UserRole.DEPARTMENT_HEAD, Perm.REPORT_READ)
    assert not has_perm(UserRole.DEPARTMENT_HEAD, Perm.JOB_WRITE)
    assert has_perm(UserRole.SUPER_ADMIN, Perm.USER_ADMIN)

    # Xodim UI eshigi: admin qobig'i "kamida bitta ruxsat" bo'yicha kiritadi.
    # Agar biror xodim roli bo'sh ro'yxat bilan qolsa, u ruxsatlari bo'lsa ham
    # tizimga kira olmaydi — aynan shu xato `DEPARTMENT_HEAD` da bor edi.
    for staff in (UserRole.PLACEMENT_OFFICER, UserRole.DEPARTMENT_HEAD, UserRole.SUPER_ADMIN):
        assert perms_for(staff), f"{staff} xodim UI'siga kira olmaydi"
    assert perms_for(UserRole.STUDENT) == [], "talaba xodim UI'siga kirib qolardi"

    # "Tayinlovchi navbatni ko'radi" invariantini BU YERDA tekshirib bo'lmaydi:
    # u matritsa bilan ENDPOINT qo'riqchisi orasidagi bog'liqlik, matritsaning
    # ichki xossasi emas. Haqiqiy tekshiruv HTTP darajasida:
    # `test_m13.py::test_head_can_reach_request_queue`.
    assert "STAFF_TASK_ASSIGN" in perms_for(UserRole.DEPARTMENT_HEAD)
    assert "CATALOG_WRITE" in perms_for(UserRole.DEPARTMENT_HEAD)
    # Katalog: rahbar + texnik. Officer O'QIYDI (options endpointi), lekin YOZMAYDI.
    assert has_perm(UserRole.DEPARTMENT_HEAD, Perm.CATALOG_WRITE)
    assert has_perm(UserRole.SUPER_ADMIN, Perm.CATALOG_WRITE)
    assert not has_perm(UserRole.PLACEMENT_OFFICER, Perm.CATALOG_WRITE)
    print("permissions: OK")
