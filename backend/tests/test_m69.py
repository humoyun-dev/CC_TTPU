"""M69 — bot menyusi qisqartirildi (dekan varag'i IMG_3945).

    docker compose exec -T api python -m pytest -q tests/test_m69.py

Menyu: Bandlik arizasi, Amaliyot (+ Til, Web parol). Bandlik arizasida stajirovka tanlovi yo'q.
Salomlashuv "1 daqiqa" deydi; talaba ID so'rovida guvohnoma eslatilmaydi.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.bot.handlers import requests as bot_requests  # noqa: E402
from app.bot.texts import MENU, is_menu, menu_label, tr  # noqa: E402


def test_main_menu_has_only_requests_and_practice_sections() -> None:
    for lang in ("UZ", "RU", "EN"):
        labels = {b.text for row in MENU(lang).keyboard for b in row}
        assert labels == {
            menu_label(k, lang) for k in ("menu.request", "menu.practice", "menu.language", "menu.web_password")
        }, (lang, labels)
    assert MENU("UZ").keyboard[0][0].text == menu_label("menu.request", "UZ"), "birinchi tugma — Bandlik arizasi"


def test_removed_buttons_still_recognised_for_stale_keyboards() -> None:
    # Ekranda eski klaviatura qolgan talaba "Hujjatlarim"ni bossa, bot jim qolmasligi kerak.
    assert is_menu(menu_label("menu.documents", "UZ"), "menu.documents")
    assert menu_label("menu.documents", "UZ") not in {b.text for row in MENU("UZ").keyboard for b in row}


def test_practice_button_is_called_amaliyot() -> None:
    assert tr("menu.practice", "UZ") == "Amaliyot"
    assert tr("menu.practice", "RU") == "Практика"
    assert tr("menu.practice", "EN") == "Practice"


def test_request_type_choice_has_no_traineeship() -> None:
    assert [code for code, _ in bot_requests._TYPES] == ["JOB", "INTERNSHIP"]


def test_registration_texts_follow_the_sheet() -> None:
    assert "1 daqiqa" in tr("rf.start_register", "UZ")
    for lang, stale in (("UZ", "guvohnoma"), ("RU", "билет"), ("EN", "student card")):
        for key in ("rf.ask.student_id_number", "regflow.invalid.student_id_number"):
            assert stale not in tr(key, lang), (key, lang)


def test_no_text_points_to_a_removed_button() -> None:
    for lang in ("UZ", "RU", "EN"):
        assert "Arizalarim" not in tr("consent.docs_expired", lang) and "заявки" not in tr("consent.docs_expired", lang)
        assert "applications" not in tr("consent.docs_expired", lang)
