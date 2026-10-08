"""M7 self-check — Gemini model zanjirlari (qaror LD) + vazifaga qarab harorat.

    docker compose run --rm api pytest -q tests/test_m7.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from google.genai.errors import ClientError, ServerError  # noqa: E402

from app.ai_pipeline.providers import gemini  # noqa: E402
from app.ai_pipeline.providers.gemini import GeminiProvider, _GDoc  # noqa: E402
from app.core.config import settings  # noqa: E402


def _err(cls, code, message="m"):
    return cls(code, {"error": {"code": code, "status": "X", "message": message}})


@pytest.fixture(autouse=True)
def _fresh_cooldown():
    # Chetlatish jarayon xotirasida — testlar bir-biriga ta'sir qilmasin.
    gemini._cooldown.clear()
    yield
    gemini._cooldown.clear()


LIGHT = settings.gemini_light_models
HEAVY = settings.gemini_models


def test_error_code_attribute() -> None:
    assert _err(ServerError, 503).code == 503
    assert _err(ClientError, 400).code == 400


class _Recorder:
    """generate_content o'rniga — chaqiruvlarni yozadi, ssenariy bo'yicha xato/natija."""

    def __init__(self, script):
        self.script = list(script)  # har element: Exception | "ok"
        self.models: list[str] = []
        self.temps: list[float | None] = []

    async def __call__(self, *, model, contents, config):
        self.models.append(model)
        self.temps.append(getattr(config, "temperature", None) if config is not None else None)
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return SimpleNamespace(
            text='{"certificate_type":"X","confidence_score":50}',
            parsed=_GDoc(certificate_type="X", confidence_score=50),
        )


def _patched(monkeypatch, script) -> tuple[GeminiProvider, _Recorder]:
    prov = GeminiProvider()
    rec = _Recorder(script)
    monkeypatch.setattr(prov._client.aio.models, "generate_content", rec)
    return prov, rec


@pytest.mark.asyncio
async def test_network_error_reraised_no_fallback_model(monkeypatch) -> None:
    import httpx

    monkeypatch.setattr(settings, "GEMINI_LIGHT_MODELS", "yagona-model")  # zaxira yo'q
    prov, rec = _patched(monkeypatch, [httpx.ConnectError("down")])
    with pytest.raises(httpx.TransportError):  # avval `raise None` -> TypeError bo'lardi
        await prov._generate(contents=[], config=None)
    assert len(rec.models) == 1


@pytest.mark.asyncio
async def test_text_fallback_on_503(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, [_err(ServerError, 503), "ok"])
    await prov._generate(contents=[], config=None)
    assert rec.models == LIGHT[:2]


@pytest.mark.asyncio
async def test_heavy_fallback_stays_in_heavy_chain(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, [_err(ServerError, 503), "ok"])
    await prov._generate(contents=[], config=None, heavy=True)
    assert rec.models == HEAVY[:2]


@pytest.mark.asyncio
async def test_fallback_on_429(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, [_err(ClientError, 429), "ok"])
    await prov._generate(contents=[], config=None)
    assert len(rec.models) == 2


@pytest.mark.asyncio
async def test_429_model_is_skipped_on_next_call(monkeypatch) -> None:
    """Kvotasi tugagan modelga har chaqiruvda qayta urilmaymiz.

    Kvota tugagach har chaqiruv avval rad javobini olib, keyin zaxiraga
    o'tardi — kechikish va byudjet sanog'i behuda (2026-10 dagi holat).
    """
    prov, rec = _patched(monkeypatch, [_err(ClientError, 429), "ok", "ok"])
    await prov._generate(contents=[], config=None)
    await prov._generate(contents=[], config=None)
    assert rec.models == [LIGHT[0], LIGHT[1], LIGHT[1]]


@pytest.mark.asyncio
async def test_503_does_not_sideline_the_model(monkeypatch) -> None:
    # 503 — vaqtinchalik yuklama, kvota emas: keyingi chaqiruv yana birinchidan.
    prov, rec = _patched(monkeypatch, [_err(ServerError, 503), "ok", "ok"])
    await prov._generate(contents=[], config=None)
    await prov._generate(contents=[], config=None)
    assert rec.models == [LIGHT[0], LIGHT[1], LIGHT[0]]


@pytest.mark.asyncio
async def test_all_sidelined_still_tries_full_chain(monkeypatch) -> None:
    for m in LIGHT:
        gemini._cooldown[m] = float("inf")
    prov, rec = _patched(monkeypatch, ["ok"])
    await prov._generate(contents=[], config=None)
    assert rec.models == [LIGHT[0]]


@pytest.mark.asyncio
async def test_retired_model_404_moves_on_and_is_sidelined(monkeypatch) -> None:
    """Yopilgan model (404) zanjirni to'xtatmaydi.

    Qaror KP: `gemini-2.5-flash-lite` yopilganda zaxira ham yiqilib, AI
    butunlay ishlamay qoldi. 2026-10-08 da u yana 404 qaytardi.
    """
    prov, rec = _patched(monkeypatch, [_err(ClientError, 404), "ok", "ok"])
    await prov._generate(contents=[], config=None)
    await prov._generate(contents=[], config=None)
    assert rec.models == [LIGHT[0], LIGHT[1], LIGHT[1]]
    assert gemini._cooldown_seconds(_err(ClientError, 404)) == 3600


def test_daily_quota_sidelines_longer() -> None:
    daily = _err(ClientError, 429, "quotaId: GenerateRequestsPerDayPerProjectPerModel-FreeTier")
    minute = _err(ClientError, 429, "quotaId: GenerateRequestsPerMinutePerProjectPerModel")
    assert gemini._cooldown_seconds(daily) > gemini._cooldown_seconds(minute)


@pytest.mark.asyncio
async def test_no_fallback_on_400(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, [_err(ClientError, 400), "ok"])
    with pytest.raises(ClientError):
        await prov._generate(contents=[], config=None)
    assert rec.models == [LIGHT[0]]  # zaxira modelga o'tmadi


@pytest.mark.asyncio
async def test_no_fallback_on_403(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, [_err(ClientError, 403), "ok"])
    with pytest.raises(ClientError):
        await prov._generate(contents=[], config=None)
    assert len(rec.models) == 1


@pytest.mark.asyncio
async def test_reraises_when_fallback_also_503(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, [_err(ServerError, 503)] * len(LIGHT))
    with pytest.raises(ServerError):
        await prov._generate(contents=[], config=None)
    assert rec.models == LIGHT  # butun zanjir sinaldi, keyin xato uzatildi


@pytest.mark.asyncio
async def test_verify_document_uses_verify_temperature(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, ["ok"])
    await prov.verify_document(
        file_bytes=b"x", mime_type="image/png",
        doc_type=__import__("app.models.enums", fromlist=["DocType"]).DocType.LANGUAGE_CERTIFICATE,
    )
    assert rec.temps == [settings.AI_VERIFY_TEMPERATURE]
    assert rec.models == [HEAVY[0]]  # hujjat tekshiruvi og'ir zanjirda


@pytest.mark.asyncio
async def test_chat_respects_explicit_temperature(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, ["ok"])
    from app.ai_pipeline.schemas import ChatMessage

    await prov.chat(messages=[ChatMessage(role="user", content="hi")], temperature=0.4)
    assert rec.temps == [0.4]


@pytest.mark.asyncio
async def test_chat_default_temperature(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, ["ok"])
    from app.ai_pipeline.schemas import ChatMessage

    await prov.chat(messages=[ChatMessage(role="user", content="hi")])
    assert rec.temps == [settings.AI_CHAT_TEMPERATURE]
    assert rec.models == [LIGHT[0]]  # chat yengil zanjirda


@pytest.mark.asyncio
async def test_task_routing(monkeypatch) -> None:
    """Qaysi vazifa qaysi zanjirda (qaror LD).

    Saralash bahosi og'irda: 3.5-flash-lite baholash to'plamida 2/6
    (2.5-flash 4/6) — nomzodni muntazam ortiqcha baholadi.
    """
    from app.ai_pipeline.schemas import ChatMessage

    class _Stop(Exception):
        pass

    seen: list[bool] = []

    async def _fake(*, contents, config, heavy=False):
        seen.append(heavy)
        raise _Stop

    prov = GeminiProvider()
    monkeypatch.setattr(prov, "_generate", _fake)
    calls = [
        prov.score_candidate(job_context={}, candidate_context={}),
        prov.parse_resume(text="cv"),
        prov.review_cv(cv_context={}),
        prov.chat(messages=[ChatMessage(role="user", content="hi")]),
    ]
    for c in calls:
        with pytest.raises(_Stop):
            await c
    assert seen == [True, False, False, False]


def test_config_chain_defaults() -> None:
    # Arzonlik yengil zanjirda: u kichik (lite) modeldan boshlanadi.
    assert "lite" in LIGHT[0] and sum("lite" in m for m in LIGHT) >= 2
    assert "gemini-2.5-flash-lite" not in LIGHT  # yopilgan (404), qaror KP
    # Hujjat avto-tasdig'i va saralash bahosi sifatga bog'liq — og'ir zanjir lite'ga TUSHMAYDI.
    assert not any("lite" in m for m in HEAVY) and len(HEAVY) >= 2
    assert "1.5" not in json.dumps(LIGHT + HEAVY)
    for k in ("AI_VERIFY_TEMPERATURE", "AI_CHAT_TEMPERATURE", "AI_SKILLGAP_TEMPERATURE"):
        assert 0.0 <= getattr(settings, k) <= 1.0


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
