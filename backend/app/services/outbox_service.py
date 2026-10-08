"""Chiquvchi xabarlar navbati (outbox) — ishonchli yetkazish (reja §9).

ASOSIY QOIDA: qator biznes o'zgarishi BILAN BIR XIL TRANZAKSIYADA yoziladi va
xabar faqat COMMITDAN KEYIN yetkaziladi. Shu sababli:
  - tranzaksiya rollback bo'lsa xabar HAM ketmaydi ("bo'lmagan ish" haqida
    xabar bermaymiz);
  - xabar ketgan bo'lsa, biznes o'zgarishi ham albatta saqlangan.

Shuning uchun `enqueue()` COMMIT QILMAYDI — chaqiruvchining sessiyasiga
qo'shiladi, xuddi `audit.record` kabi.

EXACTLY-ONCE YO'Q va bunday da'vo qilinmaydi (reja §9). Tashqi xizmatga
yuborishda timeout noaniq bo'lishi mumkin (ketdimi-yo'qmi bilinmaydi) — bunda
qator `PENDING` qolib qayta urinishga tushadi, ya'ni TAKRORIY yetkazish mumkin.
`dedup_key` ICHKI takroriy hodisani to'xtatadi, provayder tomonini emas.
"""
from __future__ import annotations

import logging
import re
import uuid
from typing import Any

from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.i18n import namespaces, t
from app.models.enums import NotificationChannel, UserLanguage
from app.models.event import NotificationOutbox

logger = logging.getLogger("ttpu.outbox")

# Bu bosqichda YUBORILADIGAN kanallar (qaror S). `PLATFORM` uchun jadval ham,
# endpoint ham, o'quvchi ham yo'q — navbatga qo'yilsa qator abadiy `PENDING`
# turib, har tikda qayta urinib `FAILED` ga aylanardi va buni hech kim
# ko'rmasdi.
SENDABLE = (NotificationChannel.TELEGRAM, NotificationChannel.EMAIL)


# Payload qiymati SHU BELGI bilan boshlansa — u MATN emas, TARJIMA KALITI.
#
# NEGA KERAK: payload bazada SAQLANADI va matn o'qish PAYTIDA, o'quvchining
# HOZIRGI tilida renderlanadi (qaror DA). Enum qiymatini (`JOB`, `CONTACT`)
# to'g'ridan-to'g'ri qo'ysak, talaba "Arizangiz qabul qilindi (JOB)" deb
# ko'radi. Tarjimani `enqueue` paytida yozib qo'ysak esa TIL MUZLAYDI:
# talaba tilini o'zgartirsa eski xabar eski tilda qoladi.
#
# Kalit sifatida saqlash ikkisini ham yechadi. `@` ATAYLAB: oddiy matn
# (korxona nomi, lavozim) tasodifan kalit deb talqin qilinmasligi kerak.
# Lekin ERKIN matn ham `@` bilan boshlanishi mumkin — xodim xabari
# ("@guruh, ertaga..."), suhbat joyi ("@zoom") — shuning uchun kalit deb
# faqat kalit SHAKLIDAGI qiymat olinadi (`_key_of`).
_KEY_PREFIX = "@"
_KEY_RE = re.compile(r"[a-z_]+(?:\.\w+)+")


def _key_of(value: Any) -> str | None:
    """`@doctype.RESUME_CV` -> `doctype.RESUME_CV`; erkin matn -> `None`.

    Kalit: bo'shliqsiz, nuqtali va katalogdagi nom fazosidan (`doctype.`,
    `request.`). Ilgari `@` bilan boshlangan HAR satr kalit hisoblanardi:
    "@guruh, ..." degan xabar topilmagan kalit bo'lib FAILED bo'lardi.
    """
    if not (isinstance(value, str) and value.startswith(_KEY_PREFIX)):
        return None
    key = value[len(_KEY_PREFIX):]
    if not _KEY_RE.fullmatch(key):
        return None
    if key.split(".", 1)[0] in namespaces():
        return key
    # Kalit SHAKLIDA, lekin nom fazosi noma'lum: erkin matn ("@email.uz")
    # yoki koddagi xato kalit — matn sifatida ketadi, operator logda ko'radi.
    logger.warning("payload: noma'lum nom fazosi, matn sifatida: %s", value)
    return None


def render(template_key: str, language: UserLanguage, payload: dict | None) -> str | None:
    """Qator matnini renderlaydi. Kalit topilmasa `None`.

    BITTA JOYDA: worker (yetkazish) va ilova ichidagi ro'yxat AYNI shu
    funksiyani chaqiradi. Ikki joyda alohida yozilsa vaqt o'tib ajralib
    ketardi — masalan `t()` ning kalit qaytarish xatti-harakati faqat
    bittasida qo'riqlanib, ikkinchisida foydalanuvchiga `notify.foo`
    degan matn ko'rinardi.

    `t()` KALIT TOPILMASA KALITNING O'ZINI qaytaradi (va formatlaydi ham,
    chunki kalitda `{}` yo'q). Shuning uchun tekshiruv shu yerda: qiymat
    kalitga teng bo'lsa render MUVAFFAQIYATSIZ.
    """
    data = {}
    for key, value in (payload or {}).items():
        if isinstance(value, list):
            # Ro'yxat (masalan o'zgargan maydonlar): har element tarjima qilinadi
            # va ", " bilan birlashtiriladi. Bitta kalit topilmasa — butun render
            # muvaffaqiyatsiz (yakka qiymat bilan bir xil qattiqlik).
            parts = []
            for item in value:
                k = _key_of(item)
                txt = t(k, language) if k is not None else str(item)
                if k is not None and txt == k:
                    logger.warning("payload tarjima kaliti topilmadi: %s", k)
                    return None
                parts.append(txt)
            data[key] = ", ".join(parts)
            continue
        i18n_key = _key_of(value)
        if i18n_key is not None:
            rendered = t(i18n_key, language)
            if rendered == i18n_key:
                # Kalit topilmadi. Shablon kaliti bilan BIR XIL qattiqlik:
                # xom `request.type.JOB` ni foydalanuvchiga ko'rsatgandan
                # ko'ra render MUVAFFAQIYATSIZ deb hisoblaymiz — chaqiruvchi
                # buni xato sifatida qayd etadi va operator ko'radi.
                logger.warning("payload tarjima kaliti topilmadi: %s", i18n_key)
                return None
            data[key] = rendered
        else:
            data[key] = value

    text = t(template_key, language, **data)
    return None if text == template_key else text


async def enqueue(
    db: AsyncSession,
    *,
    channel: NotificationChannel,
    recipient_user_id: uuid.UUID,
    template_key: str,
    dedup_key: str,
    payload: dict[str, Any] | None = None,
    # Inline tugmalar (reja §11) — FAQAT Telegramda ishlaydi, pochtada
    # e'tiborsiz qoladi. `[{"text_key": ..., "callback_data": ...}]`.
    buttons: list[dict[str, Any]] | None = None,
    language: UserLanguage = UserLanguage.UZ,
) -> None:
    """Navbatga qo'yadi. Takroriy `dedup_key` — JIMGINA o'tkazib yuboriladi.

    `ON CONFLICT DO NOTHING` ATAYLAB: oddiy `INSERT` `IntegrityError` berib
    CHAQIRUVCHINING BUTUN TRANZAKSIYASINI bekor qilardi — ya'ni takroriy
    bildirishnoma talabaning arizasini ham yo'q qilib yuborardi. Xabar
    ikkinchi marta kerak emas, lekin ariza kerak.
    """
    stmt = (
        pg_insert(NotificationOutbox)
        .values(
            channel=channel,
            recipient_user_id=recipient_user_id,
            template_key=template_key,
            payload=payload or {},
            buttons=buttons or [],
            language=language,
            dedup_key=dedup_key,
        )
        .on_conflict_do_nothing(index_elements=["dedup_key"])
    )
    await db.execute(stmt)
