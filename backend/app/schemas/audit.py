from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from app.schemas.common import ORMModel


class AuditRow(ORMModel):
    id: uuid.UUID
    actor_id: uuid.UUID | None = None
    actor_email: str | None = None
    action: str
    target_type: str | None = None
    target_id: str | None = None
    meta: dict[str, Any] = {}
    ip: str | None = None
    created_at: datetime
    # 0025: faoliyat jurnali — rahbar o'qiydigan ko'rinish.
    actor_name: str | None = None      # xodim ismi yoki login (pochtasiz xodim ham ko'rinsin)
    action_label: str | None = None    # amal nomi so'rov tilida; kalit yo'q bo'lsa kodning o'zi
