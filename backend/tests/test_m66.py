"""M66 — Telegram Mini App initData: `signature` maydoni HMAC tekshiruviga kiradi.

    docker compose exec -T api python -m pytest -q tests/test_m66.py

Nuqson: `verify_telegram_init_data` `signature` ni data-check-string'dan olib
tashlardi. Telegram hujjati bo'yicha bot token bilan HMAC tekshiruvida "barcha
qabul qilingan maydonlar" (faqat `hash` dan tashqari) ishtirok etadi; `hash` va
`signature` ni birga chiqarish faqat uchinchi tomon Ed25519 tekshiruviga xos.
Yangi mijozlar (web.telegram.org/a, Bot API 8+) initData'ga `signature` qo'shadi —
natijada Mini App'dagi HAR BIR kirish 401 bo'lib, talaba login sahifasida qolardi
(staging'da haqiqiy Telegram bilan topildi). Sun'iy test ma'lumotida `signature`
yo'q edi, shuning uchun nuqson ko'rinmagan.

Testlar bazaga ulanmaydi: faqat imzo tekshiruvi.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlencode

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.security import verify_telegram_init_data  # noqa: E402

USER = {"id": 123456789, "first_name": "Aziza", "language_code": "uz"}


def _signed(fields: dict[str, str], token: str | None = None) -> str:
    """Telegram qanday imzolasa shunday: `hash` dan boshqa BARCHA maydon bo'yicha HMAC."""
    token = token or settings.TELEGRAM_BOT_TOKEN
    dcs = "\n".join(f"{k}={fields[k]}" for k in sorted(fields))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    return urlencode({**fields, "hash": hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()})


def _fields(**extra: str) -> dict[str, str]:
    return {"auth_date": str(int(time.time())), "query_id": "AAHdF6IQAAAAAN0XohDhrOrc",
            "user": json.dumps(USER, separators=(",", ":")), **extra}


def test_real_client_init_data_with_signature_is_accepted() -> None:
    # Haqiqiy mijoz shakli: auth_date, hash, query_id, signature, user.
    init = _signed(_fields(signature="x" * 86))
    assert verify_telegram_init_data(init)["id"] == USER["id"]


def test_init_data_without_signature_still_accepted() -> None:
    # Eski mijozlar `signature` yubormaydi — ular uchun hech narsa o'zgarmaydi.
    assert verify_telegram_init_data(_signed(_fields()))["id"] == USER["id"]


def test_signature_is_covered_by_hash() -> None:
    # `signature` imzo ostida: uni almashtirish hash'ni buzadi (avval jimgina o'tib ketardi).
    init = _signed(_fields(signature="a" * 86)).replace("a" * 86, "b" * 86)
    with pytest.raises(HTTPException) as exc:
        verify_telegram_init_data(init)
    assert exc.value.status_code == 401


def test_foreign_bot_token_rejected() -> None:
    init = _signed(_fields(signature="x" * 86), token="999:other-bot")
    with pytest.raises(HTTPException) as exc:
        verify_telegram_init_data(init)
    assert exc.value.status_code == 401


# ── Mini App menyu tugmasi (bot ishga tushganda) ──────────────────────────────
class _FakeBot:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list = []
        self.fail = fail

    async def set_chat_menu_button(self, *, menu_button) -> bool:
        if self.fail:
            raise RuntimeError("telegram yiqildi")
        self.calls.append(menu_button)
        return True


@pytest.mark.asyncio
async def test_menu_button_untouched_when_disabled(monkeypatch) -> None:
    # Standart o'chiq: tugma DARHOL hammaga ko'rinadi — egasi ongli yoqmaguncha tegilmaydi.
    from app.bot.bot_instance import configure_menu_button

    monkeypatch.setattr(settings, "TELEGRAM_MINI_APP_MENU", False)
    bot = _FakeBot()
    assert await configure_menu_button(bot) is False
    assert bot.calls == []


@pytest.mark.asyncio
async def test_menu_button_points_to_public_url(monkeypatch) -> None:
    from app.bot.bot_instance import configure_menu_button

    monkeypatch.setattr(settings, "TELEGRAM_MINI_APP_MENU", True)
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "https://example.uz")
    bot = _FakeBot()
    assert await configure_menu_button(bot) is True
    (button,) = bot.calls
    assert button.web_app.url == "https://example.uz/"
    assert button.text  # tarjima kaliti topilgan, xom kalit emas
    assert button.text != "menu.webapp"


@pytest.mark.asyncio
async def test_menu_button_requires_https(monkeypatch) -> None:
    # Telegram http Mini App'ni rad etadi — so'rov yubormasdan o'tkazib yuboramiz.
    from app.bot.bot_instance import configure_menu_button

    monkeypatch.setattr(settings, "TELEGRAM_MINI_APP_MENU", True)
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "http://localhost:8080")
    bot = _FakeBot()
    assert await configure_menu_button(bot) is False
    assert bot.calls == []


@pytest.mark.asyncio
async def test_menu_button_failure_does_not_stop_bot(monkeypatch) -> None:
    from app.bot.bot_instance import configure_menu_button

    monkeypatch.setattr(settings, "TELEGRAM_MINI_APP_MENU", True)
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "https://example.uz")
    assert await configure_menu_button(_FakeBot(fail=True)) is False
