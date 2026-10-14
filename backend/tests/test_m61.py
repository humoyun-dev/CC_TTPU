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


# ── 3. Claude provayderi ──────────────────────────────────────────────────

class _Messages:
    """Soxta `client.messages`: chaqiruvlarni yozadi, berilgan javob yoki xatoni qaytaradi."""

    def __init__(self, resp=None, exc=None):
        self.resp, self.exc, self.calls = resp, exc, []

    async def parse(self, **kw):
        self.calls.append(("parse", kw))
        if self.exc:
            raise self.exc
        # Haqiqiy SDK shunday: sxemaga mos kelmagan matn `ValidationError` ko'taradi —
        # `usage` hisobiga yetmasdan (review, qaror LI).
        text = next((b.text for b in self.resp.content if b.type == "text"), None)
        if kw.get("output_format") is not None and text is not None:
            kw["output_format"].model_validate_json(text)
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
    if text is None and parsed is not None:
        text = parsed.model_dump_json()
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


def _msg(role, content):
    from app.ai_pipeline.schemas import ChatMessage

    return ChatMessage(role=role, content=content)


async def test_pdf_goes_as_document_with_cheapest_settings(spent) -> None:
    from app.ai_pipeline.output_schemas import DocumentOut
    from app.ai_pipeline.schemas import DocumentVerificationResult
    from app.models.enums import DocType

    client = _fake(_resp(DocumentOut(certificate_type="IELTS", confidence_score=93)))
    res = await _claude(client).verify_document(file_bytes=b"%PDF-1.7 ...", mime_type="application/pdf",
                                                doc_type=DocType.LANGUAGE_CERTIFICATE, language="uz")
    ((kind, kw),) = client.messages.calls
    assert kind == "create" and "output_format" not in kw
    assert kw["model"] == "claude-haiku-5-5"
    assert kw["thinking"] == {"type": "adaptive"}
    assert kw["output_config"]["effort"] == "low"
    assert kw["output_config"]["format"]["type"] == "json_schema"
    assert kw["output_config"]["format"]["schema"]["additionalProperties"] is False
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


def _real_factory():
    """`conftest` har testda `get_ai_provider` ni soxta funksiya bilan almashtiradi — haqiqiyini
    modul manbasidan qayta yuklaymiz (kesh tozalanadi, modul o'zgarmaydi)."""
    import importlib

    import app.ai_pipeline.factory as f

    return importlib.reload(f).get_ai_provider


def test_factory_builds_chain_only_with_key(monkeypatch) -> None:
    from app.ai_pipeline.fallback import FallbackProvider
    from app.core.config import settings

    get = _real_factory()
    try:
        monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "")
        get.cache_clear()
        assert get().name == "budgeted:gemini", "kalitsiz — hozirgidek"

        monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-test")
        monkeypatch.setattr(settings, "ANTHROPIC_SONNET_TASKS", "score_candidate")
        get.cache_clear()
        chain = get()._inner
        assert isinstance(chain, FallbackProvider)
        haiku, sonnet = chain._backups
        assert (haiku.model, sonnet.model) == ("claude-haiku-5-5", "claude-sonnet-5-5")
        assert haiku._skip == {"score_candidate"} and sonnet._limit == settings.ANTHROPIC_SONNET_DAILY_LIMIT

        monkeypatch.setattr(settings, "ANTHROPIC_STRONG_MODEL", "")
        get.cache_clear()
        (only,) = get()._inner._backups
        assert only._skip == frozenset(), "Sonnet yo'q — Haiku hech qaysi vazifani chetlamaydi"
    finally:
        get.cache_clear()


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


# ── 6. Yakuniy review tuzatishlari ────────────────────────────────────────

async def test_max_tokens_leaves_room_for_thinking(spent) -> None:
    """Moslashuvchan o'ylash tokenlari ham `max_tokens` ichida: 4096 da uzun CV tahlili uziladi,
    Sonnet'ga (20x narx) o'tib, kunlik joyni yoqardi. Gemini'ning standarti 8192+."""
    from app.ai_pipeline.output_schemas import MatchOut

    c1 = _fake(_resp(MatchOut(semantic_score=60, reasoning="ok")))
    await _claude(c1).score_candidate(job_context={}, candidate_context={})
    c2 = _fake(_resp(text="Javob"))
    await _claude(c2).chat(messages=[_msg("user", "Salom")])
    for c in (c1, c2):
        assert c.messages.calls[0][1]["max_tokens"] >= 8192


async def test_schema_failure_still_counts_tokens(spent) -> None:
    """Sxemaga mos kelmagan yoki uzilgan javob uchun ham pul ketdi — sarfda ko'rinishi shart.
    Aynan shu holat Sonnet'ga o'tishni boshlaydi."""
    from app.ai_pipeline.base import FatalAIError

    bad = _resp(text='{"semantic_score": 500, "reasoning": "x"}')               # ge/le buzilgan
    cut = _resp(text='{"semantic_score": 70, "reaso', stop="max_tokens")        # uzilgan
    for resp in (bad, cut):
        spent.clear()
        with pytest.raises(Exception) as err:
            await _claude(_fake(resp)).score_candidate(job_context={}, candidate_context={})
        assert not isinstance(err.value, FatalAIError), "boshqa model yordam berishi mumkin"
        assert ("tokens", "claude-haiku-5-5", 120, 30) in spent, "pul ketdi — sanalishi shart"


async def test_real_sdk_client_serialises_the_request(spent) -> None:
    """Soxta mijoz emas — HAQIQIY `AsyncAnthropic` (faqat tarmoq transporti soxta): so'rov tanasi
    API kutgan shaklda ketadi va javob sxema bo'yicha tekshiriladi. Haqiqiy kalit bilan
    chaqirilmagan bo'shliqni kamaytiradi (review, qaror LI)."""
    import json

    import anthropic
    import httpx2

    from app.ai_pipeline.providers.anthropic import AnthropicProvider

    seen: list[dict] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json={
            "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
            "content": [{"type": "text", "text": json.dumps({
                "semantic_score": 72, "reasoning": "mos", "matched_skills": ["Python"], "missing_skills": []})}],
            "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 50, "output_tokens": 20},
        })

    client = anthropic.AsyncAnthropic(
        api_key="sk-test", max_retries=0,
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
    )
    res = await AnthropicProvider("claude-haiku-5-5", client=client).score_candidate(
        job_context={"title": "Muhandis"}, candidate_context={"skills": ["Python"]}, language="uz")
    (body,) = seen
    assert body["model"] == "claude-haiku-5-5" and body["max_tokens"] >= 8192
    assert body["thinking"] == {"type": "adaptive"}
    assert body["output_config"]["effort"] == "low"
    fmt = body["output_config"]["format"]
    assert fmt["type"] == "json_schema" and fmt["schema"]["additionalProperties"] is False
    assert {"semantic_score", "reasoning"} <= set(fmt["schema"]["required"])
    assert "temperature" not in body and body["messages"][0]["role"] == "user"
    assert res.semantic_score == 72 and res.matched_skills == ["Python"]
    assert ("tokens", "claude-haiku-5-5", 50, 20) in spent


def test_all_output_schemas_transform_for_the_api() -> None:
    """Hamma umumiy sxema Anthropic sxema o'zgartirishidan o'tadi (date, ge/le, ichma-ich model)."""
    import anthropic
    from pydantic import TypeAdapter

    from app.ai_pipeline import output_schemas as o

    for model in (o.DocumentOut, o.ResumeOut, o.MatchOut, o.CVReviewOut):
        schema = anthropic.transform_schema(TypeAdapter(model).json_schema())
        assert schema["additionalProperties"] is False, model
        assert schema["type"] == "object"
