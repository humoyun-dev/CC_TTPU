"""M7 self-check — Gemini fallback strategiyasi + vazifaga qarab harorat.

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

from app.ai_pipeline.providers.gemini import GeminiProvider, _GDoc  # noqa: E402
from app.core.config import settings  # noqa: E402


def _err(cls, code):
    return cls(code, {"error": {"code": code, "status": "X", "message": "m"}})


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

    prov, rec = _patched(monkeypatch, [httpx.ConnectError("down")])
    prov._model = settings.GEMINI_FALLBACK_MODEL  # models == [primary], zaxira yo'q
    with pytest.raises(httpx.TransportError):  # avval `raise None` -> TypeError bo'lardi
        await prov._generate(contents=[], config=None, vision=False)
    assert len(rec.models) == 1


@pytest.mark.asyncio
async def test_text_fallback_on_503(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, [_err(ServerError, 503), "ok"])
    await prov._generate(contents=[], config=None, vision=False)
    assert rec.models == [settings.GEMINI_MODEL, settings.GEMINI_FALLBACK_MODEL]


@pytest.mark.asyncio
async def test_vision_fallback_uses_vision_model(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, [_err(ServerError, 503), "ok"])
    await prov._generate(contents=[], config=None, vision=True)
    assert rec.models == [settings.GEMINI_MODEL, settings.GEMINI_VISION_FALLBACK_MODEL]


@pytest.mark.asyncio
async def test_fallback_on_429(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, [_err(ClientError, 429), "ok"])
    await prov._generate(contents=[], config=None, vision=False)
    assert len(rec.models) == 2


@pytest.mark.asyncio
async def test_no_fallback_on_400(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, [_err(ClientError, 400), "ok"])
    with pytest.raises(ClientError):
        await prov._generate(contents=[], config=None, vision=False)
    assert rec.models == [settings.GEMINI_MODEL]  # zaxira modelga o'tmadi


@pytest.mark.asyncio
async def test_no_fallback_on_403(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, [_err(ClientError, 403), "ok"])
    with pytest.raises(ClientError):
        await prov._generate(contents=[], config=None, vision=False)
    assert len(rec.models) == 1


@pytest.mark.asyncio
async def test_reraises_when_fallback_also_503(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, [_err(ServerError, 503), _err(ServerError, 503)])
    with pytest.raises(ServerError):
        await prov._generate(contents=[], config=None, vision=False)
    assert len(rec.models) == 2  # ikkала model sinаldi, uchinchisi yo'q


@pytest.mark.asyncio
async def test_verify_document_uses_verify_temperature(monkeypatch) -> None:
    prov, rec = _patched(monkeypatch, ["ok"])
    await prov.verify_document(
        file_bytes=b"x", mime_type="image/png",
        doc_type=__import__("app.models.enums", fromlist=["DocType"]).DocType.LANGUAGE_CERTIFICATE,
    )
    assert rec.temps == [settings.AI_VERIFY_TEMPERATURE]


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


def test_config_fallback_defaults() -> None:
    # zaxira modellar config default'i (env override qilinmaydi odatда)
    assert settings.GEMINI_FALLBACK_MODEL == "gemini-2.5-flash-lite"
    assert settings.GEMINI_VISION_FALLBACK_MODEL == "gemini-2.5-pro"
    assert "1.5" not in json.dumps(
        [settings.GEMINI_MODEL, settings.GEMINI_FALLBACK_MODEL, settings.GEMINI_VISION_FALLBACK_MODEL]
    )
    for k in ("AI_VERIFY_TEMPERATURE", "AI_CHAT_TEMPERATURE", "AI_SKILLGAP_TEMPERATURE"):
        assert 0.0 <= getattr(settings, k) <= 1.0


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
