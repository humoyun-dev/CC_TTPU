"""AI saralash bahosi — mutaxassis namunalari bilan o'lchov qo'riqchisi (reja 3-bosqich).

    docker compose run --rm api pytest -q tests/test_m37.py

Reja: "model yoki prompt o'zgarsa, qayta tekshiriladi". Prompt KODDA —
uni o'zgartirgan PR `scripts/ai_eval.py --write` ni ham ishga tushirishi
shart, aks holda bu test yiqiladi. (Model `.env` da — uni `ops/health`
kuzatadi.)
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.ai_pipeline import evaluation  # noqa: E402


def test_baseline_matches_current_prompt_and_samples() -> None:
    base = evaluation.load_baseline()
    assert base is not None, "eval/shortlisting/baseline.json yo'q — scripts.ai_eval --write"
    assert base["prompt_sha"] == evaluation.prompt_fingerprint(), (
        "Saralash prompti o'zgargan, lekin sifat QAYTA O'LCHANMAGAN. "
        "`python -m scripts.ai_eval --write` ni ishga tushiring va natijani commit qiling."
    )
    assert base["samples_sha"] == evaluation.samples_fingerprint(), (
        "Namunalar o'zgargan — `python -m scripts.ai_eval --write` qayta ishga tushirilsin."
    )
    assert base["metrics"]["scored"] > 0


def test_every_sample_is_labeled_and_anonymous() -> None:
    """Namunada mutaxassis oralig'i bor va kontekst AI'ga ketadigan ANONIM shaklda."""
    for s in evaluation.load_samples():
        assert 0 <= s["expert"]["min"] <= s["expert"]["max"] <= 100, s["id"]
        cand = s["candidate"]
        assert cand["candidate_token"].startswith("TTPU_CANDIDATE_#"), s["id"]
        assert not {"first_name", "last_name", "phone_number", "email"} & set(cand), s["id"]


def test_metrics_measure_distance_from_expert_range() -> None:
    m = evaluation.metrics([
        {"min": 60, "max": 80, "score": 70.0},   # ichida
        {"min": 60, "max": 80, "score": 90.0},   # 10 ball yuqori
        {"min": 60, "max": 80, "score": None},   # AI javob bermadi — sanalmaydi
    ])
    assert m == {"samples": 3, "scored": 2, "within_range": 0.5, "mean_miss": 5.0}
