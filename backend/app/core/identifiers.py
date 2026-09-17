"""Login identifikatorini klassifikatsiya qilish: @turin.uz pochta yoki username.

- Talaba  -> korporativ pochta (`aziz.karimov@turin.uz`)
- Xodim   -> qisqa username   (`admin`, `karyera.officer`)

Toza funksiya — Redis/DB'ga bog'liq emas, alohida test qilinadi.
"""
from __future__ import annotations

import re
from typing import Literal

from app.core.config import settings

IdentifierKind = Literal["email", "username"]

# Kamida 2, ko'pi bilan 50 belgi; chekkalarda ajratuvchi bo'lmasin.
_USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,48}[a-z0-9]$")


def classify_identifier(raw: str) -> tuple[IdentifierKind, str] | None:
    """(kind, normalized) qaytaradi yoki qoidaga tushmasa None.

    - email:    "<biror-narsa>@<ALLOWED_EMAIL_DOMAIN>" (kichik harfga keltiriladi)
    - username: 2..50 belgi, [a-z0-9._-], `@` YO'Q (kichik harfga keltiriladi)
    """
    v = raw.strip()
    if not v:
        return None

    low = v.lower()
    suffix = f"@{settings.ALLOWED_EMAIL_DOMAIN.lower()}"
    if low.endswith(suffix) and len(low) > len(suffix) and low.count("@") == 1:
        return ("email", low)

    if "@" not in low and _USERNAME_RE.match(low):
        return ("username", low)

    return None


if __name__ == "__main__":  # ponytail: freymvorksiz self-check
    assert classify_identifier("Aziz.Karimov@turin.uz") == ("email", "aziz.karimov@turin.uz")
    assert classify_identifier("  student@TURIN.UZ ") == ("email", "student@turin.uz")
    assert classify_identifier("admin") == ("username", "admin")
    assert classify_identifier("Karyera.Officer") == ("username", "karyera.officer")
    assert classify_identifier("super_admin-1") == ("username", "super_admin-1")
    assert classify_identifier("aziz@gmail.com") is None       # boshqa domen
    assert classify_identifier("a@b@turin.uz") is None          # ikkita @
    assert classify_identifier("@turin.uz") is None             # lokal qism yo'q
    assert classify_identifier("a") is None                     # juda qisqa
    assert classify_identifier(".admin") is None                # ajratuvchi bilan boshlandi
    assert classify_identifier("admin.") is None                # ajratuvchi bilan tugadi
    assert classify_identifier("ad min") is None                # bo'sh joy
    assert classify_identifier("x" * 51) is None                # juda uzun
    assert classify_identifier("") is None
    print("identifiers: OK")
