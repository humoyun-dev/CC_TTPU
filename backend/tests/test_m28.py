"""Telegram `callback_data` 64 BAYT chegarasi.

    docker compose run --rm api pytest -q tests/test_m28.py

NEGA ALOHIDA FAYL: bu bitta nuqsonning testi emas, SINF qo'riqchisi.
Telegram `callback_data` uchun 64 baytdan oshsa tugmani emas, BUTUN
xabarni rad etadi — ya'ni xato "tugma ishlamadi" emas, "ekran umuman
kelmadi" bo'lib ko'rinadi va bot logidan boshqa joyda iz qoldirmaydi.

Tashqi tekshiruvda topilgan: `cdoc:<candidacy UUID>:<document UUID>` 78
bayt edi. Mock testlar buni TUTMAGAN, chunki ular qisqa soxta ID
ishlatardi ("CAND1", "d1") — shuning uchun bu yerda HAQIQIY UUID va
haqiqiy token uzunliklari ishlatiladi.
"""
from __future__ import annotations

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

LIMIT = 64


def _buttons(markup) -> list[str]:
    return [b.callback_data for row in markup.inline_keyboard for b in row]


def _sid() -> str:
    """Sessiya tokeni — kodda qanday yasalsa, shunday."""
    import secrets

    return secrets.token_urlsafe(6)


def test_document_picker_fits_the_limit() -> None:
    """Hujjat tanlash klaviaturasi — HAQIQIY UUID'lar bilan.

    Aynan shu joy 78 bayt bilan chegaradan oshgan edi va ulashadigan
    hujjati BOR talabaga klaviatura umuman yuborilmasdi.
    """
    from app.bot.handlers.actions import _doc_picker

    docs = [
        {"id": str(uuid.uuid4()), "doc_type": "RESUME_CV"},
        {"id": str(uuid.uuid4()), "doc_type": "LANGUAGE_CERTIFICATE"},
        {"id": str(uuid.uuid4()), "doc_type": "ENGINEERING_CERTIFICATE"},
    ]
    markup = _doc_picker(_sid(), docs, set(), "UZ")
    data = _buttons(markup)
    assert len(data) == len(docs) + 1, "tasdiqlash tugmasi yo'q"
    for d in data:
        assert len(d.encode()) <= LIMIT, f"{len(d.encode())} bayt: {d}"


def test_picker_keeps_fitting_with_many_documents() -> None:
    """Hujjat ko'p bo'lsa ham chegaradan oshmaydi (indeks ikki xonali)."""
    from app.bot.handlers.actions import _doc_picker

    docs = [{"id": str(uuid.uuid4()), "doc_type": "RESUME_CV"} for _ in range(30)]
    for d in _buttons(_doc_picker(_sid(), docs, set(), "UZ")):
        assert len(d.encode()) <= LIMIT, f"{len(d.encode())} bayt: {d}"


@pytest.mark.parametrize(
    "template",
    [
        "apply:{uuid}",
        "cons:y:{uuid}",
        "cons:n:{uuid}",
        "cdoc:{sid}:29",
        "cdok:{sid}",
        "crev:{uuid}",
        "reg:prog:{uuid}",
        "req:region:{uuid}",
        "fu:y:{token}",
        "fu:n:{token}",
        # 0017: brauzer boshlagan oqimlarni botda tasdiqlash. Token BU YERDA
        # uzunroq (`tokens.issue` -> `token_urlsafe(32)`), shuning uchun
        # alohida o'rin egasi — qisqa token bilan sinasak chegara sinovi
        # yolg'on xotirjamlik berardi.
        "rg:y:{link_token}",
        "rg:n:{link_token}",
        "lg:y:{link_token}",
        "lg:n:{link_token}",
        # 5-bosqich: vakansiyaga tayyorgarlik tugmasi.
        "prep:{uuid}",
        # 0022 anketa: qadam nomi tugmada (eski «Ha» boshqa savolga ketmasin).
        # Eng uzuni — katalog UUID'li qadam.
        "rf:v:program_id:{uuid}",
        "rf:v:region_id:{uuid}",
        "rf:b:share_with_employers:1",
        "rf:s:employment_proof",
    ],
)
def test_dynamic_callback_templates_fit_the_limit(template: str) -> None:
    """Bot dinamik qiymat qo'shadigan HAR BIR tugma byudjetga sig'adi.

    Ro'yxat `grep -rn "callback_data=" app/bot/` dan olingan. Yangi
    dinamik tugma qo'shilsa shu ro'yxatga ham qo'shilishi kerak —
    pastdagi test buni eslatadi.
    """
    import secrets

    data = template.format(
        uuid=uuid.uuid4(),
        token=secrets.token_urlsafe(24),
        # `core/tokens.issue` aynan shuncha bayt beradi.
        link_token=secrets.token_urlsafe(32),
        sid=secrets.token_urlsafe(6),
    )
    assert len(data.encode()) <= LIMIT, f"{len(data.encode())} bayt: {data}"


def test_no_new_dynamic_callback_escapes_the_guard() -> None:
    """Manbadagi dinamik `callback_data` shablonlari RO'YXATDA bormi.

    Yuqoridagi parametrlar QO'LDA yozilgan — ya'ni yangi tugma qo'shilsa
    ular jimgina qolib ketishi mumkin edi. Bu test manbani o'qiydi va
    ro'yxatga kiritilmagan dinamik shablonni topadi.
    """
    import re

    known = {
        "apply:", "prep:", "cons:y:", "cons:n:", "cdoc:", "cdok:", "crev:",
        "reg:prog:", "req:region:", "fu:y:", "fu:n:",
        "rg:y:", "rg:n:", "lg:y:", "lg:n:", "rf:v:", "rf:b:", "rf:s:",
        # Qiymatlari QISQA va QOTIRILGAN (enum/til kodi/qadam nomi) —
        # ular o'sib ketmaydi.
        "ut:", "lang:", "reg:lang:", "reg:emp:", "req:mode:", "req:type:",
    }
    found: set[str] = set()
    for path in (Path(__file__).resolve().parent.parent / "app" / "bot").rglob("*.py"):
        for m in re.finditer(r'callback_data=f?"([^"{]*)\{', path.read_text()):
            found.add(m.group(1))
    unknown = found - known
    assert not unknown, (
        f"yangi dinamik callback_data prefiksi: {sorted(unknown)} — "
        "`test_dynamic_callback_templates_fit_the_limit` ga qo'shing"
    )
