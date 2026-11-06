"""Bot -> backend API mijozi.

Bot foydalanuvchi nomidan ish qiladi: `Authorization: Bearer <TELEGRAM_BOT_TOKEN>`
+ `X-Telegram-Id: <id>` (core.security.get_acting_user).

Bog'lash oqimi bundan farq qiladi: hisob hali bog'lanmagan, shuning uchun
`link_telegram` faqat bot-service krediti bilan boradi (X-Telegram-Id yo'q) va
foydalanuvchini web'da olingan bir martalik token aniqlaydi.
"""
from __future__ import annotations

import httpx

from app.core.config import settings

_BASE = f"{settings.BACKEND_INTERNAL_URL.rstrip('/')}{settings.API_V1_PREFIX}"


def _bot_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.TELEGRAM_BOT_TOKEN}"}


def _svc_headers(telegram_id: int) -> dict[str, str]:
    return {**_bot_headers(), "X-Telegram-Id": str(telegram_id)}


class BackendError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


# Bot chrome'i o'zbekcha (handlerlar bilan bir xil). Bu matnlar tarjima
# kalitlaridan olinmaydi: `_request` da foydalanuvchi tili KONTEKSTDA YO'Q va
# backend lokallarida `common.*` kalitlari umuman mavjud emas — `t()` kalitning
# o'zini qaytarib, talabaga "common.temporary_error" deb ko'rsatardi.
_TRANSPORT_ERROR = "Server javob bermadi. Birozdan so'ng qayta urinib ko'ring."
_VALIDATION_ERROR = "Kiritilgan ma'lumot to'g'ri emas. Qaytadan kiriting."


def _readable_detail(payload) -> str:
    """FastAPI `detail` ni foydalanuvchiga ko'rsatiladigan matnga aylantiradi.

    422 da `detail` — pydantic xato lug'atlari RO'YXATI. `str()` qilinsa
    Telegramga `[{'type': 'string_pattern_mismatch', 'loc': [...]}]` ko'rinishida
    tushardi. Bu bosqichda validatsiyalanadigan maydonlar ko'payadi (kod, sana,
    GPA, enum), shuning uchun chegara shu yerda.
    """
    if isinstance(payload, str):
        return payload
    return _VALIDATION_ERROR


async def _request(method: str, path: str, *, headers=None, **kw):
    try:
        async with httpx.AsyncClient(base_url=_BASE, timeout=60) as client:
            r = await client.request(method, path, headers=headers, **kw)
    except httpx.HTTPError as exc:
        # Tarmoq/timeout — backend umuman javob bermadi. Bu yerda tutilmasa
        # aiogram handleridan ko'tarilib, foydalanuvchi HECH QANDAY javob
        # olmasdi (xato faqat bot logida qolardi).
        raise BackendError(503, _TRANSPORT_ERROR) from exc

    if r.status_code >= 400:
        payload = r.text
        if "application/json" in r.headers.get("content-type", ""):
            try:
                payload = r.json().get("detail", r.text)
            except ValueError:
                payload = r.text
        raise BackendError(r.status_code, _readable_detail(payload))
    return r


# ── Hisobni bog'lash (hali bog'lanmagan foydalanuvchi) ────────────────────

async def link_telegram(token: str, telegram_id: int) -> dict:
    """Web'da olingan bir martalik tokenni ishlatib Telegram ID ni bog'laydi.
    Parol bot orqali HECH QACHON so'ralmaydi — chat tarixida qolmasligi uchun."""
    r = await _request(
        "POST",
        "/auth/telegram/link/consume",
        headers=_bot_headers(),
        json={"token": token, "telegram_id": telegram_id},
    )
    return r.json()


async def bot_register(telegram_id: int, language: str) -> dict:
    """Botda POCHTASIZ hisob yaratadi (0017).

    Shaxs isboti — `telegram_id`: uni bot Telegram'dan oladi, foydalanuvchi
    yozmaydi. Idempotent: hisob bor bo'lsa o'sha qaytadi, ya'ni bot tarmoq
    xatosidan keyin xavfsiz qayta urinishi mumkin.
    """
    r = await _request(
        "POST", "/auth/bot/register", headers=_bot_headers(),
        json={"telegram_id": telegram_id, "language": language},
    )
    return r.json()


async def register_web_confirm(token: str, telegram_id: int) -> dict:
    """Web'da to'ldirilgan formani TASDIQLAYDI — hisob shu paytda yaratiladi."""
    r = await _request(
        "POST", "/auth/register/web/confirm", headers=_bot_headers(),
        json={"token": token, "telegram_id": telegram_id},
    )
    return r.json()


async def telegram_login_confirm(token: str, telegram_id: int) -> dict:
    """Brauzerdagi "Telegram orqali kirish" so'rovini tasdiqlaydi."""
    r = await _request(
        "POST", "/auth/telegram/login/confirm", headers=_bot_headers(),
        json={"token": token, "telegram_id": telegram_id},
    )
    return r.json()


async def bot_password_link(telegram_id: int) -> dict:
    """Web uchun parol o'rnatish havolasini oladi (0017).

    Pochtasiz talabaning YAGONA yo'li: `/auth/password/reset` pochta bilan
    ishlaydi va unga yozadigan manzil yo'q.
    """
    r = await _request(
        "POST", "/auth/bot/password", headers=_bot_headers(),
        json={"telegram_id": telegram_id},
    )
    return r.json()


async def password_confirm(token: str, telegram_id: int, approve: bool) -> dict:
    """Parol o'rnatish so'rovini tasdiqlaydi yoki rad etadi (qaror E/Q)."""
    r = await _request(
        "POST", "/auth/password/confirm", headers=_bot_headers(),
        json={"token": token, "telegram_id": telegram_id, "approve": approve},
    )
    return r.json()


async def programs(tg: int) -> list[dict]:
    """Yo'nalishlar ro'yxati — katalogdan, foydalanuvchi tilida."""
    return (await _request("GET", "/catalog/PROGRAM/options", headers=_svc_headers(tg))).json()


async def registration_status(tg: int) -> dict:
    """Anketa qayerda to'xtagan, tugaganmi va menyu ochiladimi (0022)."""
    return (await _request("GET", "/registration/me", headers=_svc_headers(tg))).json()


async def registration_answer(tg: int, step: str, value) -> dict:
    """Bitta javobni DARHOL yozadi; javobda keyingi qadam."""
    return (
        await _request(
            "PATCH", "/registration/me", headers=_svc_headers(tg),
            json={"step": step, "value": value},
        )
    ).json()


async def onboard(tg: int, payload: dict) -> dict:
    """Talaba profilini yaratadi (web'dagi bilan BIR XIL endpoint — reja §6)."""
    return (
        await _request("POST", "/students/me", headers=_svc_headers(tg), json=payload)
    ).json()


# ── Bog'langan foydalanuvchi (bot-service auth) ──────────────────────────

async def get_me(tg: int) -> dict:
    return (await _request("GET", "/auth/me", headers=_svc_headers(tg))).json()


async def set_language(tg: int, language: str) -> None:
    await _request("PATCH", "/auth/me", headers=_svc_headers(tg), json={"language": language})


async def get_documents(tg: int) -> list[dict]:
    return (await _request("GET", "/documents", headers=_svc_headers(tg))).json()


async def upload_document(tg: int, doc_type: str, filename: str, data: bytes, mime: str) -> dict:
    return (
        await _request(
            "POST",
            "/documents",
            headers=_svc_headers(tg),
            data={"doc_type": doc_type},
            files={"file": (filename, data, mime)},
        )
    ).json()


async def get_jobs(tg: int) -> list[dict]:
    return (await _request("GET", "/jobs", headers=_svc_headers(tg))).json()


async def apply(tg: int, job_id: str) -> dict:
    return (await _request("POST", f"/jobs/{job_id}/apply", headers=_svc_headers(tg))).json()


async def next_steps(tg: int) -> dict:
    """Keyingi qadamlar (5-bosqich) — matnlar serverda foydalanuvchi tilida."""
    return (await _request("GET", "/students/me/next-steps", headers=_svc_headers(tg))).json()


async def prepare(tg: int, job_id: str) -> dict:
    """Vakansiyaga tayyorgarlik (5-bosqich): vazifalar + AI maslahati."""
    return (
        await _request("POST", "/assistant/prepare", headers=_svc_headers(tg),
                       json={"job_id": job_id})
    ).json()


# ── Bandlik arizasi (web bilan BIR XIL endpointlar — reja §6) ───────────

async def open_draft(tg: int, req_type: str) -> dict:
    """Qoralamani ochadi yoki MAVJUDINI davom ettiradi (get-or-create).

    Javobdagi `next_field` — SERVER hisoblagan keyingi savol. Bot savol
    tartibini O'ZI BILMAYDI: aks holda web'da to'ldirilgan maydonni qayta
    so'rab, ikki kanal boshqa-boshqa tartibda ishlagan bo'lardi.
    """
    return (
        await _request("POST", f"/requests/me/draft/{req_type}", headers=_svc_headers(tg))
    ).json()


async def save_draft(tg: int, request_id: str, patch: dict) -> dict:
    """Bitta javobni saqlaydi. Har qadamdan keyin chaqiriladi — bot restart
    bo'lsa ham javoblar yo'qolmaydi (ular FSM'da emas, DB'da)."""
    return (
        await _request(
            "PATCH", f"/requests/me/draft/{request_id}",
            headers=_svc_headers(tg), json={"patch": patch},
        )
    ).json()


async def submit_request(tg: int, payload: dict) -> dict:
    return (
        await _request("POST", "/requests/me", headers=_svc_headers(tg), json=payload)
    ).json()


async def my_requests(tg: int) -> list[dict]:
    return (await _request("GET", "/requests/me", headers=_svc_headers(tg))).json()


async def regions(tg: int) -> list[dict]:
    return (await _request("GET", "/catalog/REGION/options", headers=_svc_headers(tg))).json()


async def get_applications(tg: int) -> list[dict]:
    return (await _request("GET", "/applications/me", headers=_svc_headers(tg))).json()


async def respond_consent(
    tg: int, candidacy_id: str, accept: bool, document_ids: list[str] | None = None
) -> dict:
    """Taklifga javob. Kanal `X-Telegram-Id` sarlavhasidan aniqlanadi, ya'ni
    rozilik dalilida "bot" yoziladi (`acting_channel`).

    `document_ids` — talaba TANLAGAN hujjatlar. Bo'sh bo'lsa korxona faqat
    maydonlarni ko'radi, faylni emas (reja §10).
    """
    return (
        await _request(
            "POST",
            f"/consents/candidacies/{candidacy_id}/respond",
            headers=_svc_headers(tg),
            json={"accept": accept, "document_ids": document_ids or []},
        )
    ).json()


async def my_consents(tg: int) -> list[dict]:
    return (await _request("GET", "/consents", headers=_svc_headers(tg))).json()


async def revoke_consent(tg: int, consent_id: str) -> dict:
    return (
        await _request(
            "POST", f"/consents/{consent_id}/revoke", headers=_svc_headers(tg)
        )
    ).json()


async def answer_followup(tg: int, token: str, yes: bool) -> dict:
    """Kuzatuv savoliga javob. Token BIR MARTALIK — ishlatilgach o'chadi."""
    return (
        await _request(
            "POST", f"/followups/{token}/answer",
            headers=_svc_headers(tg), json={"yes": yes},
        )
    ).json()


async def pending_followups(tg: int) -> list[dict]:
    return (await _request("GET", "/followups/pending", headers=_svc_headers(tg))).json()


async def assistant_chat(tg: int, messages: list[dict], mode: str = "career") -> dict:
    """`{"reply": str, "sources": [{"n", "title"}]}` — manbalar qaror LE."""
    r = await _request(
        "POST", "/assistant/chat", headers=_svc_headers(tg),
        json={"messages": messages, "mode": mode},
    )
    return r.json()


# ── Majburiy amaliyot (qaror LO) ──────────────────────────────────────────

async def practice_status(tg: int) -> dict:
    return (await _request("GET", "/practice/status", headers=_svc_headers(tg))).json()


async def practice_lookup(tg: int, stir: str) -> dict:
    return (await _request("POST", "/practice/company/lookup", headers=_svc_headers(tg),
                           json={"stir": stir})).json()


async def practice_apply(tg: int, stir: str, manual: dict | None) -> dict:
    return (await _request("POST", "/practice/apply", headers=_svc_headers(tg),
                           json={"stir": stir, "location_consent": True, "manual": manual})).json()


async def practice_site(tg: int, latitude: float, longitude: float) -> dict:
    return (await _request("POST", "/practice/site", headers=_svc_headers(tg),
                           json={"latitude": latitude, "longitude": longitude})).json()


async def practice_ping(tg: int, payload: dict) -> dict:
    """Jonli joylashuvning har yangilanishi. Soatni server hisoblaydi."""
    return (await _request("POST", "/practice/ping", headers=_svc_headers(tg), json=payload)).json()
