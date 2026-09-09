"""QR-kodli rasmiy "Nomzodlar Dosyesi" (PDF) generatsiyasi va eksporti."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import require_roles
from app.models.enums import UserRole
from app.models.user import User

router = APIRouter(
    dependencies=[Depends(require_roles(UserRole.PLACEMENT_OFFICER, UserRole.SUPER_ADMIN))]
)

Officer = Annotated[User, Depends(require_roles(UserRole.PLACEMENT_OFFICER, UserRole.SUPER_ADMIN))]


@router.post("/jobs/{job_id}/dossier")
async def generate_dossier(job_id: uuid.UUID, officer: Officer, student_ids: list[uuid.UUID]):
    # TODO: dossier_service.build_pdf(job, students) -> universitet gerbi + QR-kod
    #       -> MinIO -> presigned URL
    raise HTTPException(status_code=501, detail="TODO: dossier PDF generator")
