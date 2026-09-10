"""FastAPI kirish nuqtasi."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.api import api_router
from app.core.config import settings
from app.core.storage import ensure_bucket

logging.basicConfig(
    level=logging.INFO if settings.DEBUG else logging.WARNING,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("ttpu")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        ensure_bucket()
    except Exception as exc:  # noqa: BLE001
        # #33: dev'da MinIO'siz ham ko'tarilsin; staging/prod'da — tez yiqilsin
        logger.warning("MinIO bucket tekshiruvi o'tmadi: %s", exc)
        if not settings.is_dev:
            raise
    yield


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="0.1.0",
    # #34: OpenAPI/Swagger faqat development'da
    openapi_url=f"{settings.API_V1_PREFIX}/openapi.json" if settings.is_dev else None,
    lifespan=lifespan,
)

if settings.BACKEND_CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.BACKEND_CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["meta"])
async def health() -> dict:
    return {"status": "ok", "env": settings.ENVIRONMENT, "ai_provider": settings.AI_PROVIDER}
