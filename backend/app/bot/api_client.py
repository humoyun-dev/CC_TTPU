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


async def _request(method: str, path: str, *, headers=None, **kw):
    async with httpx.AsyncClient(base_url=_BASE, timeout=60) as client:
        r = await client.request(method, path, headers=headers, **kw)
    if r.status_code >= 400:
        detail = r.json().get("detail", r.text) if "application/json" in r.headers.get(
            "content-type", ""
        ) else r.text
        raise BackendError(r.status_code, str(detail))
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


async def get_applications(tg: int) -> list[dict]:
    return (await _request("GET", "/applications/me", headers=_svc_headers(tg))).json()


async def assistant_chat(tg: int, messages: list[dict], mode: str = "career") -> str:
    r = await _request(
        "POST", "/assistant/chat", headers=_svc_headers(tg),
        json={"messages": messages, "mode": mode},
    )
    return r.json()["reply"]
