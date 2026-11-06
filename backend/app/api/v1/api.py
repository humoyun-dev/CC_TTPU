"""v1 API — barcha routerlarni yig'adi."""
from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    applications,
    approvals,
    assistant,
    auth,
    catalog,
    companies,
    consents,
    documents,
    employer,
    export,
    followups,
    jobs,
    knowledge,
    lists,
    mfa,
    notifications,
    ops,
    practice,
    registration,
    registry,
    workbench,
    reports,
    requests,
    staff,
    student_edit,
    students,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
# 0025: tashkilot — 2FA, xodimlar, rahbar tasdig'i.
api_router.include_router(mfa.router, prefix="/auth/2fa", tags=["2fa"])
api_router.include_router(staff.router, prefix="/admin/staff", tags=["staff"])
api_router.include_router(approvals.router, prefix="/admin/approvals", tags=["approvals"])
api_router.include_router(catalog.router, prefix="/catalog", tags=["catalog"])
api_router.include_router(students.router, prefix="/students", tags=["students"])
api_router.include_router(registration.router, prefix="/registration", tags=["registration"])
api_router.include_router(documents.router, prefix="/documents", tags=["documents"])
api_router.include_router(jobs.router, prefix="/jobs", tags=["jobs"])
api_router.include_router(applications.router, prefix="/applications", tags=["applications"])
api_router.include_router(requests.router, prefix="/requests", tags=["requests"])
api_router.include_router(assistant.router, prefix="/assistant", tags=["assistant"])
api_router.include_router(companies.router, prefix="/companies", tags=["companies"])
api_router.include_router(lists.router, prefix="/lists", tags=["candidate-lists"])
api_router.include_router(consents.router, prefix="/consents", tags=["consents"])
api_router.include_router(followups.router, prefix="/followups", tags=["followups"])
api_router.include_router(
    notifications.router, prefix="/notifications", tags=["notifications"]
)
api_router.include_router(knowledge.router, prefix="/admin/knowledge", tags=["knowledge"])
api_router.include_router(student_edit.router, prefix="/admin/students", tags=["student-edit"])
api_router.include_router(registry.router, prefix="/admin/registry", tags=["registry"])
api_router.include_router(admin.router, prefix="/admin", tags=["admin"])
api_router.include_router(reports.router, prefix="/admin/reports", tags=["reports"])
api_router.include_router(ops.router, prefix="/admin/ops", tags=["ops"])
api_router.include_router(
    workbench.router, prefix="/admin/workbench", tags=["workbench"]
)
api_router.include_router(export.router, prefix="/export", tags=["export"])
# Majburiy amaliyot (qaror LO): bot qismi FAQAT bot tokeni bilan.
api_router.include_router(practice.router, prefix="/practice", tags=["practice"])
api_router.include_router(practice.student_router, prefix="/my-practice", tags=["practice"])
api_router.include_router(practice.admin_router, prefix="/admin/practice", tags=["practice"])
# Korxona havolasi — AUTENTIFIKATSIYASIZ (reja §10). Kirish kaliti yo'ldagi
# token; har amal servisda to'rt tekshiruvdan o'tadi.
api_router.include_router(employer.router, prefix="/employer", tags=["employer"])
