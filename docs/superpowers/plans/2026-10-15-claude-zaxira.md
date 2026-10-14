# Claude — Gemini zaxirasi — amalga oshirish rejasi

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Gemini ishlamaganda AI ishlari Claude Haiku'ga, u ham ishlamasa Claude Sonnet'ga o'tadi; arzon model maksimal ishlatiladi, sarf "AI sarfi" da ko'rinadi.

**Architecture:** Yangi `AnthropicProvider(model)` (Claude SDK, tuzilgan javob `messages.parse`) va `FallbackProvider(primary, backups)` (navbatma-navbat sinash; `FatalAIError` — zanjirni to'xtatadi, `ProviderSkipped` — o'tkazib yuboradi). `factory.get_ai_provider()` kalit bo'lsa `BudgetedProvider(FallbackProvider(Gemini, [Haiku, Sonnet]))` quradi. Javob sxemalari va ikki prompt umumiy faylga chiqadi. Sonnet kunlik chegarasi va sarf sanog'i — `budget.py` (Redis).

**Tech Stack:** Python 3.11, FastAPI, `anthropic==1.14.0` (async, `httpx2` ustida), `google-genai`, Redis, pytest, React 19 (admin).

**Spec:** `docs/superpowers/specs/2026-10-15-claude-zaxira-design.md` (qaror LI)

> **Yakuniy review tuzatishi (2026-10-15):** quyidagi 3-vazifa kodidagi `max_tokens=4096` va `messages.parse` o'rniga `max_tokens=16000` va `messages.create` + `output_config.format` (qo'lda tekshiruv, sanoq tekshiruvdan oldin) qo'llangan — spec §4 ga qarang.

## Global Constraints

- Foydalanuvchi bilan muloqot, kod izohlari, commit va UI matni — **o'zbekcha**; commit: `feat(ai): … (qaror LI)`.
- Model ID'lari aynan: `claude-haiku-5-5`, `claude-sonnet-5-5` (sana qo'shimchasisiz).
- Claude so'rovida **harorat (`temperature`) yuborilmaydi**; `thinking={"type": "adaptive"}`, `output_config={"effort": "low"}`, `max_tokens=4096`; mijoz `timeout=60.0`, `max_retries=1`.
- `ANTHROPIC_API_KEY` bo'sh bo'lsa xatti-harakat **hozirgidek** (faqat Gemini). `AI_PROVIDER=local` o'zgarmaydi.
- Embedding faqat Gemini'da — zaxira yo'q.
- Testlar haqiqiy AI chaqirmaydi: Claude testlari soxta mijoz (`client=`) bilan; `tests/conftest.py` dagi `AI_CALL_SITES` ga yangi modul kerak emas (yangi fayllar `get_ai_provider` ni import qilmaydi).
- `httpx==0.28.1` pin'iga tegilmaydi (`anthropic` 1.x `httpx2` ishlatadi).
- Admin lokallari uch tilda bir xil (`npm run build` → `check:locales`), interpolatsiya `{{x}}`.
- Haqiqiy Claude kaliti repozitoriyga, rejaga, logga YOZILMAYDI — faqat gitignore qilingan `backend/.env` da (dev) va serverdagi `.env` da (prod).

## Ishga tushirish

```bash
open -a Docker   # demon o'chiq bo'lsa
cd backend
# MinIO rasmi yuklanmaydi — usiz (xotira: ttpu-dev-stack-port-conflict)
printf 'services:\n  redis:\n    ports: !reset []\n  api:\n    ports: !reset []\n    depends_on: !override\n      db: { condition: service_healthy }\n      redis: { condition: service_healthy }\n' > "$SCRATCH/ttpu-override.yml"
docker compose -f docker-compose.yml -f "$SCRATCH/ttpu-override.yml" up -d db redis api
docker compose exec -T api pip install -q anthropic==1.14.0   # konteyner qayta yaratilsa — qayta o'rnatiladi
docker compose exec -T api python -m pytest -q tests/test_m61.py
docker compose exec -T api ruff check app tests scripts main.py
```

## Review Focus

1. **Suhbat oynasi yordamchi xabari bilan boshlanadi** (`assistant_service`: `turns[-window:]`, oyna juft, oxiri foydalanuvchi) — Claude 400 bermasin: boshidagi yordamchi xabari tashlanadi, ketma-ket bir xil rollar birlashadi → 3-vazifa `test_chat_turns_are_normalised`.
2. **Redis ishlamaydi** — sarf sanog'i AI javobini buzmasin; Sonnet joyi yopiq (pul xavfi) → 2-vazifa `test_redis_down_does_not_break_ai`.
3. **So'rovning o'zi noto'g'ri** (katta PDF — 400/413, kalit noto'g'ri — 401) — Sonnet'ga pul sarflab o'tilmaydi → 3-vazifa `test_request_errors_are_fatal_others_retryable`.
4. **`ANTHROPIC_SONNET_TASKS` da imlo xatosi** (`skoring`) — jimgina e'tiborsiz qolmasin, ishga tushishda xato → 2-vazifa `test_unknown_sonnet_task_is_rejected`.
5. **Gemini va Haiku yiqildi, Sonnet chegarasi tugagan** — chaqiruvchi chalkash "chegara" emas, haqiqiy (oxirgi urinilgan) xatoni oladi → 4-vazifa `test_skipped_keeps_previous_error`.

---

### Task 1: Umumiy javob sxemalari, promptlar va xato turlari

**Files:**
- Create: `backend/app/ai_pipeline/output_schemas.py`
- Modify: `backend/app/ai_pipeline/providers/gemini.py` (sxema klasslari → import; `resume_prompt`, `chat_system`)
- Modify: `backend/app/ai_pipeline/prompts/__init__.py` (`chat_system`, `resume_prompt`)
- Modify: `backend/app/ai_pipeline/base.py` (`FatalAIError`, `ProviderSkipped`)
- Create: `backend/tests/test_m61.py`

**Interfaces:**
- Produces: `output_schemas.DocumentOut`, `ResumeOut`, `MatchOut`, `CVIssueOut`, `CVReviewOut` (pydantic, `raw` yo'q); `prompts.chat_system(system: str | None, language: str) -> str`; `prompts.resume_prompt(language: str) -> str`; `base.FatalAIError(RuntimeError)`, `base.ProviderSkipped(Exception)`. `gemini._GDoc` va boshqa eski nomlar — `output_schemas` dagi klasslarning o'zi (taxallus).

- [ ] **Step 1: Muvaffaqiyatsiz testlar**

`backend/tests/test_m61.py`:

```python
"""M61 — Claude (Anthropic) Gemini'ning zaxirasi (qaror LI).

    docker compose exec -T api python -m pytest -q tests/test_m61.py
"""
from __future__ import annotations

import os
import sys
import types
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens

    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


# ── 1. Umumiy sxemalar va promptlar ───────────────────────────────────────

def test_shared_schemas_match_result_types() -> None:
    """Gemini va Claude BITTA sxemadan to'ldiradi — natija turlari bilan maydonlar bir xil."""
    from app.ai_pipeline import output_schemas as o
    from app.ai_pipeline import schemas as s
    from app.ai_pipeline.providers import gemini

    for out, res in ((o.DocumentOut, s.DocumentVerificationResult), (o.ResumeOut, s.ResumeParseResult),
                     (o.MatchOut, s.CandidateMatchResult), (o.CVReviewOut, s.CVReviewResult)):
        assert set(out.model_fields) == set(res.model_fields) - {"raw"}, out
    assert gemini._GDoc is o.DocumentOut, "eski nom saqlanadi (test_m7)"


def test_prompts_carry_language() -> None:
    from app.ai_pipeline.prompts import chat_system, resume_prompt

    assert chat_system("Siz maslahatchisiz.", "ru") == "Siz maslahatchisiz.\nJavobni rus tilida ber."
    assert chat_system(None, "en") == "Javobni ingliz tilida ber."
    assert "summary maydonini o'zbek tilida" in resume_prompt("uz")
```

- [ ] **Step 2: Muvaffaqiyatsizligini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m61.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.ai_pipeline.output_schemas'`, `ImportError: cannot import name 'chat_system'`

- [ ] **Step 3: `output_schemas.py`**

```python
"""Modelga beriladigan JAVOB SXEMALARI — Gemini va Claude uchun umumiy (qaror LI).

`schemas.py` dagi natija turlari chaqiruvchilar uchun (`raw` bilan); bular esa modelning
o'zi to'ldiradigan shakl. Ikkala provayder bitta sxemadan foydalanadi — zaxiraga o'tilganda
javob shakli o'zgarmaydi.
"""
from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field


class DocumentOut(BaseModel):
    certificate_type: str
    extracted_name: str | None = None
    serial_number: str | None = None
    score_or_grade: str | None = None
    issue_date: date | None = None
    expiry_date: date | None = None
    is_visually_tampered: bool = False
    anomaly_reason: str | None = None
    confidence_score: float = Field(ge=0, le=100)
    language_code: str | None = None
    cefr_level: str | None = None
    organization: str | None = None
    position: str | None = None


class ResumeOut(BaseModel):
    full_name: str | None = None
    emails: list[str] = Field(default_factory=list)
    phones: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    education: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    ats_score: float | None = None
    summary: str | None = None


class MatchOut(BaseModel):
    semantic_score: float = Field(ge=0, le=100)
    reasoning: str
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)


class CVIssueOut(BaseModel):
    section: str
    problem: str
    suggestion: str


class CVReviewOut(BaseModel):
    summary: str
    issues: list[CVIssueOut] = Field(default_factory=list)
    skills_to_highlight: list[str] = Field(default_factory=list)
    skills_to_learn: list[str] = Field(default_factory=list)
```

- [ ] **Step 4: Promptlar va xato turlari**

`backend/app/ai_pipeline/prompts/__init__.py` oxiriga:

```python


def chat_system(system: str | None, language: str) -> str:
    """Chat tizim ko'rsatmasi + javob tili — Gemini va Claude uchun bir xil (qaror LI)."""
    return f"{(system + chr(10)) if system else ''}Javobni {lang_name(language)} tilida ber."


def resume_prompt(language: str) -> str:
    """CV o'qish ko'rsatmasi (fayl yoki matndan keyin) — ikkala provayder uchun bir xil."""
    return (
        "Ushbu CV'ni strukturaga ajrating va ATS mosligini 0-100 oralig'ida baholang. "
        f"summary maydonini {lang_name(language)} tilida yozing. "
        "Faqat berilgan JSON sxema bo'yicha javob bering."
    )
```

`backend/app/ai_pipeline/base.py` — `class AIProvider(ABC):` dan OLDIN:

```python
class FatalAIError(RuntimeError):
    """So'rovning O'ZI noto'g'ri (400/413, kalit 401/403, o'qilmaydigan fayl turi) — boshqa
    modelga o'tish befoyda, faqat pul ketadi. Zaxira zanjiri buni darhol qaytaradi (qaror LI)."""


class ProviderSkipped(Exception):
    """Provayder bu so'rovni ATAYLAB bajarmaydi (kunlik chegara yoki vazifa istisnosi).
    Zaxira zanjiri keyingisiga o'tadi, OLDINGI xato saqlanadi (qaror LI)."""


```

- [ ] **Step 5: Gemini umumiy qismlardan foydalanadi**

`backend/app/ai_pipeline/providers/gemini.py`:
1. `class _GDoc` … `class _GCVReview` (beshta klass) o'chiriladi; ularning o'rniga importlar blokiga:

```python
# Eski nomlar — umumiy sxemaning o'zi (qaror LI; `test_m7` ham shu nomni ishlatadi).
from app.ai_pipeline.output_schemas import CVReviewOut as _GCVReview
from app.ai_pipeline.output_schemas import DocumentOut as _GDoc
from app.ai_pipeline.output_schemas import MatchOut as _GMatch
from app.ai_pipeline.output_schemas import ResumeOut as _GResume
```

2. `from app.ai_pipeline.prompts import lang_name` → `from app.ai_pipeline.prompts import chat_system, resume_prompt`.
3. `parse_resume` da `lang = lang_name(language)` qatori va `contents.append("Ushbu CV'ni …")` (uch qatorli matn) o'rniga: `contents.append(resume_prompt(language))`.
4. `chat` da `sys_instr = f"{(system + chr(10)) if system else ''}Javobni {lang_name(language)} tilida ber."` → `sys_instr = chat_system(system, language)`.
5. `ruff check` ko'rsatgan ishlatilmaydigan importlarni olib tashlang (`date`, `BaseModel`, `Field`).

- [ ] **Step 6: O'tishini tekshirish (Gemini testlari bilan)**

Run: `docker compose exec -T api python -m pytest -q tests/test_m61.py tests/test_m7.py && docker compose exec -T api ruff check app tests`
Expected: PASS; ruff toza.

- [ ] **Step 7: Commit**

```bash
git add backend/app/ai_pipeline backend/tests/test_m61.py
git commit -m "refactor(ai): javob sxemalari va promptlar umumiy — Gemini va Claude uchun bitta (qaror LI)"
```

---

### Task 2: Sozlamalar va sarf hisobi (`budget.py`)

**Files:**
- Modify: `backend/app/core/config.py` (ANTHROPIC_* sozlamalari, `anthropic_sonnet_tasks`, tekshiruvchi)
- Modify: `backend/app/ai_pipeline/budget.py` (`usd`, `take_slot`, `record_served`, `record_tokens`, `usage()` kengayadi)
- Test: `backend/tests/test_m61.py`

**Interfaces:**
- Produces: `settings.ANTHROPIC_API_KEY: str`, `ANTHROPIC_CHEAP_MODEL: str = "claude-haiku-5-5"`, `ANTHROPIC_STRONG_MODEL: str = "claude-sonnet-5-5"`, `ANTHROPIC_SONNET_DAILY_LIMIT: int = 50`, `ANTHROPIC_SONNET_TASKS: str = ""`, `settings.anthropic_sonnet_tasks -> frozenset[str]`; `budget.usd(model, tokens_in, tokens_out) -> float`; `async budget.take_slot(name: str, limit: int) -> bool`; `async budget.record_served(name: str) -> None`; `async budget.record_tokens(model: str, tokens_in: int, tokens_out: int) -> None`; `usage()` qo'shimcha kalitlari: `modellar: dict[str, int]`, `claude_tokens: dict[str, {"in": int, "out": int}]`, `claude_usd: float`.

- [ ] **Step 1: Muvaffaqiyatsiz testlar**

`backend/tests/test_m61.py` oxiriga:

```python
# ── 2. Sozlamalar va sarf hisobi ──────────────────────────────────────────

def test_unknown_sonnet_task_is_rejected() -> None:
    """Imlo xatosi (`skoring`) jimgina e'tiborsiz qolsa, Haiku'ni chetlash umuman ishlamasdi."""
    from pydantic import ValidationError

    from app.core.config import Settings

    with pytest.raises(ValidationError):
        Settings(ANTHROPIC_SONNET_TASKS="score_candidate,skoring")
    s = Settings(ANTHROPIC_SONNET_TASKS=" score_candidate , chat")
    assert s.anthropic_sonnet_tasks == {"score_candidate", "chat"}
    assert Settings().anthropic_sonnet_tasks == frozenset()


def test_usd_estimate() -> None:
    from app.ai_pipeline.budget import usd

    assert usd("claude-haiku-5-5", 1_000_000, 1_000_000) == pytest.approx(0.60)
    assert usd("claude-sonnet-5-5", 1000, 1000) == pytest.approx(0.012)
    assert usd("gemini", 10**6, 10**6) == 0.0


async def test_take_slot_daily_limit() -> None:
    from app.ai_pipeline import budget
    from app.core import tokens

    name = f"m61-{uuid.uuid4().hex[:8]}"
    key = f"{budget._PREFIX}{budget._today()}:limit:{name}"
    try:
        assert [await budget.take_slot(name, 2) for _ in range(3)] == [True, True, False]
        assert await budget.take_slot(name, 0) is False, "0 — urinilmaydi"
    finally:
        await tokens.client().delete(key)


async def test_usage_shows_models_tokens_and_cost(monkeypatch) -> None:
    from app.ai_pipeline import budget
    from app.core import tokens
    from app.core.config import settings

    model = f"claude-m61-{uuid.uuid4().hex[:6]}"
    monkeypatch.setitem(budget._PRICES, model, (1.0, 2.0))
    monkeypatch.setattr(settings, "ANTHROPIC_CHEAP_MODEL", model)
    monkeypatch.setattr(settings, "ANTHROPIC_STRONG_MODEL", "")
    base = f"{budget._PREFIX}{budget._today()}"
    keys = [f"{base}:served:{model}", f"{base}:tokens:{model}:in", f"{base}:tokens:{model}:out"]
    try:
        await budget.record_served(model)
        await budget.record_tokens(model, 1000, 500)
        use = await budget.usage()
        assert use["modellar"][model] == 1
        assert use["claude_tokens"][model] == {"in": 1000, "out": 500}
        assert use["claude_usd"] == pytest.approx(0.002)
    finally:
        await tokens.client().delete(*keys)


async def test_redis_down_does_not_break_ai(monkeypatch) -> None:
    """Sarf sanog'i — ko'rinish uchun; u yiqilsa AI javobi yiqilmasin. Sonnet joyi esa YOPIQ."""
    from app.ai_pipeline import budget
    from app.core import tokens

    def boom():
        raise ConnectionError("redis yo'q")

    monkeypatch.setattr(tokens, "client", boom)
    await budget.record_served("gemini")
    await budget.record_tokens("claude-haiku-5-5", 10, 5)
    assert await budget.take_slot("claude-sonnet-5-5", 50) is False
```

- [ ] **Step 2: Muvaffaqiyatsizligini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m61.py -k "sonnet_task or usd or take_slot or usage_shows or redis_down"`
Expected: FAIL — `ValidationError`/`AttributeError: ... 'anthropic_sonnet_tasks'`, `ImportError: cannot import name 'usd'`

- [ ] **Step 3: Sozlamalar**

`backend/app/core/config.py` — `GEMINI_EMBEDDING_MODEL: str = "gemini-embedding-001"` qatoridan keyin:

```python

    # ── Claude (Anthropic) — Gemini'ning ZAXIRASI (qaror LI) ────────────────
    # Kalit bo'sh — zaxira o'chiq, hammasi hozirgidek faqat Gemini'da. Tartib:
    # Gemini zanjiri -> arzon model (Haiku) -> kuchli model (Sonnet, oxirgi chora).
    # Embedding'da zaxira yo'q: Anthropic'da embedding yo'q, vektor fazosi aralashmaydi.
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_CHEAP_MODEL: str = "claude-haiku-5-5"
    ANTHROPIC_STRONG_MODEL: str = "claude-sonnet-5-5"   # bo'sh — Sonnet ishlatilmaydi
    # Sonnet Haiku'dan 20 barobar qimmat: kunlik urinishlar chegarasi (0 — urinilmaydi).
    ANTHROPIC_SONNET_DAILY_LIMIT: int = 50
    # Haiku'ni chetlab to'g'ri Sonnet'ga boradigan vazifalar (vergul bilan). Faqat
    # `scripts.ai_eval --model` Haiku'ni sifatsiz ko'rsatgan vazifa yoziladi.
    ANTHROPIC_SONNET_TASKS: str = ""
```

`gemini_light_models` xususiyatidan keyin:

```python

    @property
    def anthropic_sonnet_tasks(self) -> frozenset[str]:
        return frozenset(t.strip() for t in self.ANTHROPIC_SONNET_TASKS.split(",") if t.strip())
```

`_non_empty_chain` tekshiruvchisidan keyin:

```python

    @field_validator("ANTHROPIC_SONNET_TASKS")
    @classmethod
    def _known_tasks(cls, v: str) -> str:
        # Imlo xatosi jimgina e'tiborsiz qolsa, Haiku'ni chetlash umuman ishlamasdi.
        known = {"verify_document", "parse_resume", "score_candidate", "review_cv", "chat"}
        bad = {t.strip() for t in v.split(",") if t.strip()} - known
        if bad:
            raise ValueError(f"ANTHROPIC_SONNET_TASKS: noma'lum vazifa {sorted(bad)}; mumkin: {sorted(known)}")
        return v
```

- [ ] **Step 4: `budget.py`**

`_TTL_SECONDS = …` qatoridan keyin:

```python

# Claude narxlari, USD / 1M token (kirish, chiqish) — 2026-10, 100K tokengacha prompt.
# Faqat TAXMINIY sarf ko'rsatish uchun; aniq hisob Anthropic konsolida (qaror LI).
_PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.00, 10.00)}


def usd(model: str, tokens_in: int, tokens_out: int) -> float:
    price = _PRICES.get(model)
    if price is None:
        return 0.0
    return (tokens_in * price[0] + tokens_out * price[1]) / 1_000_000
```

`async def usage()` dan OLDIN:

```python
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
```

`usage()` ichida `limit = settings.AI_DAILY_CALL_LIMIT` qatoridan OLDIN:

```python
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
```

- [ ] **Step 5: O'tishini tekshirish (byudjet testlari bilan)**

Run: `docker compose exec -T api python -m pytest -q tests/test_m61.py tests/test_m31.py && docker compose exec -T api ruff check app tests`
Expected: PASS; ruff toza.

- [ ] **Step 6: Commit**

```bash
git add backend/app/core/config.py backend/app/ai_pipeline/budget.py backend/tests/test_m61.py
git commit -m "feat(ai): Claude sozlamalari, Sonnet kunlik chegarasi va sarf hisobi (qaror LI)"
```

---

### Task 3: Claude provayderi (`providers/anthropic.py`)

**Files:**
- Modify: `backend/requirements.txt` (`anthropic==1.14.0`)
- Create: `backend/app/ai_pipeline/providers/anthropic.py`
- Test: `backend/tests/test_m61.py`

**Interfaces:**
- Consumes: Task 1 `output_schemas.*`, `chat_system`, `resume_prompt`, `FatalAIError`, `ProviderSkipped`; Task 2 `budget.take_slot`, `budget.record_tokens`, `settings.ANTHROPIC_API_KEY`.
- Produces: `AnthropicProvider(model: str, *, daily_limit: int | None = None, skip_tasks: frozenset[str] = frozenset(), client=None)` — atributlar `model`, `name = f"anthropic:{model}"`; 5 ta `AIProvider` metodi; `embed_text` → `NotImplementedError`.

- [ ] **Step 1: Kutubxona**

`backend/requirements.txt` — `google-genai>=1.0,<2` qatoridan keyin:

```
# Claude (Anthropic) — Gemini zaxirasi (qaror LI). 1.x `httpx2` ustida — mavjud `httpx` ga tegmaydi.
anthropic==1.14.0
```

Run: `docker compose exec -T api pip install -q anthropic==1.14.0 && docker compose exec -T api python -c "import anthropic, httpx; print(anthropic.__version__, httpx.__version__)"`
Expected: `1.14.0 0.28.1`

- [ ] **Step 2: Muvaffaqiyatsiz testlar**

`backend/tests/test_m61.py` oxiriga:

```python
# ── 3. Claude provayderi ──────────────────────────────────────────────────

class _Messages:
    """Soxta `client.messages`: chaqiruvlarni yozadi, berilgan javob yoki xatoni qaytaradi."""

    def __init__(self, resp=None, exc=None):
        self.resp, self.exc, self.calls = resp, exc, []

    async def parse(self, **kw):
        self.calls.append(("parse", kw))
        if self.exc:
            raise self.exc
        return self.resp

    async def create(self, **kw):
        self.calls.append(("create", kw))
        if self.exc:
            raise self.exc
        return self.resp


def _fake(resp=None, exc=None):
    return types.SimpleNamespace(messages=_Messages(resp, exc))


def _resp(parsed=None, text=None, stop="end_turn"):
    content = [types.SimpleNamespace(type="thinking", thinking="")]
    if text is not None:
        content.append(types.SimpleNamespace(type="text", text=text))
    return types.SimpleNamespace(stop_reason=stop, parsed_output=parsed, content=content,
                                 usage=types.SimpleNamespace(input_tokens=120, output_tokens=30))


@pytest.fixture
def spent(monkeypatch):
    """Sarf sanog'ini Redis o'rniga ro'yxatga yozadi (dev hisoblagichlari ifloslanmasin)."""
    from app.ai_pipeline import budget

    log: list = []

    async def tokens_(model, tin, tout):
        log.append(("tokens", model, tin, tout))

    async def served(name):
        log.append(("served", name))

    monkeypatch.setattr(budget, "record_tokens", tokens_)
    monkeypatch.setattr(budget, "record_served", served)
    return log


def _claude(client, **kw):
    from app.ai_pipeline.providers.anthropic import AnthropicProvider

    return AnthropicProvider("claude-haiku-5-5", client=client, **kw)


async def test_pdf_goes_as_document_with_cheapest_settings(spent) -> None:
    from app.ai_pipeline.output_schemas import DocumentOut
    from app.ai_pipeline.schemas import DocumentVerificationResult
    from app.models.enums import DocType

    client = _fake(_resp(DocumentOut(certificate_type="IELTS", confidence_score=93)))
    res = await _claude(client).verify_document(file_bytes=b"%PDF-1.7 ...", mime_type="application/pdf",
                                                doc_type=DocType.LANGUAGE_CERTIFICATE, language="uz")
    ((kind, kw),) = client.messages.calls
    assert kind == "parse" and kw["output_format"] is DocumentOut
    assert kw["model"] == "claude-haiku-5-5" and kw["max_tokens"] == 4096
    assert kw["thinking"] == {"type": "adaptive"} and kw["output_config"] == {"effort": "low"}
    assert "temperature" not in kw
    doc, prompt = kw["messages"][0]["content"]
    assert doc["type"] == "document" and doc["source"]["media_type"] == "application/pdf"
    assert prompt["type"] == "text"
    assert isinstance(res, DocumentVerificationResult) and res.certificate_type == "IELTS"
    assert res.raw["confidence_score"] == 93
    assert ("tokens", "claude-haiku-5-5", 120, 30) in spent


async def test_image_block_and_unknown_type_is_fatal(spent) -> None:
    from app.ai_pipeline.base import FatalAIError
    from app.ai_pipeline.output_schemas import DocumentOut
    from app.models.enums import DocType

    client = _fake(_resp(DocumentOut(certificate_type="X", confidence_score=50)))
    await _claude(client).verify_document(file_bytes=b"\x89PNG", mime_type="image/png",
                                          doc_type=DocType.RESUME_CV)
    assert client.messages.calls[0][1]["messages"][0]["content"][0]["type"] == "image"
    client = _fake()
    with pytest.raises(FatalAIError):
        await _claude(client).verify_document(file_bytes=b"PK", mime_type="application/zip",
                                              doc_type=DocType.RESUME_CV)
    assert client.messages.calls == [], "o'qilmaydigan fayl API'ga yuborilmaydi"


async def test_incomplete_answers_are_retryable(spent) -> None:
    """Rad etish, uzilgan javob, sxemaga mos kelmagan javob — boshqa model yordam berishi mumkin."""
    from app.ai_pipeline.base import FatalAIError
    from app.ai_pipeline.output_schemas import MatchOut

    ok = MatchOut(semantic_score=70, reasoning="mos")
    for resp in (_resp(ok, stop="refusal"), _resp(ok, stop="max_tokens"), _resp(None)):
        with pytest.raises(RuntimeError) as err:
            await _claude(_fake(resp)).score_candidate(job_context={}, candidate_context={})
        assert not isinstance(err.value, FatalAIError), resp.stop_reason


async def test_request_errors_are_fatal_others_retryable(spent) -> None:
    import anthropic
    import httpx2

    from app.ai_pipeline.base import FatalAIError

    def err(cls, code):
        req = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
        return cls("xato", response=httpx2.Response(code, request=req), body=None)

    for exc in (err(anthropic.BadRequestError, 400), err(anthropic.APIStatusError, 413),
                err(anthropic.AuthenticationError, 401), err(anthropic.PermissionDeniedError, 403)):
        with pytest.raises(FatalAIError):
            await _claude(_fake(exc=exc)).chat(messages=[_msg("user", "Salom")])
    for exc in (err(anthropic.RateLimitError, 429), err(anthropic.InternalServerError, 529),
                err(anthropic.NotFoundError, 404)):
        with pytest.raises(type(exc)):
            await _claude(_fake(exc=exc)).chat(messages=[_msg("user", "Salom")])


def _msg(role, content):
    from app.ai_pipeline.schemas import ChatMessage

    return ChatMessage(role=role, content=content)


async def test_chat_turns_are_normalised(spent) -> None:
    """Server oynasi (`turns[-window:]`) yordamchi xabari bilan boshlanishi mumkin — Claude 400 bermasin."""
    client = _fake(_resp(text="Javob"))
    reply = await _claude(client).chat(
        messages=[_msg("assistant", "Salom!"), _msg("user", "Savol 1"), _msg("user", "Savol 2"),
                  _msg("assistant", "Javob 1"), _msg("user", "Savol 3")],
        system="Siz maslahatchisiz.", language="ru", temperature=0.9,
    )
    ((kind, kw),) = client.messages.calls
    assert kind == "create" and reply == "Javob"
    assert kw["messages"] == [
        {"role": "user", "content": "Savol 1\n\nSavol 2"},
        {"role": "assistant", "content": "Javob 1"},
        {"role": "user", "content": "Savol 3"},
    ]
    assert kw["system"] == "Siz maslahatchisiz.\nJavobni rus tilida ber."
    assert "temperature" not in kw


async def test_skip_tasks_and_daily_limit(spent) -> None:
    from app.ai_pipeline import budget
    from app.ai_pipeline.base import ProviderSkipped
    from app.ai_pipeline.output_schemas import MatchOut
    from app.ai_pipeline.providers.anthropic import AnthropicProvider
    from app.core import tokens

    client = _fake(_resp(text="x"))
    with pytest.raises(ProviderSkipped):
        await _claude(client, skip_tasks=frozenset({"chat"})).chat(messages=[_msg("user", "Salom")])
    assert client.messages.calls == []

    model = f"claude-m61-{uuid.uuid4().hex[:6]}"
    client = _fake(_resp(MatchOut(semantic_score=60, reasoning="ok")))
    p = AnthropicProvider(model, daily_limit=1, client=client)
    try:
        await p.score_candidate(job_context={}, candidate_context={})
        with pytest.raises(ProviderSkipped):
            await p.score_candidate(job_context={}, candidate_context={})
        assert len(client.messages.calls) == 1
    finally:
        await tokens.client().delete(f"{budget._PREFIX}{budget._today()}:limit:{model}")


async def test_claude_has_no_embeddings() -> None:
    with pytest.raises(NotImplementedError):
        await _claude(_fake()).embed_text("matn")
```

- [ ] **Step 3: Muvaffaqiyatsizligini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m61.py -k "pdf_goes or image_block or incomplete or request_errors or turns_are or skip_tasks or no_embeddings"`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.ai_pipeline.providers.anthropic'`

- [ ] **Step 4: Provayder**

`backend/app/ai_pipeline/providers/anthropic.py`:

```python
"""Claude (Anthropic) provayderi — Gemini'ning zaxirasi (qaror LI).

Bitta model bilan ishlaydi; zanjirni (`FallbackProvider`) fabrika quradi: Gemini -> Haiku -> Sonnet.
Eng arzon sozlama: moslashuvchan o'ylash, kuch `low`. Harorat YUBORILMAYDI — Haiku 5.5 / Sonnet 5.5
standartdan boshqa qiymatni 400 bilan rad etadi. Promptlar va javob sxemalari Gemini bilan umumiy.

Xatolar: so'rovning o'zi noto'g'ri (400/413, kalit 401/403, o'qilmaydigan fayl) — `FatalAIError`,
zanjir to'xtaydi (boshqa model ham rad etadi, faqat pul ketadi). Rad etish, uzilgan yoki sxemaga
mos kelmagan javob, 404/429/5xx, tarmoq — oddiy xato: zanjir keyingi modelga o'tadi.
"""
from __future__ import annotations

import base64

import anthropic

from app.ai_pipeline import budget
from app.ai_pipeline.base import AIProvider, FatalAIError, ProviderSkipped
from app.ai_pipeline.output_schemas import CVReviewOut, DocumentOut, MatchOut, ResumeOut
from app.ai_pipeline.prompts import chat_system, resume_prompt
from app.ai_pipeline.prompts.assistant import CV_REVIEW_SYSTEM, cv_review_prompt
from app.ai_pipeline.prompts.shortlisting import SYSTEM as MATCH_SYSTEM
from app.ai_pipeline.prompts.shortlisting import match_user_prompt
from app.ai_pipeline.prompts.verification import verification_prompt
from app.ai_pipeline.schemas import (
    CandidateMatchResult,
    ChatMessage,
    CVReviewResult,
    DocumentVerificationResult,
    ResumeParseResult,
)
from app.core.config import settings
from app.models.enums import DocType

_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
_FATAL_STATUS = {400, 401, 403, 413}
_MAX_TOKENS = 4096
_EFFORT = "low"


def _file_block(data: bytes, mime: str) -> dict:
    b64 = base64.standard_b64encode(data).decode()
    if mime == "application/pdf":
        return {"type": "document", "source": {"type": "base64", "media_type": mime, "data": b64}}
    if mime in _IMAGE_TYPES:
        return {"type": "image", "source": {"type": "base64", "media_type": mime, "data": b64}}
    raise FatalAIError(f"Claude bu fayl turini o'qimaydi: {mime}")


def _turns(messages: list[ChatMessage]) -> list[dict]:
    """Claude navbati: birinchisi user, rollar almashadi. Server oynasi (`turns[-window:]`)
    yordamchi xabari bilan boshlanishi mumkin — u tashlanadi; ketma-ket bir xil rollar birlashadi."""
    out: list[dict] = []
    for m in messages:
        role = "assistant" if m.role in ("assistant", "model") else "user"
        if not out and role == "assistant":
            continue
        if out and out[-1]["role"] == role:
            out[-1]["content"] += "\n\n" + m.content
        else:
            out.append({"role": role, "content": m.content})
    if not out:
        raise FatalAIError("chat: foydalanuvchi xabari yo'q")
    return out


class AnthropicProvider(AIProvider):
    def __init__(
        self,
        model: str,
        *,
        daily_limit: int | None = None,
        skip_tasks: frozenset[str] = frozenset(),
        client=None,
    ) -> None:
        self.model = model
        self.name = f"anthropic:{model}"
        self._limit = daily_limit
        self._skip = skip_tasks
        self._client = client or anthropic.AsyncAnthropic(
            api_key=settings.ANTHROPIC_API_KEY, timeout=60.0, max_retries=1
        )

    async def _call(self, task: str, *, messages: list, system: str | None = None, output=None):
        if task in self._skip:
            raise ProviderSkipped(f"{self.model}: {task} bu modelda emas (ANTHROPIC_SONNET_TASKS)")
        if self._limit is not None and not await budget.take_slot(self.model, self._limit):
            raise ProviderSkipped(f"{self.model}: kunlik chegara ({self._limit})")
        kw: dict = {
            "model": self.model, "max_tokens": _MAX_TOKENS, "messages": messages,
            "thinking": {"type": "adaptive"}, "output_config": {"effort": _EFFORT},
        }
        if system:
            kw["system"] = system
        try:
            if output is not None:
                resp = await self._client.messages.parse(output_format=output, **kw)
            else:
                resp = await self._client.messages.create(**kw)
        except anthropic.APIStatusError as exc:
            if exc.status_code in _FATAL_STATUS:
                raise FatalAIError(f"Claude {self.model}: {exc.status_code} {exc}") from exc
            raise
        await budget.record_tokens(self.model, resp.usage.input_tokens, resp.usage.output_tokens)
        if resp.stop_reason in ("refusal", "max_tokens"):
            raise RuntimeError(f"Claude {self.model} javobi to'liq emas: {resp.stop_reason}")
        return resp

    def _parsed(self, resp):
        out = getattr(resp, "parsed_output", None)
        if out is None:
            raise RuntimeError(f"Claude {self.model} sxemaga mos javob bermadi")
        return out

    async def verify_document(
        self, *, file_bytes: bytes, mime_type: str, doc_type: DocType, language: str = "uz"
    ) -> DocumentVerificationResult:
        content = [_file_block(file_bytes, mime_type),
                   {"type": "text", "text": verification_prompt(doc_type, language)}]
        out = self._parsed(await self._call(
            "verify_document", messages=[{"role": "user", "content": content}], output=DocumentOut))
        return DocumentVerificationResult(**out.model_dump(), raw=out.model_dump(mode="json"))

    async def parse_resume(
        self,
        *,
        file_bytes: bytes | None = None,
        text: str | None = None,
        mime_type: str | None = None,
        language: str = "uz",
    ) -> ResumeParseResult:
        if file_bytes is None and text is None:
            raise FatalAIError("parse_resume: file_bytes yoki text kerak")
        content: list = []
        if file_bytes is not None:
            content.append(_file_block(file_bytes, mime_type or "application/pdf"))
        if text is not None:
            content.append({"type": "text", "text": text})
        content.append({"type": "text", "text": resume_prompt(language)})
        out = self._parsed(await self._call(
            "parse_resume", messages=[{"role": "user", "content": content}], output=ResumeOut))
        return ResumeParseResult(**out.model_dump(), raw=out.model_dump(mode="json"))

    async def embed_text(self, text: str) -> list[float]:
        raise NotImplementedError("Anthropic'da embedding yo'q — embedding faqat Gemini'da (qaror LI)")

    async def score_candidate(
        self, *, job_context: dict, candidate_context: dict, language: str = "uz"
    ) -> CandidateMatchResult:
        prompt = match_user_prompt(job_context=job_context, candidate_context=candidate_context,
                                   language=language)
        out = self._parsed(await self._call(
            "score_candidate", messages=[{"role": "user", "content": prompt}],
            system=MATCH_SYSTEM, output=MatchOut))
        return CandidateMatchResult(**out.model_dump())

    async def review_cv(
        self, *, cv_context: dict, job_context: dict | None = None, language: str = "uz"
    ) -> CVReviewResult:
        prompt = cv_review_prompt(cv_context=cv_context, job_context=job_context, language=language)
        out = self._parsed(await self._call(
            "review_cv", messages=[{"role": "user", "content": prompt}],
            system=CV_REVIEW_SYSTEM, output=CVReviewOut))
        return CVReviewResult(**out.model_dump())

    async def chat(
        self,
        *,
        messages: list[ChatMessage],
        system: str | None = None,
        language: str = "uz",
        temperature: float | None = None,   # Claude'ga yuborilmaydi (yuqoridagi izoh)
    ) -> str:
        resp = await self._call("chat", messages=_turns(messages), system=chat_system(system, language))
        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text").strip()
        if not text:
            raise RuntimeError(f"Claude {self.model} bo'sh javob qaytardi")
        return text
```

- [ ] **Step 5: O'tishini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m61.py && docker compose exec -T api ruff check app tests`
Expected: PASS; ruff toza.

- [ ] **Step 6: Commit**

```bash
git add backend/requirements.txt backend/app/ai_pipeline/providers/anthropic.py backend/tests/test_m61.py
git commit -m "feat(ai): Claude provayderi — eng arzon sozlama, tuzilgan javob, xato turlari (qaror LI)"
```

---

### Task 4: Zaxira zanjiri (`fallback.py`) va fabrika

**Files:**
- Create: `backend/app/ai_pipeline/fallback.py`
- Modify: `backend/app/ai_pipeline/factory.py`
- Test: `backend/tests/test_m61.py`

**Interfaces:**
- Consumes: Task 1 `FatalAIError`, `ProviderSkipped`; Task 2 `budget.record_served`, `settings.ANTHROPIC_*`, `anthropic_sonnet_tasks`; Task 3 `AnthropicProvider`.
- Produces: `FallbackProvider(primary: AIProvider, backups: list[AIProvider])` — `name = "fallback:" + ",".join(names)`, atributlar `_primary`, `_backups`; `get_ai_provider()` kalit bo'lsa `BudgetedProvider(FallbackProvider(GeminiProvider(), [Haiku, Sonnet?]))`.

- [ ] **Step 1: Muvaffaqiyatsiz testlar**

`backend/tests/test_m61.py` oxiriga:

```python
# ── 4. Zaxira zanjiri va fabrika ──────────────────────────────────────────

class _P:
    """Soxta provayder: berilgan natija yoki xato; chaqiruvlarni yozadi."""

    def __init__(self, name, result="ok", exc=None):
        self.name, self.model, self.result, self.exc, self.calls = name, name, result, exc, []

    async def _do(self, method):
        self.calls.append(method)
        if self.exc:
            raise self.exc
        return self.result

    async def chat(self, **kw):
        return await self._do("chat")

    async def score_candidate(self, **kw):
        return await self._do("score_candidate")

    async def embed_text(self, text):
        return await self._do("embed_text")


def _chain(*providers):
    from app.ai_pipeline.fallback import FallbackProvider

    return FallbackProvider(providers[0], list(providers[1:]))


async def test_gemini_first_then_haiku_then_sonnet(spent) -> None:
    g, h, s = _P("gemini", exc=RuntimeError("429")), _P("haiku", exc=RuntimeError("529")), _P("sonnet", "javob")
    assert await _chain(g, h, s).chat(messages=[]) == "javob"
    assert (g.calls, h.calls, s.calls) == (["chat"], ["chat"], ["chat"])
    assert spent == [("served", "sonnet")]


async def test_success_stops_the_chain(spent) -> None:
    g, h = _P("gemini", "gemini javobi"), _P("haiku")
    assert await _chain(g, h).score_candidate(job_context={}, candidate_context={}) == "gemini javobi"
    assert h.calls == [] and spent == [("served", "gemini")]


async def test_any_gemini_error_goes_to_claude(spent) -> None:
    """Gemini'ning 400'i ham — boshqa xizmatda so'rov to'g'ri bo'lishi mumkin."""
    g, h = _P("gemini", exc=ValueError("400 INVALID_ARGUMENT")), _P("haiku", "ok")
    assert await _chain(g, h).chat(messages=[]) == "ok"


async def test_fatal_from_backup_stops_the_chain(spent) -> None:
    from app.ai_pipeline.base import FatalAIError

    g, h, s = _P("gemini", exc=RuntimeError("429")), _P("haiku", exc=FatalAIError("413")), _P("sonnet")
    with pytest.raises(FatalAIError):
        await _chain(g, h, s).chat(messages=[])
    assert s.calls == [], "so'rov xatosida Sonnet'ga pul sarflanmaydi"


async def test_skipped_keeps_previous_error(spent) -> None:
    from app.ai_pipeline.base import ProviderSkipped

    first = RuntimeError("gemini kvotasi tugadi")
    g = _P("gemini", exc=first)
    h, s = _P("haiku", exc=ProviderSkipped("vazifa istisnosi")), _P("sonnet", exc=ProviderSkipped("chegara"))
    with pytest.raises(RuntimeError) as err:
        await _chain(g, h, s).chat(messages=[])
    assert err.value is first


async def test_all_fail_raises_the_last_error(spent) -> None:
    last = RuntimeError("sonnet ham yiqildi")
    g, h, s = _P("gemini", exc=RuntimeError("a")), _P("haiku", exc=RuntimeError("b")), _P("sonnet", exc=last)
    with pytest.raises(RuntimeError) as err:
        await _chain(g, h, s).chat(messages=[])
    assert err.value is last


async def test_embeddings_only_from_gemini(spent) -> None:
    g, h = _P("gemini", exc=RuntimeError("kvota")), _P("haiku", [0.1])
    with pytest.raises(RuntimeError):
        await _chain(g, h).embed_text("matn")
    assert h.calls == [], "boshqa vektor fazosi aralashmaydi"


def test_factory_builds_chain_only_with_key(monkeypatch) -> None:
    from app.ai_pipeline.factory import get_ai_provider
    from app.ai_pipeline.fallback import FallbackProvider
    from app.core.config import settings

    try:
        monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "")
        get_ai_provider.cache_clear()
        assert get_ai_provider().name == "budgeted:gemini", "kalitsiz — hozirgidek"

        monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-test")
        monkeypatch.setattr(settings, "ANTHROPIC_SONNET_TASKS", "score_candidate")
        get_ai_provider.cache_clear()
        chain = get_ai_provider()._inner
        assert isinstance(chain, FallbackProvider)
        haiku, sonnet = chain._backups
        assert (haiku.model, sonnet.model) == ("claude-haiku-5-5", "claude-sonnet-5-5")
        assert haiku._skip == {"score_candidate"} and sonnet._limit == settings.ANTHROPIC_SONNET_DAILY_LIMIT

        monkeypatch.setattr(settings, "ANTHROPIC_STRONG_MODEL", "")
        get_ai_provider.cache_clear()
        (only,) = get_ai_provider()._inner._backups
        assert only._skip == frozenset(), "Sonnet yo'q — Haiku hech qaysi vazifani chetlamaydi"
    finally:
        get_ai_provider.cache_clear()
```

- [ ] **Step 2: Muvaffaqiyatsizligini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m61.py -k "then_haiku or stops_the_chain or goes_to_claude or fatal_from or skipped_keeps or all_fail or only_from_gemini or factory"`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.ai_pipeline.fallback'`

- [ ] **Step 3: `fallback.py`**

```python
"""Zaxira zanjiri — provayderlarni navbatma-navbat sinaydi (qaror LI).

Tartib: Gemini (o'z model zanjiri bilan, qaror LD) -> Claude Haiku -> Claude Sonnet. Gemini'ning
HAR QANDAY xatosi zaxiraga o'tkazadi; zaxiradagi `FatalAIError` (so'rovning o'zi noto'g'ri) zanjirni
to'xtatadi — keyingi model ham rad etadi, faqat pul ketadi. `ProviderSkipped` (kunlik chegara,
vazifa istisnosi) — jim o'tkaziladi, OLDINGI xato saqlanadi: chaqiruvchi haqiqiy sababni ko'radi.

Embedding faqat asosiy provayderda: boshqa model — boshqa vektor fazosi, aralashtirib bo'lmaydi.
"""
from __future__ import annotations

import logging

from app.ai_pipeline import budget
from app.ai_pipeline.base import AIProvider, FatalAIError, ProviderSkipped

logger = logging.getLogger("ttpu.ai.fallback")


class FallbackProvider(AIProvider):
    def __init__(self, primary: AIProvider, backups: list[AIProvider]) -> None:
        self._primary = primary
        self._backups = backups
        self.name = "fallback:" + ",".join(p.name for p in (primary, *backups))

    async def _run(self, method: str, **kw):
        last: Exception | None = None
        for p in (self._primary, *self._backups):
            try:
                result = await getattr(p, method)(**kw)
            except ProviderSkipped as exc:
                logger.info("AI %s: %s o'tkazib yuborildi (%s)", method, p.name, exc)
                continue
            except FatalAIError:
                raise
            except Exception as exc:  # noqa: BLE001 — keyingi provayder yordam berishi mumkin
                logger.warning("AI %s: %s ishlamadi (%s: %s) -> keyingisi",
                               method, p.name, type(exc).__name__, exc)
                last = exc
                continue
            await budget.record_served(getattr(p, "model", None) or p.name)
            return result
        if last is None:  # mantiqan: asosiy provayder har doim sinaladi
            raise RuntimeError(f"AI {method}: hech bir provayder bajarmadi")
        raise last

    async def verify_document(self, **kw):
        return await self._run("verify_document", **kw)

    async def parse_resume(self, **kw):
        return await self._run("parse_resume", **kw)

    async def embed_text(self, text: str):
        return await self._primary.embed_text(text)

    async def score_candidate(self, **kw):
        return await self._run("score_candidate", **kw)

    async def review_cv(self, **kw):
        return await self._run("review_cv", **kw)

    async def chat(self, **kw):
        return await self._run("chat", **kw)
```

Eslatma: `GeminiProvider` da `model` atributi yo'q — `getattr(p, "model", None) or p.name` uni `"gemini"` deb sanaydi (Task 2 `usage()` dagi nom).

- [ ] **Step 4: Fabrika**

`backend/app/ai_pipeline/factory.py` — oxirgi ikki qator (`from …gemini import GeminiProvider` va `return BudgetedProvider(GeminiProvider())`) o'rniga:

```python
    from app.ai_pipeline.providers.gemini import GeminiProvider

    if not settings.ANTHROPIC_API_KEY:
        return BudgetedProvider(GeminiProvider())

    # Qaror LI: Gemini asosiy, Claude zaxira — avval arzon Haiku, oxirgi chora Sonnet.
    from app.ai_pipeline.fallback import FallbackProvider
    from app.ai_pipeline.providers.anthropic import AnthropicProvider

    strong = settings.ANTHROPIC_STRONG_MODEL
    backups = [AnthropicProvider(
        settings.ANTHROPIC_CHEAP_MODEL,
        # Sonnet bo'lmasa Haiku hech narsani chetlamaydi — aks holda vazifa zaxirasiz qolardi.
        skip_tasks=settings.anthropic_sonnet_tasks if strong else frozenset(),
    )]
    if strong:
        backups.append(AnthropicProvider(strong, daily_limit=settings.ANTHROPIC_SONNET_DAILY_LIMIT))
    return BudgetedProvider(FallbackProvider(GeminiProvider(), backups))
```

- [ ] **Step 5: O'tishini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m61.py tests/test_m31.py tests/test_m7.py && docker compose exec -T api ruff check app tests`
Expected: PASS; ruff toza.

- [ ] **Step 6: Commit**

```bash
git add backend/app/ai_pipeline/fallback.py backend/app/ai_pipeline/factory.py backend/tests/test_m61.py
git commit -m "feat(ai): zaxira zanjiri — Gemini, keyin Haiku, oxirgi chora Sonnet (qaror LI)"
```

---

### Task 5: Sifat o'lchovi — `scripts.ai_eval --model`

**Files:**
- Modify: `backend/app/ai_pipeline/evaluation.py` (`run(..., model=None)`)
- Modify: `backend/scripts/ai_eval.py` (`--model`)
- Test: `backend/tests/test_m61.py`

**Interfaces:**
- Consumes: Task 3 `AnthropicProvider`; mavjud `budget.BudgetedProvider`.
- Produces: `evaluation.run(provider, samples, language="uz", model: str | None = None) -> dict` (hisobotdagi `"model"` = `model or model_id()`); CLI `python -m scripts.ai_eval --model claude-haiku-5-5`.

- [ ] **Step 1: Muvaffaqiyatsiz test**

`backend/tests/test_m61.py` oxiriga:

```python
# ── 5. Sifat o'lchovi ─────────────────────────────────────────────────────

async def test_eval_can_measure_a_claude_model() -> None:
    from app.ai_pipeline import evaluation
    from app.ai_pipeline.schemas import CandidateMatchResult

    class _Scorer:
        async def score_candidate(self, **kw):
            return CandidateMatchResult(semantic_score=50, reasoning="ok")

    report = await evaluation.run(_Scorer(), evaluation.load_samples()[:2], model="anthropic:claude-haiku-5-5")
    assert report["model"] == "anthropic:claude-haiku-5-5"
    assert report["metrics"]["scored"] == 2
```

- [ ] **Step 2: Muvaffaqiyatsizligini tekshirish**

Run: `docker compose exec -T api python -m pytest -q tests/test_m61.py -k eval_can_measure`
Expected: FAIL — `TypeError: run() got an unexpected keyword argument 'model'`

- [ ] **Step 3: Amalga oshirish**

`backend/app/ai_pipeline/evaluation.py`:
- `async def run(provider, samples: list[dict], language: str = "uz") -> dict:` → `async def run(provider, samples: list[dict], language: str = "uz", model: str | None = None) -> dict:`
- hisobotda `"model": model_id(),` → `"model": model or model_id(),  # --model: zaxira modelini o'lchash (qaror LI)`

`backend/scripts/ai_eval.py`:
- docstring'dagi buyruqlar ro'yxatiga qator:
  `    docker compose run --rm api python -m scripts.ai_eval --model claude-haiku-5-5   # Claude zaxira modeli (qaror LI)`
- `ap.add_argument("--status", …)` dan keyin:

```python
    ap.add_argument("--model", help="Claude zaxira modelini o'lchash (masalan claude-haiku-5-5); --write bilan emas")
```

- `args = ap.parse_args()` dan keyin:

```python
    if args.model and args.write:
        print("XATO: --write faqat asosiy Gemini modeli uchun (bazaviy natija)", file=sys.stderr)
        return 2
```

- `report = await evaluation.run(get_ai_provider(), samples)` o'rniga:

```python
    provider, model = get_ai_provider(), None
    if args.model:
        from app.ai_pipeline.budget import BudgetedProvider
        from app.ai_pipeline.providers.anthropic import AnthropicProvider

        provider, model = BudgetedProvider(AnthropicProvider(args.model)), f"anthropic:{args.model}"
    report = await evaluation.run(provider, samples, model=model)
```

- [ ] **Step 4: O'tishini tekshirish (baholash qo'riqchisi bilan)**

Run: `docker compose exec -T api python -m pytest -q tests/test_m61.py tests/test_m37.py && docker compose exec -T api python -m scripts.ai_eval --status && docker compose exec -T api ruff check app tests scripts`
Expected: PASS; `--status` bazaviy natijani ko'rsatadi; ruff toza.

- [ ] **Step 5: Commit**

```bash
git add backend/app/ai_pipeline/evaluation.py backend/scripts/ai_eval.py backend/tests/test_m61.py
git commit -m "feat(ai): ai_eval --model — Claude zaxira modelini sifat bo'yicha o'lchash (qaror LI)"
```

---

### Task 6: Admin "Ops" — javob bergan modellar va Claude narxi

**Files:**
- Modify: `admin/src/lib/api.ts` (`ai` turi)
- Modify: `admin/src/pages/Ops.tsx` ("AI sarfi" bloki)
- Modify: `admin/src/locales/{uz,ru,en}.json`

**Interfaces:**
- Consumes: Task 2 `usage()` → `ops/health` `ai.modellar`, `ai.claude_usd`.

- [ ] **Step 1: Tur**

`admin/src/lib/api.ts` — `ai: {` ichida `usullar: Record<string, number>;` dan keyin:

```ts
    /** Qaysi provayder/model javob bergani: gemini, claude-haiku-5-5, ... (qaror LI). */
    modellar: Record<string, number>;
    /** Claude'ning bugungi taxminiy narxi, USD (tokenlardan). */
    claude_usd: number;
```

- [ ] **Step 2: Ko'rinish**

`admin/src/pages/Ops.tsx` — `usullar` badge'lari `</div>` dan keyin:

```tsx
              {/* Qaysi model javob bergani va Claude'ning taxminiy narxi (qaror LI):
                  arzon model ko'p ishlayotgani shu yerda ko'rinadi. */}
              {Object.keys(data.ai.modellar).length > 0 && (
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="text-muted-foreground">{t("ops.aiModels")}</span>
                  {Object.entries(data.ai.modellar).map(([k, v]) => (
                    <Badge key={k}>
                      {k}: {v}
                    </Badge>
                  ))}
                  {data.ai.claude_usd > 0 && (
                    <span className="text-muted-foreground">
                      {t("ops.aiClaudeCost", { usd: data.ai.claude_usd.toFixed(4) })}
                    </span>
                  )}
                </div>
              )}
```

- [ ] **Step 3: Lokallar**

Har uchala faylda `"ops.aiUnlimited"` qatoridan keyin:
- uz: `"ops.aiModels": "Javob bergan modellar:",` · `"ops.aiClaudeCost": "Claude bugun ≈ ${{usd}}",`
- ru: `"ops.aiModels": "Ответившие модели:",` · `"ops.aiClaudeCost": "Claude сегодня ≈ ${{usd}}",`
- en: `"ops.aiModels": "Models that answered:",` · `"ops.aiClaudeCost": "Claude today ≈ ${{usd}}",`

- [ ] **Step 4: Build (tekshiruv)**

Run: `cd admin && npm run build`
Expected: `check:locales` paritet OK, `check:guards` OK, `tsc` xatosiz, vite build OK.

- [ ] **Step 5: Commit**

```bash
git add admin/src
git commit -m "feat(ai): Ops — javob bergan modellar va Claude'ning taxminiy narxi (qaror LI)"
```

---

### Task 7: Joriy etish, hujjatlar, to'liq tekshiruv, sifat o'lchovi, PR

**Files:**
- Modify: `.env.example`, `backend/.env.example`, `deploy/server/mkenv.sh`, `deploy/server/README.md`
- Modify: `docs/employment-crm-spec.md` (§4, `LH` dan keyin `LI`), `docs/implementation-progress.md`, `CLAUDE.md`

- [ ] **Step 1: Muhit fayllari**

`.env.example` va `backend/.env.example` — `GEMINI_EMBEDDING_MODEL=…` qatoridan keyin:

```
# Claude (Anthropic) — Gemini zaxirasi (qaror LI). Kalit bo'sh — zaxira o'chiq, faqat Gemini.
ANTHROPIC_API_KEY=
ANTHROPIC_CHEAP_MODEL=claude-haiku-5-5
ANTHROPIC_STRONG_MODEL=claude-sonnet-5-5
ANTHROPIC_SONNET_DAILY_LIMIT=50
ANTHROPIC_SONNET_TASKS=
```

`deploy/server/mkenv.sh`: 3-qatordagi foydalanish izohi → `# Ishlatish: TELEGRAM_BOT_TOKEN=... GEMINI_API_KEY=... [ANTHROPIC_API_KEY=...] bash mkenv.sh`; heredoc ichida `GEMINI_API_KEY=${GEM}` dan keyin `ANTHROPIC_API_KEY=${ANTHROPIC_API_KEY:-}`.

`deploy/server/README.md` — "Kodni yangilash" bo'limi oxiriga:

```markdown
**Claude zaxirasi (qaror LI):** mavjud `.env` ga `ANTHROPIC_API_KEY=<kalit>` qatorini qo'shing
(`chmod 600` saqlanadi) va xizmatlarni qayta ishga tushiring. Kalit bo'lmasa AI faqat Gemini'da
ishlaydi. Sarf: admin "Ops" → "AI sarfi" (javob bergan modellar, Claude ≈ $).
```

- [ ] **Step 2: Hujjatlar**

`docs/employment-crm-spec.md` — `| **LH** |` qatoridan keyin:

```markdown
| **LI** | Claude (Anthropic) — Gemini'ning zaxirasi. Tartib: Gemini (o'z zanjiri, LD) → `claude-haiku-5-5` → `claude-sonnet-5-5` (oxirgi chora, `ANTHROPIC_SONNET_DAILY_LIMIT`=50). Gemini'ning har qanday xatosi zaxiraga o'tkazadi; zaxirada so'rov xatosi (400/413, 401/403, o'qilmaydigan fayl) zanjirni to'xtatadi, chegara/istisno jim o'tkaziladi va oldingi xato qaytadi. Embedding faqat Gemini. Claude: moslashuvchan o'ylash, kuch `low`, harorat yuborilmaydi, tuzilgan javob (`messages.parse`), sxema va promptlar Gemini bilan umumiy; suhbat oynasi foydalanuvchi xabaridan boshlanadi. `ANTHROPIC_SONNET_TASKS` — `ai_eval --model` Haiku'ni sifatsiz ko'rsatgan vazifa. "AI sarfi": javob bergan modellar, Claude tokenlari va ≈ $. Kalitsiz — faqat Gemini | Egasi (2026-10-14): "Anthropic'ni ham qo'shishimiz kerak — Haiku va Sonnet, arzon modeldan maksimum foydalanish". Gemini bepul tarifda (2.5-flash kuniga 20 so'rov) — kvota tugasa AI to'xtardi. Egasi Gemini'ni asosiy, Claude'ni zaxira, Sonnet'ni oxirgi chora qilib tanladi |
```

`docs/implementation-progress.md` — `## Xodim reestrni shablon bilan yuklaydi — qaror LH` sarlavhasidan OLDIN:

```markdown
## Claude — Gemini zaxirasi — qaror LI (2026-10-15)

Spec: `docs/superpowers/specs/2026-10-15-claude-zaxira-design.md` · reja:
`docs/superpowers/plans/2026-10-15-claude-zaxira.md` · migratsiya yo'q.

| Qism | Qilingani |
|---|---|
| Provayder | `providers/anthropic.py` — Haiku/Sonnet, kuch `low`, harorat yo'q, `messages.parse`; PDF → document, rasm → image; suhbat navbati normallashadi |
| Zanjir | `fallback.py` — Gemini → Haiku → Sonnet; `FatalAIError` to'xtatadi, `ProviderSkipped` o'tkazadi; embedding faqat Gemini; `factory.py` kalit bo'lsa quradi |
| Umumiy | `output_schemas.py` (javob sxemalari), `prompts.chat_system` / `resume_prompt` |
| Sarf | `budget.py`: Sonnet kunlik chegarasi (`take_slot`), javob bergan modellar, Claude tokenlari va ≈ $ → admin "Ops" |
| Baholash | `scripts.ai_eval --model claude-haiku-5-5` |
| Testlar | `test_m61` |

---

```

`CLAUDE.md` — "AI pipeline" bo'limida `Every AI call goes through `get_ai_provider()`` bandini quyidagiga almashtiring:

```markdown
- Every AI call goes through `get_ai_provider()` (`factory.py`). With `AI_PROVIDER=gemini` and `ANTHROPIC_API_KEY` set it returns a fallback chain (qaror LI): Gemini (its own model chain) → Claude Haiku (`claude-haiku-5-5`) → Claude Sonnet (last resort, daily-capped). Without the key it is Gemini only; `AI_PROVIDER=local` uses an OpenAI-compatible vLLM or Ollama server. Embeddings are Gemini/local only — never Claude.
```

- [ ] **Step 3: To'liq tekshiruv**

```bash
cd backend
docker compose exec -T api ruff check app tests scripts main.py
docker compose exec -T api python -m compileall -q app scripts
docker compose exec -T api python -m pytest -q -p no:cacheprovider   # worker ulanmagan (test_m9)
cd ../admin && npm run build && cd ../student && npm run build
```
Keyin CI nusxasi toza muhitda (xotira `ci-replica-clean-env`): `git archive HEAD backend scripts` → alohida tarmoq (pgvector + redis), `env -i` + `ci.yml` o'zgaruvchilari, `pip install -r requirements.txt` (anthropic ham) — ruff, alembic aylanmasi, seed ×2, pytest, prune.
Expected: hammasi yashil.

- [ ] **Step 4: Haqiqiy sifat o'lchovi (egasining kaliti bilan)**

Egasidan Anthropic API kalitini **dev `backend/.env` ga** (`ANTHROPIC_API_KEY=...`, gitignore qilingan) qo'yishni so'rang — kalit chatga, buyruq qatoriga yoki faylga yozilmaydi. `docker compose ... up -d api` (env qayta o'qiladi), keyin:

Run: `docker compose exec -T api python -m scripts.ai_eval --model claude-haiku-5-5`
Expected: 6 namuna baholanadi (≈ $0.002). Qaror: `within_range` Gemini bazaviy natijasidan (`--status` dagi `metrics.within_range`) **past bo'lmasa** — hech narsa o'zgarmaydi; past bo'lsa — `config.py` va ikkala `.env.example` da `ANTHROPIC_SONNET_TASKS` standarti `score_candidate` qilinadi, ledger'ga `Ruling:` va spec §4 LI qatoriga natija yoziladi. Kalit berilmasa — bu qadam `Ruling:` bilan keyinga qoldiriladi (deploy'dan keyin prod kalit bilan).

- [ ] **Step 5: Commit va PR**

```bash
git add .env.example backend/.env.example deploy/server docs CLAUDE.md backend/app/core/config.py
git commit -m "docs(ai): qaror LI — spec §4, progress, CLAUDE.md, muhit va deploy (qaror LI)"
git push -u origin feat/claude-zaxira
GH_TOKEN=$(gh auth token --user humoyun-dev) gh pr create --title "feat(ai): Claude — Gemini zaxirasi, Haiku asosiy, Sonnet oxirgi chora (qaror LI)" \
  --body "Spec: docs/superpowers/specs/2026-10-15-claude-zaxira-design.md. Gemini ishlamasa AI ishlari Claude Haiku'ga, u ham ishlamasa Sonnet'ga (kunlik chegara 50) o'tadi; embedding faqat Gemini. Kalitsiz xatti-harakat o'zgarmaydi. Sarf admin Ops'da (javob bergan modellar, Claude ≈ \$). Testlar: test_m61 + to'liq suite, CI nusxasi, ikkala frontend build."
GH_TOKEN=$(gh auth token --user humoyun-dev) gh pr merge --auto --squash
```
