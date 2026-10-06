"""Outbox drenaji — navbatdagi xabarlarni yetkazadi (reja §9).

Beat har daqiqada `drain_outbox` ni chaqiradi. Task qatorlarni BITTADAN oladi
va har birini ALOHIDA tranzaksiyada commit qiladi — ya'ni bitta provayder
xatosi yoki taskning o'ldirilishi boshqalarning natijasini bekor qilmaydi.

QATORNI EGALLASH: `SELECT ... FOR UPDATE SKIP LOCKED` (bitta qator).
Ikki worker parallel ishlasa, ikkinchisi birinchi qulflagan qatorni O'TKAZIB
YUBORADI — kutib turmaydi va, eng muhimi, XUDDI SHU qatorni ikkinchi marta
yubormaydi. `skip_locked` bo'lmasa ikkalasi ham bir xil qatorni o'qib, talaba
xabarni ikki marta olardi.

Uchta himoya shu yerda (har biri haqiqiy nosozlikdan keyin qo'shilgan, izohlar
funksiyalar ichida): qator-ba-qator commit, zaharli qator uchun `try/except`,
va Celery vaqt limitidan oldin to'xtaydigan budjet.

"Yuborildi" — bu PROVAYDER qabul qildi, xolos. "O'qildi" va "javob berdi"
BOSHQA narsalar: Telegram'da read receipt yo'q, shuning uchun bu yerda o'qilgan
deb hech narsa yozilmaydi (reja §9).
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from time import monotonic

from sqlalchemy import select

from app.core import mailer, notifications
from app.core.database import AsyncSessionLocal
from app.core.delivery import SendResult, clip
from app.core.i18n import t
from app.models.enums import NotificationChannel, OutboxStatus
from app.models.event import NotificationOutbox
from app.models.user import User
from app.services import outbox_service
from app.services.outbox_service import SENDABLE
from app.workers.celery_app import celery_app, run_async

logger = logging.getLogger("ttpu.outbox.worker")

_BATCH = 50
# Vaqt budjeti: Celery `task_soft_time_limit` = 240s. Provayder sekin bo'lsa
# (Telegram 10s, SMTP 15s timeout) 50 qator 500-750s ketishi mumkin, ya'ni
# task O'RTADA o'ldirilardi. Budjet tugaganda o'zimiz to'xtaymiz — qolgan
# qatorlar keyingi tikda olinadi.
_TIME_BUDGET_SECONDS = 180
_MAX_ATTEMPTS = 6
# Eksponensial backoff: 1, 2, 4, 8, 16 daqiqa. Oltinchi urinishdan keyin
# qator `FAILED` bo'ladi, ya'ni oltinchi kechikish hech qachon qo'llanmaydi.
_BACKOFF_BASE_SECONDS = 60

def _unavailable_channel(row: NotificationOutbox, user: User) -> str | None:
    """Kanal MAVJUD EMASmi? Mavjud bo'lmasa sabab matni, aks holda `None`.

    Bu XATO emas, shuning uchun qayta urinish ham, `attempts` ni oshirish ham
    ma'nosiz: `attempts` HAQIQIY yuborish urinishlarini sanaydi. Ilgari
    PLATFORM kanali bu yerda tekshirilib `attempts=0` bilan `SKIPPED` bo'lardi,
    Telegram bog'lanmagan holat esa `_deliver` ichida tutilib `attempts` ni
    oshirardi — bir xil hodisa, ikki xil hisob. Qoida endi BITTA joyda.
    """
    if row.channel not in SENDABLE:
        # `PLATFORM` — YUBORISHNI TALAB QILMAYDIGAN kanal (0011): qator
        # `GET /notifications` da ko'rinadi, ya'ni u ALLAQACHON yetkazilgan.
        # Shuning uchun urinish ham, qayta urinish ham ma'nosiz.
        #
        # Ilgari bu izoh "o'quvchi yo'q" deb yozilgan edi (qaror S) — endi
        # o'quvchi BOR, lekin xulosa o'zgarmaydi: bu kanal chiqmaydi.
        return f"kanal yuborilmaydi (ilovada ko'rinadi): {row.channel.value}"
    if row.channel is NotificationChannel.TELEGRAM and not user.telegram_id:
        # Reja §9: "Telegram bog'lanmagan bo'lsa bu kanalni alohida qayd et".
        # Oddiy xato kabi 6 marta urinib FAILED qilsak, jurnalda "Telegram
        # ishlamadi" degan yolg'on manzara qolardi — sabab esa boshqa.
        return "Telegram bog'lanmagan — kanal mavjud emas"
    if row.channel is NotificationChannel.EMAIL and not user.corporate_email:
        # 0017 dan keyin pochta IXTIYORIY: botdan ro'yxatdan o'tgan talabada
        # u yo'q. Ilgari qator 6 marta "yuborilib" FAILED bo'lardi.
        return "pochta manzili yo'q — kanal mavjud emas"
    return None


def _next_attempt_delay(attempts: int) -> timedelta:
    return timedelta(seconds=_BACKOFF_BASE_SECONDS * (2 ** max(0, attempts - 1)))


async def _deliver(row: NotificationOutbox, user: User) -> SendResult:
    """Bitta qatorni yetkazadi.

    `SendResult` qaytaradi: reja §9 `provider message ID` va `error` ni
    saqlashni talab qiladi. Ilgari bu funksiya `(bool, str)` qaytarib,
    provayderning haqiqiy xato matnini "Telegram API rad etdi" degan umumiy
    satrga almashtirardi — operator sababini bilishi uchun logni qidirishi
    kerak edi, `message_id` esa hech qachon saqlanmasdi.
    """
    # Render `outbox_service` da — ilova ichidagi ro'yxat bilan BITTA joyda.
    text = outbox_service.render(row.template_key, row.language, row.payload)
    if text is None:
        # Kalit topilmasa qator SENT bo'lib yopilardi va talaba
        # "request.submitted" degan matn olardi — jim noto'g'ri yetkazish.
        return SendResult.failed(f"tarjima kaliti topilmadi: {row.template_key}")

    if row.channel is NotificationChannel.TELEGRAM:
        # Tugmalar matn KALITI bilan saqlanadi — foydalanuvchi tilida shu
        # yerda renderlanadi (`payload` bilan bir xil mantiq, reja §11).
        markup = None
        if row.buttons:
            markup = {
                "inline_keyboard": [
                    [
                        {
                            "text": t(b["text_key"], row.language),
                            "callback_data": b["callback_data"],
                        }
                        for b in row.buttons
                    ]
                ]
            }
        if not user.telegram_id:
            # Bu yergacha yetib kelmasligi kerak: `_unavailable_channel` bu
            # holatni `_drain_once` da tutadi. Qo'riqchi baribir qoldirilgan —
            # `_deliver` boshqa joydan chaqirilsa `None` chat_id bilan
            # yuborishga urinmasin.
            return SendResult.failed("Telegram bog'lanmagan (kutilmagan yo'l)")
        return await notifications.send_message(
            user.telegram_id, text, reply_markup=markup
        )

    if row.channel is NotificationChannel.EMAIL:
        # Pochtada tugma YO'Q va bu yetkazishni buzmaydi: savol matni
        # talabani web'ga yo'naltiradi (`/followups/pending`). Tugmani
        # jimgina tashlab yubormaymiz — matnda eslatma bor.
        return await mailer.send(
            user.corporate_email, t("email.generic_subject", row.language), text
        )

    return SendResult.failed(f"kanal qo'llab-quvvatlanmaydi: {row.channel.value}")


async def _claim_one(db) -> NotificationOutbox | None:
    """Navbatdan BITTA qatorni qulflab oladi.

    Nega bittadan: ilgari 50 qator BITTA tranzaksiyada olinib, hammasi
    yuborilgandan KEYIN bitta commit qilinardi. Modul docstring'i esa "har
    birini alohida commit qiladi" deb yozardi — ya'ni himoya HUJJATDA bor,
    kodda yo'q edi. Oqibati jim va og'ir:

      SMTP javob bermasa (timeout 15s), 30 ta qator uchun 450s ketadi, Celery
      `task_time_limit=300` da taskni O'LDIRADI, commit hech qachon
      bajarilmaydi -> muvaffaqiyatli YETKAZILGAN xabarlarning qaydi rollback
      bo'ladi va `attempts` ham saqlanmaydi. Keyingi tikda xuddi shu qatorlar
      qaytadan olinadi: talaba xabarni HAR TIKDA qayta oladi, `attempts`
      hech qachon o'smaydi, qator hech qachon `FAILED` bo'lmaydi — abadiy
      tsikl.

    Qatorni bittadan olish qulfni ham qisqartiradi: `SKIP LOCKED` tufayli
    ikkinchi worker faqat SHU qatorni o'tkazib yuboradi, qolgan 49 tasini
    emas.
    """
    return (
        await db.execute(
            select(NotificationOutbox)
            .where(
                NotificationOutbox.status == OutboxStatus.PENDING,
                NotificationOutbox.next_attempt_at.is_(None)
                | (NotificationOutbox.next_attempt_at <= datetime.now(UTC)),
            )
            .order_by(NotificationOutbox.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
    ).scalar_one_or_none()


# Noaniq yetkazish belgisi — `last_error` BOSHIDA turadi, ya'ni operator
# jurnalda birinchi ko'radigan narsa shu bo'ladi.
_AMBIGUOUS_MARK = "NOANIQ (dublikat bo'lishi mumkin)"


def _apply_failure(row: NotificationOutbox, result: SendResult) -> bool:
    """Xatoni qatorga yozadi. `True` — qator `FAILED` bo'ldi.

    `result.ambiguous` — YUBORILGAN-YUBORILMAGANI BILINMAYDI holati (timeout,
    ulanish uzilishi). Bu belgi `last_error` MATNIGA qo'shiladi: `ambiguous`
    maydonining o'zi DB'da ustun emas, ya'ni saqlanmasa umuman yo'qolardi.
    Aynan shu xato men bir soat oldin qo'shgan kodda bor edi — `delivery.py`
    izohi "operator `last_error` da shu belgini ko'radi" deb DA'VO qilardi,
    lekin pochta yo'lida matn "SMTP: Connection reset" bo'lib, oddiy
    yetkazilmaslikdan farq qilmasdi.

    Nega muhim: SMTP xatni DATA bosqichida qabul qilib, yakuniy javobda uzilsa
    xat YETKAZILGAN bo'ladi. Qator retry'ga tushadi va talaba xatni ikki marta
    oladi. Operator sababini bilmasa uchinchi nusxani QO'LDA yuboradi.
    """
    error = result.error
    if result.ambiguous and error and not error.startswith("NOANIQ"):
        error = f"{_AMBIGUOUS_MARK}: {error}"
    row.last_error = error
    if row.attempts >= _MAX_ATTEMPTS:
        row.status = OutboxStatus.FAILED
        logger.warning(
            "outbox %s: %s urinishdan keyin FAILED (%s)", row.id, row.attempts, error
        )
        return True
    row.next_attempt_at = datetime.now(UTC) + _next_attempt_delay(row.attempts)
    return False


async def _drain_once() -> dict:
    sent = failed = skipped = 0
    processed = 0
    deadline = monotonic() + _TIME_BUDGET_SECONDS

    while processed < _BATCH:
        if monotonic() > deadline:
            # Celery `task_soft_time_limit` dan oldin O'ZIMIZ to'xtaymiz.
            # Aks holda task o'rtada o'ldirilardi (yuqoridagi izohga qara).
            logger.info(
                "outbox: vaqt budjeti tugadi, %s qator ishlandi (navbat qoldi)",
                processed,
            )
            break

        async with AsyncSessionLocal() as db:
            row = await _claim_one(db)
            if row is None:
                break
            processed += 1

            user = await db.get(User, row.recipient_user_id)
            if user is None or not user.is_active:
                row.status = OutboxStatus.SKIPPED
                row.last_error = "qabul qiluvchi topilmadi yoki faol emas"
                skipped += 1
                await db.commit()
                continue

            unavailable = _unavailable_channel(row, user)
            if unavailable is not None:
                row.status = OutboxStatus.SKIPPED
                row.last_error = unavailable
                skipped += 1
                await db.commit()
                continue

            row.attempts += 1
            try:
                result = await _deliver(row, user)
            except Exception as exc:  # noqa: BLE001
                # ZAHARLI QATOR himoyasi. `_deliver` ning birinchi amali —
                # `t(template_key, **payload)`, u esa `str.format` chaqiradi:
                # shablonda `{company}` bor-u payload'da yo'q bo'lsa `KeyError`
                # ko'tariladi. Ilgari bu istisno `_drain_once` dan tashqariga
                # chiqib, commitni bajarilmas qilardi va zaharli qator
                # `created_at` bo'yicha HAR SAFAR birinchi bo'lib olinardi —
                # ya'ni BITTA nosoz qator BUTUN navbatni abadiy bloklardi va
                # hech kim hech qanday xabar olmasdi.
                logger.exception("outbox %s: yetkazishda kutilmagan xato", row.id)
                result = SendResult.failed(clip(f"ichki xato: {exc!r}"))

            if result.ok:
                row.status = OutboxStatus.SENT
                row.sent_at = datetime.now(UTC)
                # "SENT" = PROVAYDER QABUL QILDI. Talaba o'qidi degani EMAS.
                row.provider_message_id = result.message_id
                row.last_error = None
                sent += 1
            elif _apply_failure(row, result):
                failed += 1

            await db.commit()

    return {"sent": sent, "failed": failed, "skipped": skipped}


@celery_app.task(name="app.workers.notification_tasks.drain_outbox")
def drain_outbox() -> dict:
    return run_async(_drain_once())
