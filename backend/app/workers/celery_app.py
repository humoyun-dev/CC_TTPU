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
        # Ro'yxatda bo'lmasa task worker'da RO'YXATDAN O'TMAYDI: `.delay()`
        # chaqiruvi brokerga ketadi, lekin uni hech kim bajarmaydi va xato ham
        # chiqmaydi — xabar jimgina yo'qoladi.
        "app.workers.notification_tasks",
        "app.workers.followup_tasks",
        "app.workers.embedding_tasks",
        "app.workers.memory_tasks",
        "app.workers.practice_tasks",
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
        "app.workers.notification_tasks.*": {"queue": "default"},
        "app.workers.followup_tasks.*": {"queue": "default"},
        "app.workers.practice_tasks.*": {"queue": "default"},
    },
    # Outbox drenaji. Beat BO'LMASA navbatga qo'yilgan xabarlar hech qachon
    # yetkazilmaydi — va bu jimgina sodir bo'ladi: qatorlar `PENDING` bo'lib
    # to'planaveradi, hech kim xato ko'rmaydi. Shuning uchun beat jarayoni
    # deploy bilan BIRGA keladi (docker/supervisord.conf: [program:beat]).
    beat_schedule={
        "drain-outbox": {
            "task": "app.workers.notification_tasks.drain_outbox",
            "schedule": settings.OUTBOX_DRAIN_SECONDS,
        },
        # Kuzatuv (reja §11): muddati kelgan savollarni navbatga qo'yadi.
        # Yetkazishni `drain-outbox` bajaradi — ikki bosqich ataylab ajratilgan,
        # shunda kuzatuv reja §9 ishonchlilik apparatidan foydalanadi.
        "tick-followups": {
            "task": "app.workers.followup_tasks.tick_followups",
            "schedule": settings.FOLLOWUP_TICK_SECONDS,
        },
        # Embedding navbati (migratsiya 0013): AI chaqiruvi HTTP so'rovidan
        # CHIQARILGAN, vektorni shu tik hisoblaydi.
        "refresh-embeddings": {
            "task": "app.workers.embedding_tasks.refresh_embeddings",
            "schedule": settings.EMBEDDING_TICK_SECONDS,
        },
        # Yuklashda `.delay()` yiqilsa hujjat PENDING da osilib qolardi —
        # bu tik uni qayta navbatga qo'yadi (takror navbat zararsiz).
        # Majburiy amaliyot (qaror LO): ping kelmay qolgan sessiyalarni yopadi.
        # Grace (5 daq) va signal uzilishi (15 daq) shu tik aniqligida ishlaydi.
        "practice-sweep": {
            "task": "app.workers.practice_tasks.sweep",
            "schedule": settings.PRACTICE_SWEEP_SECONDS,
        },
        "requeue-stale-documents": {
            "task": "app.workers.verification_tasks.requeue_stale_documents",
            "schedule": 900,
        },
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
