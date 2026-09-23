"""M6 self-check — audit yozuvi (DB), PII invariantlari, LocalProvider so'rov shakli.

    docker compose run --rm api pytest -q tests/test_m6.py
"""
from __future__ import annotations

import json
import os
import sys
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from app.ai_pipeline import pii_masker  # noqa: E402
from app.ai_pipeline.providers import local as local_mod  # noqa: E402
from app.models.enums import DocType  # noqa: E402

# ── PII invariantlari (toza) ──────────────────────────────────────────


def test_mask_student_profile_drops_pii() -> None:
    masked = pii_masker.mask_student_profile(
        {
            "program": "Kompyuter injiniringi",
            "current_gpa": 3.7,
            "graduation_year": 2026,
            "bio": "Aloqa: aziz.karimov@gmail.com, +998 90 123 45 67, passport AA1234567",
            "skills": ["Python", "FastAPI"],
            "claimed_skills": ["Docker"],
            # Loyiha sarlavhasi ham erkin matn — unda ham PII bo'lishi mumkin.
            "projects": [{"title": "Bot (aloqa: aziz.karimov@gmail.com)", "skills": ["Python"]}],
        },
        anon_token="TTPU_CANDIDATE_#DEADBEEF01",
    )
    blob = json.dumps(masked)
    assert set(masked) == {
        "candidate_token", "program", "current_gpa", "graduation_year",
        "verified_skills", "claimed_skills", "projects", "projects_summary",
    }
    assert masked["projects"][0]["skills"] == ["Python"]
    assert "aziz.karimov@gmail.com" not in blob
    assert "998" not in blob and "AA1234567" not in blob  # telefon/passport raqamlari yo'q
    assert masked["candidate_token"] == "TTPU_CANDIDATE_#DEADBEEF01"


def test_scrub_text_redacts() -> None:
    out = pii_masker.scrub_text("Email x@y.uz tel +998901234567 pasport AB1234567 id 123456789012")
    assert "x@y.uz" not in out and "+998901234567" not in out
    assert "AB1234567" not in out and "123456789012" not in out


def test_anon_token_deterministic() -> None:
    sid = uuid.uuid4()
    a = pii_masker.build_anon_token(sid)
    assert a == pii_masker.build_anon_token(sid)
    assert a.startswith("TTPU_CANDIDATE_#") and str(sid) not in a


# ── LocalProvider so'rov shakli (soxta httpx) ────────────────────────


class _FakeResp:
    def __init__(self, payload: dict):
        self._p = payload

    def raise_for_status(self) -> None:  # noqa: D401
        return None

    def json(self) -> dict:
        return self._p


_DOC_CONTENT = json.dumps(
    {
        "certificate_type": "IELTS",
        "extracted_name": "Alisher Karimov",
        "score_or_grade": "7.0",
        "is_visually_tampered": False,
        "confidence_score": 92,
    }
)
_MATCH_CONTENT = json.dumps(
    {"semantic_score": 80, "reasoning": "ok", "matched_skills": [], "missing_skills": []}
)


class _FakeClient:
    calls: list = []
    content: str = _DOC_CONTENT

    def __init__(self, **_kw):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False

    async def post(self, path: str, json=None):  # noqa: A002
        _FakeClient.calls.append((path, json))
        return _FakeResp({"choices": [{"message": {"content": _FakeClient.content}}]})


@pytest.fixture
def fake_http(monkeypatch):
    _FakeClient.calls = []
    _FakeClient.content = _DOC_CONTENT
    monkeypatch.setattr(local_mod.httpx, "AsyncClient", _FakeClient)


@pytest.mark.asyncio
async def test_local_verify_document_shape(fake_http) -> None:
    res = await local_mod.LocalProvider().verify_document(
        file_bytes=b"IMG", mime_type="image/png", doc_type=DocType.LANGUAGE_CERTIFICATE
    )
    assert res.certificate_type == "IELTS" and res.confidence_score == 92
    _path, body = _FakeClient.calls[-1]
    assert _path == "/chat/completions"
    assert body["response_format"] == {"type": "json_object"}
    parts = body["messages"][-1]["content"]
    img = next(p for p in parts if p["type"] == "image_url")
    assert img["image_url"]["url"].startswith("data:image/png;base64,")


@pytest.mark.asyncio
async def test_local_score_candidate_shape(fake_http) -> None:
    _FakeClient.content = _MATCH_CONTENT
    res = await local_mod.LocalProvider().score_candidate(
        job_context={"title": "x"}, candidate_context={"candidate_token": "T"}
    )
    assert res.semantic_score == 80
    _p, body = _FakeClient.calls[-1]
    blob = json.dumps(body)
    assert "candidate_token" in blob
    assert "first_name" not in blob


# ── Audit yozuvi (DB) ───────────────────────────────────────────────


@pytest.fixture(autouse=True)
async def _dispose_engine():
    yield
    from app.core.database import engine

    await engine.dispose()


@pytest.mark.asyncio
async def test_audit_record_persists_and_reads() -> None:
    from sqlalchemy import delete, select

    from app.core import audit
    from app.core.database import AsyncSessionLocal
    from app.models.audit import AuditLog
    from app.models.user import User

    sfx = uuid.uuid4().hex[:8]
    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m6_{sfx}@turin.uz", role="PLACEMENT_OFFICER", is_active=True)
        db.add(u)
        await db.flush()
        audit.record(
            db, action="job.create", actor=u, target_type="job", target_id=uuid.uuid4(),
            meta={"title": "T"}, ip="203.0.113.9",
        )
        await db.commit()
        uid = u.id
    try:
        async with AsyncSessionLocal() as db:
            rows = (
                await db.execute(
                    select(AuditLog).where(AuditLog.actor_id == uid, AuditLog.action == "job.create")
                )
            ).scalars().all()
            assert len(rows) == 1
            assert rows[0].actor_email == f"m6_{sfx}@turin.uz"
            assert rows[0].ip == "203.0.113.9"
            assert rows[0].meta == {"title": "T"}
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(delete(AuditLog).where(AuditLog.actor_id == uid))
            await db.execute(delete(User).where(User.id == uid))
            await db.commit()


def test_get_client_ip_prefers_x_real_ip_not_forwarded() -> None:
    from app.core.audit import get_client_ip

    class _Client:
        host = "10.0.0.1"

    class _Req:
        # X-Forwarded-For mijoz nazoratида -> ISHONILMAYDI; X-Real-IP (nginx) ustun
        headers = {"x-forwarded-for": "1.2.3.4 (soxta)", "x-real-ip": "198.51.100.7"}
        client = _Client()

    assert get_client_ip(_Req()) == "198.51.100.7"

    class _ReqNoReal:
        headers = {"x-forwarded-for": "1.2.3.4 (soxta)"}
        client = _Client()

    assert get_client_ip(_ReqNoReal()) == "10.0.0.1"  # XFF'ga tushib qolmaydi


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-q"]))
