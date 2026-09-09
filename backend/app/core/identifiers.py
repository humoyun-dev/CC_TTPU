"""Login identifikatorini klassifikatsiya qilish: @turin.uz pochta yoki talaba ID.

Toza funksiya — Redis/DB'ga bog'liq emas, alohida test qilinadi.
"""
from __future__ import annotations

from typing import Literal

from app.core.config import settings

IdentifierKind = Literal["email", "student_id"]


def classify_identifier(raw: str) -> tuple[IdentifierKind, str] | None:
    """(kind, normalized) qaytaradi yoki qoidaga tushmasa None.

    - email:      "<biror-narsa>@<ALLOWED_EMAIL_DOMAIN>" (kichik harfga keltiriladi)
    - student_id: 4..20 belgi, harf+raqam (masalan "AUT2100101") yoki faqat raqam
    """
    v = raw.strip()
    if not v:
        return None

    low = v.lower()
    suffix = f"@{settings.ALLOWED_EMAIL_DOMAIN.lower()}"
    if low.endswith(suffix) and len(low) > len(suffix) and low.count("@") == 1:
        return ("email", low)

    if v.isascii() and v.isalnum() and 4 <= len(v) <= 20 and any(c.isdigit() for c in v):
        return ("student_id", v.upper())

    return None


if __name__ == "__main__":  # ponytail: freymvorksiz self-check
    assert classify_identifier("Aziz.Karimov@turin.uz") == ("email", "aziz.karimov@turin.uz")
    assert classify_identifier("  student@TURIN.UZ ") == ("email", "student@turin.uz")
    assert classify_identifier("AUT2100101") == ("student_id", "AUT2100101")
    assert classify_identifier("2100101") == ("student_id", "2100101")
    assert classify_identifier("aziz@gmail.com") is None       # boshqa domen
    assert classify_identifier("abc") is None                   # juda qisqa
    assert classify_identifier("no-digits-here") is None        # raqam yo'q
    assert classify_identifier("") is None
    assert classify_identifier("a@b@turin.uz") is None          # ikkita @
    print("identifiers: OK")
