"""Xodim uchun ikki bosqichli kirish (2FA, TOTP) — `/auth/2fa` (migratsiya 0025)."""
from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()
