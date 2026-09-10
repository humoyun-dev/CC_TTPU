"""Celery ilovasi — Redis broker + result backend.

Vazifalar sinxron; ichkarida asinxron kod `run_async(...)` orqali ishlaydi.
MUHIM: har task uchun `asyncio.run()` ISHLATILMAYDI — u yangi event loop ochib
yopadi, natijada modul-global async engine (asyncpg pool) va `@lru_cache`li
Gemini klienti YOPILGAN loopga bog'lanib qoladi -> worker jarayoni faqat bitta
tasktan keyin "Event loop is closed" bilan yiqiladi. Buning o'rniga jarayon
davomida bitta doimiy loop qayta ishlatiladi.
"""
from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any

from celery import Celery
from celery.signals import worker_process_shutdown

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


_loop: asyncio.AbstractEventLoop | None = None


def _get_loop() -> asyncio.AbstractEventLoop:
    global _loop
    if _loop is None or _loop.is_closed():
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
    return _loop


def run_async(coro: Coroutine[Any, Any, Any]) -> Any:
    """Celery task ichida asinxron kodni jarayonning doimiy loopида ishga tushirish."""
    return _get_loop().run_until_complete(coro)


@worker_process_shutdown.connect
def _shutdown_loop(**_kw: Any) -> None:
    global _loop
    if _loop is not None and not _loop.is_closed():
        try:
            from app.core.database import engine

            _loop.run_until_complete(engine.dispose())
        except Exception:  # noqa: BLE001 — shutdown, best-effort
            pass
        _loop.close()
    _loop = None
