"""SQLAlchemy 2.0 asinxron sessiya (asyncpg drayveri)."""
from __future__ import annotations

from collections.abc import AsyncGenerator, Callable

from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

engine = create_async_engine(
    settings.DATABASE_URL,
    # `pool_pre_ping` — har olishda bitta arzon so'rov. Jim uzilgan
    # ulanish (proksi/NAT timeout, DB restarti) foydalanuvchiga xato
    # bo'lib chiqmasin: bu ISHONCHLILIK uchun to'lanadigan narx.
    pool_pre_ping=True,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    # Cheksiz kutish YO'Q: havza to'lsa so'rov tez xato beradi va mijoz
    # qayta urinadi. Osilib qolgan so'rov esa ishchini abadiy band qiladi.
    pool_timeout=settings.DB_POOL_TIMEOUT,
    pool_recycle=settings.DB_POOL_RECYCLE,
    # Tashlab ketilgan tranzaksiyani PostgreSQL o'zi uzadi.
    #
    # Busiz: o'ldirilgan celery taski (`SoftTimeLimitExceeded`)
    # tranzaksiyani ochiq qoldirsa, uning `FOR UPDATE` qulflari
    # saqlanib qoladi va o'sha qatorga tegadigan HAR KIM kutadi —
    # sinovda bu 42 daqiqa davom etdi va migratsiyani ham blokladi.
    connect_args={
        "server_settings": {
            "idle_in_transaction_session_timeout": str(settings.DB_IDLE_TX_TIMEOUT_MS),
            # So'rovni kim yuborganini `pg_stat_activity` da ko'rish uchun.
            # Bloklanish tahlilida "qaysi jarayon?" birinchi savol bo'ladi.
            "application_name": f"ttpu-{settings.ENVIRONMENT}",
        }
    },
    echo=settings.ENVIRONMENT == "development",
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency — har so'rov uchun bitta sessiya."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def run_after_commit(session: AsyncSession, callback: Callable[[], None]) -> None:
    """`session` COMMIT bo'lganда `callback()` ni bir marta ishga tushiradi.
    Rollback bo'lса ishga tushmaydi — "avval commit, keyin nojo'ya ta'sir"
    (navbatga qo'yish, bildirishnoma) uchun.
    """

    @event.listens_for(session.sync_session, "after_commit", once=True)
    def _fire(_sync_session: object) -> None:  # noqa: ANN401
        callback()
