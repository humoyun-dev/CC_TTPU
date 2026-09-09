"""Celery ilovasi — Redis broker + result backend.

Vazifalar sinxron ishlaydi; ichkarida asinxron AI provayderni chaqirish uchun
`asyncio.run(...)` ishlatiladi (`_run` yordamchisi).
"""
from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any

from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "ttpu",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
    include=[
        "app.workers.verification_tasks",
        "app.workers.shortlisting_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Tashkent",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=300,
    task_soft_time_limit=240,
    task_default_queue="default",
    task_routes={
        "app.workers.verification_tasks.*": {"queue": "verification"},
        "app.workers.shortlisting_tasks.*": {"queue": "shortlisting"},
    },
)


def run_async(coro: Coroutine[Any, Any, Any]) -> Any:
    """Celery task ichida asinxron kodni ishga tushirish."""
    return asyncio.run(coro)
