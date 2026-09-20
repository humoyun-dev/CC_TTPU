"""Yetkazish natijasi — Telegram va pochta uchun umumiy tur (reja §9).

Nega alohida tur, `bool` emas: reja §9 `provider message ID` va `error` ni
SAQLASHNI talab qiladi. Ilgari ikkala transport ham faqat `True/False`
qaytarardi, ya'ni:

  - `provider_message_id` ustuni bor edi, lekin HECH QACHON yozilmasdi;
  - Telegram bergan haqiqiy xato matni faqat LOGGA tushardi, `last_error` ga
    esa umumiy "Telegram API rad etdi" yozilardi — operator nima bo'lganini
    bilishi uchun logni qidirishi kerak edi.

`__bool__` ATAYLAB aniqlangan: mavjud chaqiruvlar natijani `if not sent:`
ko'rinishida tekshiradi. Dataclass o'zi HAR DOIM rost bo'ladi, ya'ni bu
metodsiz "yuborilmadi" holati jimgina "yuborildi" bo'lib qolardi.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SendResult:
    """`ok` — provayder QABUL QILDI, xolos.

    Bu "talaba o'qidi" degani EMAS va "talaba javob berdi" degani ham emas
    (reja §9). Telegram'da read receipt yo'q, shuning uchun tizim hech qayerda
    "o'qildi" deb yozmaydi.
    """

    ok: bool
    message_id: str | None = None
    error: str | None = None
    # Timeout/uzilish: yuborilgan-yuborilmagani BILINMAYDI. Qayta urinish
    # TAKRORIY yetkazishga olib kelishi mumkin — exactly-once yo'q (reja §9).
    # Operator `last_error` da shu belgini ko'rib dublikat ehtimolini biladi.
    ambiguous: bool = False

    def __bool__(self) -> bool:
        return self.ok

    @classmethod
    def sent(cls, message_id: str | None = None) -> SendResult:
        return cls(ok=True, message_id=message_id)

    @classmethod
    def failed(cls, error: str, *, ambiguous: bool = False) -> SendResult:
        return cls(ok=False, error=error, ambiguous=ambiguous)


# Xato matni uzunligi: `notification_outbox.last_error` — TEXT, lekin
# provayder javobi kilobaytlarcha HTML bo'lishi mumkin. Kesib qo'yamiz.
ERROR_MAX = 500


def clip(text: str) -> str:
    return text if len(text) <= ERROR_MAX else text[: ERROR_MAX - 1] + "…"
