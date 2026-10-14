"""AI saralash bahosini mutaxassis namunalari bilan solishtiradi (reja 3-bosqich).

    docker compose run --rm api python -m scripts.ai_eval           # o'lchaydi, yozmaydi
    docker compose run --rm api python -m scripts.ai_eval --write   # bazaviy natija sifatida saqlaydi
    docker compose run --rm api python -m scripts.ai_eval --status  # AI chaqirmaydi
    docker compose run --rm api python -m scripts.ai_eval --model claude-haiku-5-5   # Claude zaxira modeli (qaror LI)

QACHON: prompt (`app/ai_pipeline/prompts/shortlisting.py`), model (`GEMINI_MODELS` boshi)
yoki namunalar (`eval/shortlisting/samples.json`) o'zgarganda. Prompt o'zgarib,
`--write` qilinmasa CI (`test_m37`) yiqiladi; model o'zgarsa `ops/health`
ogohlantiradi.

Har namuna — bitta AI chaqiruvi (kunlik chegara `AI_DAILY_CALL_LIMIT` ga
sanaladi). Natija faylga yoziladi va git'da saqlanadi: prompt o'zgarishi
sifatni qanday o'zgartirgani PR'da ko'rinadi.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys

from app.ai_pipeline import evaluation
from app.ai_pipeline.factory import get_ai_provider


async def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--write", action="store_true", help="natijani baseline.json ga yozish")
    ap.add_argument("--status", action="store_true", help="faqat holat, AI chaqirilmaydi")
    ap.add_argument("--model", help="Claude zaxira modelini o'lchash (masalan claude-haiku-5-5); --write bilan emas")
    args = ap.parse_args()
    if args.model and args.write:
        print("XATO: --write faqat asosiy Gemini modeli uchun (bazaviy natija)", file=sys.stderr)
        return 2

    if args.status:
        print(json.dumps(evaluation.status(), ensure_ascii=False, indent=2))
        return 0

    samples = evaluation.load_samples()
    print(f"{len(samples)} namuna, model {evaluation.model_id()}, "
          f"prompt {evaluation.prompt_fingerprint()}")
    provider, model = get_ai_provider(), None
    if args.model:
        from app.ai_pipeline.budget import BudgetedProvider
        from app.ai_pipeline.providers.anthropic import AnthropicProvider

        provider, model = BudgetedProvider(AnthropicProvider(args.model)), f"anthropic:{args.model}"
    report = await evaluation.run(provider, samples, model=model)
    for r in report["results"]:
        mark = "✓" if r["score"] is not None and r["min"] <= r["score"] <= r["max"] else "✗"
        print(f"  {mark} {r['id']:<22} {r['score']!s:>6}  oraliq {r['min']}–{r['max']}")
    print("o'lchov:", json.dumps(report["metrics"], ensure_ascii=False))

    if report["metrics"]["scored"] == 0:
        print("XATO: birorta namuna baholanmadi — bazaviy natija YOZILMADI", file=sys.stderr)
        return 1
    if args.write:
        evaluation.BASELINE.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"yozildi: {evaluation.BASELINE}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
