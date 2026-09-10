"""v1 API — barcha routerlarni yig'adi."""
from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin,
    applications,
    assistant,
    auth,
    documents,
    export,
    jobs,
    students,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(students.router, prefix="/students", tags=["students"])
api_router.include_router(documents.router, prefix="/documents", tags=["documents"])
api_router.include_router(jobs.router, prefix="/jobs", tags=["jobs"])
api_router.include_router(applications.router, prefix="/applications", tags=["applications"])
api_router.include_router(assistant.router, prefix="/assistant", tags=["assistant"])
api_router.include_router(admin.router, prefix="/admin", tags=["admin"])
api_router.include_router(export.router, prefix="/export", tags=["export"])
