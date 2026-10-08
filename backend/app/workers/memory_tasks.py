"""Talaba xotirasi xulosasini fonda yangilash (qaror LF)."""
from __future__ import annotations

import uuid

from app.services import memory_service
from app.workers.celery_app import celery_app, run_async


@celery_app.task(name="app.workers.memory_tasks.update_memory")
def update_memory(student_id: str, turns: list[dict]) -> str:
    return run_async(memory_service.update(uuid.UUID(student_id), turns))
