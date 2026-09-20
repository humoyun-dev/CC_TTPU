"""Tezlikni cheklash — Redis'da qat'iy oyna (reja §13 ochiq qarzi).

NEGA KERAK: korxona havolasi AUTENTIFIKATSIYASIZ. Token 256 bit, ya'ni
topib olish amalda mumkin emas — lekin bu yerdagi xavf boshqa:

  - havola QO'LGA TUSHSA (forward qilingan xat, skrinshot, brauzer
    tarixi) uni cheksiz so'rash mumkin edi. Har so'rov PII qaytaradi,
    ya'ni butun ro'yxatni skreyp qilish bir daqiqada tugaydi;
  - `EmployerAccessLog` har urinishni yozadi — cheksiz so'rov jurnalni
    ham to'ldirardi va haqiqiy kirishlar shovqin ichida yo'qolardi.

NEGA QAT'IY OYNA (fixed window), sirpanuvchi emas: bitta `INCR` + bitta
`EXPIRE`. Chegarasi bor — oyna chetida limit ikki barobar o'tishi mumkin
(oxirgi soniyada N, keyingi oynaning birinchi soniyasida yana N). Bu yerda
maqsad aniq kvota emas, SKREYPNI to'xtatish; token-bucket uchun Lua skript
yoki qo'shimcha kutubxona kerak bo'lardi va foydasi shu maqsadga yetarli
emas.

REDIS O'CHSA OCHIQ QOLADI (fail-open). Sabab: Redis vaqtincha yo'q bo'lsa
ham korxona ro'yxatni ko'rishi kerak — cheklov XAVFSIZLIK NAZORATI emas,
suiiste'molni sekinlashtirish vositasi. Buning o'rniga xato LOGGA yoziladi,
ya'ni "cheklov ishlamayapti" jimgina o'tib ketmaydi. (Agar bu kelajakda
haqiqiy nazoratga aylansa — masalan pullik API — qaror qayta ko'rilishi
kerak.)
"""
from __future__ import annotations

import logging

from app.core.tokens import client

logger = logging.getLogger("ttpu.ratelimit")

_PREFIX = "rl:"


async def hit(bucket: str, key: str, *, limit: int, window_seconds: int) -> bool:
    """Bitta urinishni sanaydi. Limit OSHIB KETGAN bo'lsa `False`.

    `bucket` — cheklov turi ("employer_token"), `key` — kim/nima uchun.
    Redis ishlamasa `True` (o'tkazadi) va ogohlantirish logga tushadi.
    """
    redis_key = f"{_PREFIX}{bucket}:{key}"
    try:
        r = client()
        n = await r.incr(redis_key)
        if n == 1:
            # Faqat BIRINCHI urinishda: aks holda har so'rov oynani
            # uzaytirib, chegara hech qachon tiklanmasdi.
            await r.expire(redis_key, window_seconds)
        return int(n) <= limit
    except Exception as exc:  # noqa: BLE001 — cheklov ixtiyoriy, xizmat emas
        logger.warning("tezlik cheklovi ishlamadi (%s): %s", redis_key, exc)
        return True
