"""FastAPI kirish nuqtasi."""
from __future__ import annotations

import html
import logging
import re
from contextlib import asynccontextmanager

import anyio
from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.api import api_router
from app.core.config import settings
from app.core.i18n import normalize_lang, t
from app.core.storage import ensure_bucket

logging.basicConfig(
    level=logging.INFO if settings.DEBUG else logging.WARNING,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("ttpu")


class _MaskEmployerToken(logging.Filter):
    """Korxona havolasidagi TOKEN uvicorn access logiga TUSHMAYDI.

    Uvicorn har bir so'rov uchun to'liq yo'lni yozadi, ya'ni
    `GET /api/v1/employer/<TOKEN> HTTP/1.1 200`. Token PAROLSIZ kirish
    kaliti bo'lgani uchun (korxona xodimi uni pochtadan oladi), log fayli
    qo'lga tushsa nomzodlar ro'yxati ham, hujjatlar ham ochiladi.

    Nginx tomonini `log_format edge` dagi `$request_masked` yopadi; bu yer
    esa ORQADAGI uvicorn — u shlyuzsiz ham ishga tushishi mumkin.

    Faqat token bo'lagi kesiladi: yo'lning qolgani (`/candidates/...`)
    diagnostika uchun saqlanadi.
    """

    _PAT = re.compile(
        re.escape(f"{settings.API_V1_PREFIX}/employer/") + r"(?P<token>[^/?\s]+)"
    )

    @classmethod
    def mask(cls, path: str) -> str:
        return cls._PAT.sub(lambda m: m.group(0).replace(m["token"], "***"), path)

    def filter(self, record: logging.LogRecord) -> bool:
        # Uvicorn formatlashdan OLDIN yozadi: args = (ip, metod, yo'l, versiya, status)
        args = record.args
        if isinstance(args, tuple) and len(args) > 2 and isinstance(args[2], str):
            record.args = (*args[:2], self.mask(args[2]), *args[3:])
        elif isinstance(record.msg, str):
            record.msg = self.mask(record.msg)
        return True


logging.getLogger("uvicorn.access").addFilter(_MaskEmployerToken())


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Bloklovchi ishlar uchun thread havzasi. Starlette standarti 40 ta va
    # uni UCHTA turdagi ish bo'lishadi: hujjat yuklash (MinIO), parol
    # xeshlash (CPU) va SMTP. Sekin pochta serveri barcha slotlarni band
    # qilsa, hujjat yuklash ham to'xtab qolardi — garchi ular bir-biriga
    # aloqasiz bo'lsa ham.
    anyio.to_thread.current_default_thread_limiter().total_tokens = (
        settings.THREADPOOL_SIZE
    )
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

class _RequestLanguage:
    """`Accept-Language` -> `core.i18n` (tilsiz `t()` shu tilni oladi).

    Sof ASGI, `@app.middleware("http")` EMAS: u (BaseHTTPMiddleware) so'rovni
    alohida task'da yuritadi — testlarda umumiy asyncpg ulanishi "boshqa event
    loop" xatosini berdi.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        from app.core.i18n import reset_request_language, set_request_language

        raw = dict(scope["headers"]).get(b"accept-language", b"").decode("latin-1")
        token = set_request_language(raw or None)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_request_language(token)


app.add_middleware(_RequestLanguage)

if settings.BACKEND_CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.BACKEND_CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

# Korxona yo'lidagi xatolar BRAUZERGA HTML bo'lib qaytadi.
#
# Muvaffaqiyatli javob `Accept: text/html` bo'lsa sahifa chizadi, xato esa
# JSON qaytarardi — ya'ni bekor qilingan havolani ochgan korxona xodimi
# `{"detail":"..."}` degan blobni ko'rardi. Bu mahsulotning ENG TASHQI
# yuzasi (brauzer sinovida aniqlandi).
#
# Faqat `/employer/` prefiksi: qolgan API mijozlari JSON kutadi.
_EMPLOYER_PREFIX = f"{settings.API_V1_PREFIX}/employer/"

_ERROR_PAGE = """<!doctype html>
<html lang={lang}><head><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1">
<meta name=robots content="noindex,nofollow">
<title>{title}</title>
<style>
body{{margin:0;padding:48px 16px;font:15px/1.6 system-ui,sans-serif;
color:#0f172a;background:#f8fafc;text-align:center}}
main{{max-width:420px;margin:0 auto;background:#fff;border:1px solid #e2e8f0;
border-radius:12px;padding:28px}}
h1{{font-size:18px;margin:0 0 10px}}
p{{margin:0;color:#64748b;font-size:14px}}
</style></head><body><main>
<h1>{title}</h1>
<p>{detail}</p>
<p style="margin-top:10px">{help}</p>
</main></body></html>
"""


@app.exception_handler(StarletteHTTPException)
async def employer_html_errors(request: Request, exc: StarletteHTTPException):
    """Korxona yo'lidagi xatolarni brauzer uchun HTML qilib qaytaradi."""
    lang = normalize_lang(request.headers.get("accept-language"))
    detail = str(exc.detail or "")

    # `@kalit` — matn emas, tarjima kaliti (`outbox_service.render` bilan
    # bir xil konvensiya). Tarjima HAR IKKI javob turi uchun qilinadi:
    # busiz API mijozi `@employer.link_revoked` degan xom kalitni olardi.
    if detail.startswith("@"):
        detail = t(detail[1:], lang)
        # `headers` KO'CHIRILADI. Busiz 429 javobidagi `Retry-After`
        # yo'qolardi: xatoni qayta qurish paytida u tushib qolar va
        # korxona xodimi "keyinroq urinib ko'ring" degan matnni olib,
        # QACHON ekanini bilmasdi. Avtomatik mijoz esa darhol qayta
        # urinib, limitni yana urardi.
        exc = StarletteHTTPException(
            status_code=exc.status_code, detail=detail, headers=exc.headers
        )

    wants_html = "text/html" in (request.headers.get("accept") or "")
    if not (wants_html and request.url.path.startswith(_EMPLOYER_PREFIX)):
        return await http_exception_handler(request, exc)

    return HTMLResponse(
        status_code=exc.status_code,
        content=_ERROR_PAGE.format(
            lang=lang.value.lower(),
            title=html.escape(t("employer.error_title", lang)),
            detail=html.escape(detail),
            help=html.escape(t("employer.error_help", lang)),
        ),
        # Asl sarlavhalar (masalan `Retry-After`) SAQLANADI, lekin
        # xavfsizlik sarlavhalari USTUN: HTML sahifa hech qachon
        # keshlanmasligi va indekslanmasligi kerak.
        headers={
            **(exc.headers or {}),
            "Cache-Control": "no-store",
            "X-Robots-Tag": "noindex, nofollow",
        },
    )


app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/health", tags=["meta"])
async def health() -> dict:
    # Muhit va AI provayderi OCHIQ endpointda aytilmaydi (nginx /health ni ochadi).
    return {"status": "ok"}
