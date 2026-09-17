"""M0 self-check — toza (Redis/DB'siz) qismlar: identifikator, i18n, OTP kod, enum.

Ikki rejimda ishlaydi:
    pytest -q                     # freymvork orqali
    python tests/test_m0.py      # freymvorksiz (deps o'rnatilmagan muhitда)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

# app.core.config.Settings default'siz maydonlarni talab qiladi — import'dan oldin
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("DEBUG", "true")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.i18n import normalize_lang, t  # noqa: E402
from app.core.identifiers import classify_identifier  # noqa: E402
from app.models.enums import CEFR_RANK, CEFRLevel, UserLanguage  # noqa: E402

_LOCALES = Path(__file__).resolve().parent.parent / "app" / "locales"


def test_classify_identifier() -> None:
    # Talaba -> korporativ pochta; xodim -> username.
    assert classify_identifier("Aziz.Karimov@turin.uz") == ("email", "aziz.karimov@turin.uz")
    assert classify_identifier("  x@TURIN.UZ ") == ("email", "x@turin.uz")
    assert classify_identifier("admin") == ("username", "admin")
    assert classify_identifier("Karyera.Officer") == ("username", "karyera.officer")
    assert classify_identifier("super_admin-1") == ("username", "super_admin-1")
    assert classify_identifier("aziz@gmail.com") is None       # boshqa domen
    assert classify_identifier("a@b@turin.uz") is None          # ikkita @
    assert classify_identifier("@turin.uz") is None             # lokal qism yo'q
    assert classify_identifier("a") is None                     # juda qisqa
    assert classify_identifier(".admin") is None
    assert classify_identifier("admin.") is None
    assert classify_identifier("ad min") is None
    assert classify_identifier("x" * 51) is None
    assert classify_identifier("") is None


def test_i18n_lang_normalize() -> None:
    assert normalize_lang(None) is UserLanguage.UZ
    assert normalize_lang("ru") is UserLanguage.RU
    assert normalize_lang("en-US,en;q=0.9") is UserLanguage.EN
    assert normalize_lang("de") is UserLanguage.UZ  # noma'lum → default
    assert normalize_lang(UserLanguage.RU) is UserLanguage.RU


def test_i18n_lookup_and_fallback() -> None:
    assert t("auth.credentials_invalid", "en") == "Invalid login or password."
    assert t("auth.credentials_invalid", "ru") == "Неверный логин или пароль."
    assert "https://x/verify" in t("email.verify_body", "uz", link="https://x/verify", hours=24)
    assert t("no.such.key", "en") == "no.such.key"  # jim tushmaydi


def test_locale_files_have_identical_keys() -> None:
    catalogs = {
        p.stem: set(json.loads(p.read_text(encoding="utf-8")))
        for p in _LOCALES.glob("*.json")
    }
    assert set(catalogs) == {"uz", "ru", "en"}
    assert catalogs["uz"] == catalogs["ru"] == catalogs["en"], "tarjima kalitlari mos emas"


def test_password_hash_roundtrip() -> None:
    from app.core.security import hash_password, verify_password

    h = hash_password("to'g'ri-parol-123")
    assert h != "to'g'ri-parol-123" and h.startswith("$argon2")
    assert verify_password("to'g'ri-parol-123", h) is True
    assert verify_password("boshqa-parol", h) is False
    # Parolsiz hisob kira olmaydi — lekin soxta xesh bilan baribir hisoblash bajariladi
    # (javob vaqti hisob mavjudligini oshkor qilmasin).
    assert verify_password("nimadir", None) is False
    assert verify_password("nimadir", "buzuq-xesh") is False


def test_cefr_rank_monotonic() -> None:
    ranks = [CEFR_RANK[lvl] for lvl in CEFRLevel]
    assert ranks == sorted(ranks) == [1, 2, 3, 4, 5, 6]
    assert CEFR_RANK[CEFRLevel.C1] > CEFR_RANK[CEFRLevel.B2]


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"  ok  {fn.__name__}")
    print(f"\n{len(fns)} ta tekshiruv o'tdi")
