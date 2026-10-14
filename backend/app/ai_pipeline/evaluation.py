"""AI saralash sifatini baholash — mutaxassis belgilagan namunalar bilan (reja 3-bosqich).

Reja talabi: "shaxssizlantirilgan namunalarni mutaxassislar belgilaydi; AI
natijasi shu namunalar bilan solishtiriladi. Model yoki prompt o'zgarsa,
qayta tekshiriladi."

- Namunalar: `eval/shortlisting/samples.json` — ANONIM vakansiya + nomzod
  konteksti (aynan AI'ga ketadigan shakl) va mutaxassis bergan ball
  ORALIG'I (bitta aniq raqam emas: ikki mutaxassis ham 72 va 75 der edi).
- Natija: `eval/shortlisting/baseline.json` — qaysi model, qaysi prompt
  (barmoq izi) va qaysi namunalar bilan o'lchangani.

Ikki qo'riqchi:
- PROMPT o'zgarsa — CI testi (`test_m37`) yiqiladi: prompt kodda, CI uni biladi.
- MODEL o'zgarsa — `ops/health` ogohlantiradi: model `.env` da, CI uni bilmaydi.

Ishga tushirish: `python -m scripts.ai_eval` (har namuna — bitta AI chaqiruvi).
"""
from __future__ import annotations

import hashlib
import inspect
import json
from datetime import UTC, datetime
from pathlib import Path

from app.ai_pipeline.prompts import shortlisting as prompt
from app.core.config import settings

EVAL_DIR = Path(__file__).resolve().parents[2] / "eval" / "shortlisting"
SAMPLES = EVAL_DIR / "samples.json"
BASELINE = EVAL_DIR / "baseline.json"


def model_id() -> str:
    # Saralash bahosi OG'IR zanjirda (qaror LD) — o'lchov uning birinchi modeli bilan.
    model = settings.gemini_models[0] if settings.AI_PROVIDER == "gemini" else settings.LOCAL_AI_MODEL
    return f"{settings.AI_PROVIDER}:{model}"


def prompt_fingerprint() -> str:
    """Tizim prompti + foydalanuvchi prompti QURUVCHISINING manbasi."""
    blob = prompt.SYSTEM + inspect.getsource(prompt.match_user_prompt)
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


def samples_fingerprint() -> str:
    return hashlib.sha256(SAMPLES.read_bytes()).hexdigest()[:16]


def load_samples() -> list[dict]:
    return json.loads(SAMPLES.read_text(encoding="utf-8"))["samples"]


def load_baseline() -> dict | None:
    if not BASELINE.exists():
        return None
    return json.loads(BASELINE.read_text(encoding="utf-8"))


def metrics(results: list[dict]) -> dict:
    """Oraliqqa tushish ulushi va oraliqdan o'rtacha chetlanish (ball)."""
    scored = [r for r in results if r["score"] is not None]
    if not scored:
        return {"samples": len(results), "scored": 0, "within_range": 0.0, "mean_miss": None}
    misses = [max(r["min"] - r["score"], 0, r["score"] - r["max"]) for r in scored]
    return {
        "samples": len(results),
        "scored": len(scored),
        "within_range": round(sum(1 for m in misses if m == 0) / len(scored), 3),
        "mean_miss": round(sum(misses) / len(scored), 2),
    }


async def run(provider, samples: list[dict], language: str = "uz", model: str | None = None) -> dict:
    results = []
    for s in samples:
        try:
            r = await provider.score_candidate(
                job_context=s["job"], candidate_context=s["candidate"], language=language
            )
            score, reasoning = float(r.semantic_score), r.reasoning
        except Exception as exc:  # noqa: BLE001 — bitta namuna butun o'lchovni buzmasin
            score, reasoning = None, f"xato: {exc}"
        results.append({
            "id": s["id"], "min": s["expert"]["min"], "max": s["expert"]["max"],
            "score": score, "reasoning": reasoning,
        })
    return {
        "model": model or model_id(),   # --model: zaxira modelini o'lchash (qaror LI)
        "prompt_sha": prompt_fingerprint(),
        "samples_sha": samples_fingerprint(),
        "run_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "metrics": metrics(results),
        "results": results,
    }


def status() -> dict:
    """`ops/health` uchun: bazaviy o'lchov JORIY model va prompt bilanmi."""
    base = load_baseline()
    if base is None:
        return {"baseline": False, "needs_attention": 1}
    current = {
        "model": base["model"] == model_id(),
        "prompt": base["prompt_sha"] == prompt_fingerprint(),
        "samples": base["samples_sha"] == samples_fingerprint(),
    }
    return {
        "baseline": True,
        "run_at": base["run_at"],
        "model": base["model"],
        "current_model": model_id(),
        "metrics": base["metrics"],
        "up_to_date": current,
        "needs_attention": 0 if all(current.values()) else 1,
    }
