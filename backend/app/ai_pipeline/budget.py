"""AI byudjeti — kunlik chaqiruvlar chegarasi va sarf ko'rinishi.

KONTEKST: AI uchun alohida server YO'Q, ya'ni bulutli xizmat ishlatiladi
va har chaqiruv pul turadi. Kod xatosi yoki qaytarilib turgan worker bir
kechada butun oylik byudjetni yoqib yuborishi mumkin — bu CHEKLOV aynan
shundan himoya qiladi.

DEGRADATSIYA ALLAQACHON BOR: chegaradan oshganda xato ko'tariladi va
chaqiruvchilar uni MAVJUD xato yo'llari bilan yutadi:

    embed_text      -> `_safe_embed` None qaytaradi -> qator NAVBATDA
                       qoladi va ertaga qayta urinadi;
    score_candidate -> semantik ball `None` -> saralash QOIDALAR
                       bo'yicha ishlaydi (GPA, ko'nikma, til);
    verify_document -> worker xatoni yozadi, hujjat qo'lda tekshiruvga;
    chat            -> talabaga tushunarli xato matni.

Ya'ni chegara tizimni TO'XTATMAYDI — sifatni pasaytiradi va bu ataylab:
byudjet tugaganda ishlamay qolgandan ko'ra, sekinroq ishlagan yaxshi.

SANOQ REDISDA: u allaqachon bor (rate limiting, FSM, kodlar) va kun
oxirida o'zi eskiradi. Bazada saqlash har chaqiruvga yozuv qo'shardi.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime

from app.ai_pipeline.base import AIProvider
from app.core.config import settings

logger = logging.getLogger("ttpu.ai.budget")

_PREFIX = "ai:calls:"
# Sanoq kaliti ERTASIGA kerak emas: ikki kun yetarli zaxira (vaqt
# mintaqasi farqi va yarim tundagi so'rovlar uchun).
_TTL_SECONDS = 60 * 60 * 48

# Claude narxlari, USD / 1M token (kirish, chiqish) — 2026-10, 100K tokengacha prompt.
# Faqat TAXMINIY sarf ko'rsatish uchun; aniq hisob Anthropic konsolida (qaror LI).
_PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00)}


def usd(model: str, tokens_in: int, tokens_out: int) -> float:
    price = _PRICES.get(model)
    if price is None:
        return 0.0
    return (tokens_in * price[0] + tokens_out * price[1]) / 1_000_000


class AIBudgetExceeded(RuntimeError):
    """Kunlik chegaradan oshdi. Chaqiruvchilar buni ODDIY xato deb yutadi."""


def _today() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


async def _spend(method: str) -> None:
    """Chaqiruvni sanaydi va chegaradan oshgan bo'lsa RAD ETADI.

    Sanoq AVVAL, chaqiruv KEYIN: aks holda chegara har doim bir chaqiruvga
    kech qolardi va parallel worker'lar uni birdan oshirib yuborardi.
    """
    limit = settings.AI_DAILY_CALL_LIMIT
    if limit <= 0:  # 0 = cheksiz (development)
        return
    from app.core import tokens

    r = tokens.client()
    key = f"{_PREFIX}{_today()}"
    used = await r.incr(key)
    if used == 1:
        await r.expire(key, _TTL_SECONDS)
    # Usul bo'yicha ham sanaymiz — pul QAYERGA ketayotganini bilmasdan
    # optimizatsiya qilib bo'lmaydi.
    mkey = f"{key}:{method}"
    if await r.incr(mkey) == 1:
        await r.expire(mkey, _TTL_SECONDS)

    if used > limit:
        logger.error("AI kunlik chegarasi oshdi: %s/%s (%s)", used, limit, method)
        raise AIBudgetExceeded(
            f"AI kunlik chegarasi ({limit}) oshdi — ertaga tiklanadi"
        )


async def take_slot(name: str, limit: int) -> bool:
    """Qimmat model uchun kunlik urinish joyi (qaror LI). Chegara oshsa — False.

    Redis ishlamasa ham False: sanoqsiz qimmat modelga yo'l ochib qo'ygandan ko'ra
    zaxirasiz qolgan yaxshi (pul xavfi).
    """
    if limit <= 0:
        return False
    from app.core import tokens

    try:
        r = tokens.client()
        key = f"{_PREFIX}{_today()}:limit:{name}"
        used = await r.incr(key)
        if used == 1:
            await r.expire(key, _TTL_SECONDS)
        return used <= limit
    except Exception:  # noqa: BLE001
        logger.exception("AI chegara sanog'i ishlamadi (%s) — model o'tkazib yuboriladi", name)
        return False


async def _bump(*pairs: tuple[str, int]) -> None:
    from app.core import tokens

    try:
        r = tokens.client()
        for key, n in pairs:
            if n and await r.incrby(key, n) == n:
                await r.expire(key, _TTL_SECONDS)
    except Exception:  # noqa: BLE001 — sarf ko'rinishi AI javobini buzmasin
        logger.exception("AI sarf sanog'i yozilmadi")


async def record_served(name: str) -> None:
    """Qaysi provayder/model javob bergani — "AI sarfi" (qaror LI)."""
    await _bump((f"{_PREFIX}{_today()}:served:{name}", 1))


async def record_tokens(model: str, tokens_in: int, tokens_out: int) -> None:
    key = f"{_PREFIX}{_today()}:tokens:{model}"
    await _bump((f"{key}:in", tokens_in), (f"{key}:out", tokens_out))


async def usage() -> dict:
    """Bugungi sarf — `admin/ops/health` uchun."""
    from app.core import tokens

    r = tokens.client()
    key = f"{_PREFIX}{_today()}"
    total = await r.get(key)
    out = {
        "sana": _today(),
        "chegara": settings.AI_DAILY_CALL_LIMIT,
        "ishlatilgan": int(total) if total else 0,
        "usullar": {},
    }
    for m in ("embed_text", "score_candidate", "verify_document", "parse_resume",
              "review_cv", "chat"):
        v = await r.get(f"{key}:{m}")
        if v:
            out["usullar"][m] = int(v)
    # Qaysi model javob bergani va Claude'ning taxminiy narxi (qaror LI).
    names = [n for n in ("gemini", settings.ANTHROPIC_CHEAP_MODEL, settings.ANTHROPIC_STRONG_MODEL) if n]
    out["modellar"] = {}
    for n in names:
        v = await r.get(f"{key}:served:{n}")
        if v:
            out["modellar"][n] = int(v)
    out["claude_tokens"] = {}
    cost = 0.0
    for m in names[1:]:
        tin = int(await r.get(f"{key}:tokens:{m}:in") or 0)
        tout = int(await r.get(f"{key}:tokens:{m}:out") or 0)
        if tin or tout:
            out["claude_tokens"][m] = {"in": tin, "out": tout}
            cost += usd(m, tin, tout)
    out["claude_usd"] = round(cost, 4)
    limit = settings.AI_DAILY_CALL_LIMIT
    # Chegara yaqinlashgani OLDINDAN ko'rinishi kerak: "tugadi" xabari
    # kechikkan xabar.
    out["needs_attention"] = 1 if limit > 0 and out["ishlatilgan"] >= limit * 0.8 else 0
    return out


class BudgetedProvider(AIProvider):
    """Haqiqiy provayderni o'rab, har chaqiruvni sanaydigan qatlam.

    Metodlar QO'LDA yozilgan (`__getattr__` sehri emas): interfeys kichik
    va aniq, sehr esa yangi metod qo'shilganda uni JIMGINA sanoqdan
    chetda qoldirardi.
    """

    def __init__(self, inner: AIProvider):
        self._inner = inner
        self.name = f"budgeted:{inner.name}"

    async def verify_document(self, **kw):
        await _spend("verify_document")
        return await self._inner.verify_document(**kw)

    async def parse_resume(self, **kw):
        await _spend("parse_resume")
        return await self._inner.parse_resume(**kw)

    async def embed_text(self, text: str):
        await _spend("embed_text")
        return await self._inner.embed_text(text)

    async def score_candidate(self, **kw):
        await _spend("score_candidate")
        return await self._inner.score_candidate(**kw)

    async def review_cv(self, **kw):
        await _spend("review_cv")
        return await self._inner.review_cv(**kw)

    async def chat(self, **kw):
        await _spend("chat")
        return await self._inner.chat(**kw)
