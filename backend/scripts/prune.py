"""Qo'shib boriladigan jadvallarni tozalash (retention).

    python -m scripts.prune                              # faqat HISOBOT
    python -m scripts.prune --outbox-days 90 --apply     # yetkazilganlarni o'chirish
    python -m scripts.prune --access-logs-days 365 --apply
    python -m scripts.prune --audit-days 730 --apply     # ATAYLAB standartsiz

NEGA SKRIPT, AVTOMATIK BEAT ISHI EMAS: audit va kirish jurnallarini
o'chirish — TASHKILOT QARORI (saqlash muddati, huquqiy talab), dasturchi
qarori emas. Beat ishi ularni hech kim so'ramasdan o'chirib yuborardi.
Skript esa operator ataylab (yoki o'zi qo'ygan cron bilan) ishga tushiradi.

STANDART — QURUQ ISH (dry-run): `--apply` berilmasa hech narsa
o'chirilmaydi, faqat nechta qator tegishli ekani ko'rsatiladi.

`status_events` TOZALANMAYDI va bu ataylab — pastdagi izohga qarang.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import timedelta

from sqlalchemy import text

from app.core.database import AsyncSessionLocal, engine

# Har band: (nom, tavsif, SQL sharti). `:cutoff` — hisoblangan sana.
#
# OUTBOX: FAQAT yakuniy holatlar. `PENDING` — TIRIK navbat, uni o'chirish
# yetkazilmagan xabarni yo'q qilish bo'lardi.
#
# Eskalatsiya holati 0012 dan keyin `followup_tasks.escalated_at` da, ya'ni
# outboxni tozalash eslatmalarni QAYTA yubormaydi. Qolgan `dedup_key` lar
# (`request:*`, `interest:*`, `list:*`) faqat o'z hodisasi uchun ishlaydi va
# 90 kundan keyin o'sha hodisalar allaqachon yopilgan.
_OUTBOX = (
    "notification_outbox",
    "yetkazilgan/yakunlangan xabarlar (PENDING TEGILMAYDI)",
    """DELETE FROM notification_outbox
       WHERE status IN ('SENT', 'FAILED', 'SKIPPED')
         AND created_at < :cutoff""",
)

# KORXONA KIRISH JURNALI: kim, qachon, nimaga kirdi. Bu PII kirishining
# dalili — qisqa muddat xavfli, cheksiz saqlash ham ma'nosiz.
_ACCESS = (
    "employer_access_logs",
    "korxona havolasi bo'yicha kirish jurnali",
    "DELETE FROM employer_access_logs WHERE created_at < :cutoff",
)

# AUDIT: standart qiymat ATAYLAB YO'Q. Operator muddatni O'ZI aytishi kerak.
_AUDIT = (
    "audit_log",
    "audit jurnali (muddat MAJBURIY ko'rsatiladi)",
    "DELETE FROM audit_log WHERE created_at < :cutoff",
)


async def _run(table: str, desc: str, sql: str, days: int, apply: bool) -> None:
    count_sql = text(
        sql.replace("DELETE FROM", "SELECT count(*) FROM", 1).replace(
            "\n       ", " "
        )
    )
    cutoff_sql = text(f"SELECT now() - make_interval(days => {int(days)})")
    async with AsyncSessionLocal() as db:
        cutoff = (await db.execute(cutoff_sql)).scalar_one()
        n = (await db.execute(count_sql, {"cutoff": cutoff})).scalar_one()
        print(f"{table:24} {desc}")
        print(f"{'':24} {days} kundan eski: {n} qator (chegara {cutoff:%Y-%m-%d})")
        if not apply:
            print(f"{'':24} QURUQ ISH — o'chirilmadi (--apply bering)")
            return
        if n == 0:
            return
        res = await db.execute(text(sql), {"cutoff": cutoff})
        await db.commit()
        print(f"{'':24} O'CHIRILDI: {res.rowcount} qator")


# AI baholari keshi — BIZNES MA'NOSIGA EGA EMAS. O'chirilsa natija faqat
# qayta hisoblanadi (va pul sarflanadi), hech qanday tarix yo'qolmaydi.
# Shuning uchun uni tozalash XAVFSIZ, `status_events` dan farqli.
_AI_CACHE = (
    "ai_score_cache",
    "AI baholari keshi (o'chirilsa faqat qayta hisoblanadi)",
    "DELETE FROM ai_score_cache WHERE updated_at < :cutoff",
)


# Yuklashda fayl AVVAL omborga, qator KEYIN DB'ga yoziladi (commit). Shu
# oraliqdagi fayl "yetim" ko'rinadi — undan yosh fayllarga tegilmaydi.
MIN_ORPHAN_AGE = timedelta(hours=1)


async def _orphan_objects(apply: bool) -> None:
    """Omborda bor, lekin DB'da YO'Q fayllar.

    MUAMMO: hujjat qatori o'chganda (retention, talaba o'chirilishi,
    sinov ma'lumotlarini tozalash) fayl MinIO'da QOLIB KETADI. Tekshiruvda
    topildi: DB'da 2 ta qator, omborda 22 ta fayl.

    Bu saqlash muddati siyosatining teshigi: "ma'lumot o'chirildi" deb
    aytilgan talabaning CV'si omborda turaverardi.

    YO'NALISH BIR TOMONLAMA: faqat omborda bor, DB'da yo'q fayllar
    o'chiriladi. Teskarisi (DB'da bor, omborda yo'q) — BOSHQA muammo va
    u yerda o'chirish EMAS, ogohlantirish kerak, chunki qator zaxiradan
    noto'g'ri tiklanganini bildirishi mumkin.
    """
    from app.core import storage
    from app.models.document import StudentDocument
    from app.models.knowledge import KnowledgeDocument
    from sqlalchemy import select

    print("obyektlar ombori       yetim fayllar (DB'da qatori yo'q)")
    try:
        keys = set(storage.iter_object_keys())
    except Exception as exc:  # noqa: BLE001 — ombor yo'q bo'lishi mumkin
        print(f"{'':24} OMBOR O'QILMADI: {exc}")
        return

    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(StudentDocument.file_path))).scalars()
        known = {storage.object_key(p) for p in rows}
        # Bilim bazasi fayllari ham shu omborda (qaror LE) — ular yetim EMAS.
        kb = (await db.execute(select(KnowledgeDocument.file_key)
                               .where(KnowledgeDocument.file_key.is_not(None)))).scalars()
        known |= {storage.object_key(p) for p in kb}

    orphans = sorted(keys - known)
    missing = len(known - keys)
    print(f"{'':24} omborda {len(keys)}, DB'da {len(known)}, yetim {len(orphans)}")
    if missing:
        # O'CHIRMAYMIZ va OGOHLANTIRAMIZ: bu zaxiradan noto'g'ri tiklash
        # belgisi bo'lishi mumkin (faqat DB tiklangan, obyektlar emas).
        print(f"{'':24} DIQQAT: {missing} ta qator uchun FAYL YO'Q")
    if not orphans:
        return
    if not apply:
        print(f"{'':24} QURUQ ISH — o'chirilmadi (--apply bering)")
        for k in orphans[:5]:
            print(f"{'':24}   {k}")
        if len(orphans) > 5:
            print(f"{'':24}   ... yana {len(orphans) - 5} ta")
        return
    try:
        young = storage.young_object_keys(MIN_ORPHAN_AGE)
    except Exception as exc:  # noqa: BLE001
        # YOPIQ holatda yiqiladi: yoshi noma'lum bo'lsa hech narsa
        # o'chirilmaydi — yuklanayotgan faylni o'chirib yuborishdan ko'ra
        # keyingi ishga qoldirgan yaxshi.
        print(f"{'':24} TO'XTATILDI: fayl yoshi aniqlanmadi ({exc}) — hech narsa o'chirilmadi")
        return
    skipped = [k for k in orphans if k in young]
    for k in orphans:
        if k not in young:
            storage.remove_document(k)
    print(f"{'':24} O'CHIRILDI: {len(orphans) - len(skipped)} fayl")
    if skipped:
        print(f"{'':24} O'TKAZILDI: {len(skipped)} ta yangi fayl (yuklash davom etayotgan bo'lishi mumkin)")


async def main(args: argparse.Namespace) -> None:
    did = False
    if args.outbox_days is not None:
        await _run(*_OUTBOX, args.outbox_days, args.apply)
        did = True
    if args.access_logs_days is not None:
        await _run(*_ACCESS, args.access_logs_days, args.apply)
        did = True
    if args.audit_days is not None:
        await _run(*_AUDIT, args.audit_days, args.apply)
        did = True
    if args.ai_cache_days is not None:
        await _run(*_AI_CACHE, args.ai_cache_days, args.apply)
        did = True
    if args.orphan_objects:
        await _orphan_objects(args.apply)
        did = True

    if not did:
        print("Hech qanday jadval ko'rsatilmadi. --help ga qarang.")

    # `status_events` HAR DOIM aytiladi: operator uni tozalash kerak deb
    # o'ylab qolmasin.
    print()
    print("status_events          TOZALANMAYDI (ataylab)")
    print("                       Konversiya hisoboti KOGORTANI aynan shu")
    print("                       jadvaldan hisoblaydi (joriy holatdan emas).")
    print("                       Eski qatorlarni o'chirish TARIXIY")
    print("                       hisobotlarni JIMGINA o'zgartirardi —")
    print("                       o'tgan yil ko'rsatkichi bugun boshqa")
    print("                       chiqardi va buni hech narsa aytmasdi.")
    await engine.dispose()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--outbox-days", type=int, default=None)
    p.add_argument("--access-logs-days", type=int, default=None)
    p.add_argument(
        "--ai-cache-days",
        type=int,
        default=None,
        help="AI baholari keshi (o'chirilsa faqat qayta hisoblanadi)",
    )
    p.add_argument(
        "--orphan-objects",
        action="store_true",
        help="omborda bor, lekin DB'da qatori yo'q fayllarni o'chirish",
    )
    p.add_argument(
        "--audit-days",
        type=int,
        default=None,
        help="MAJBURIY ko'rsatiladi — standart qiymat ataylab yo'q",
    )
    p.add_argument(
        "--apply", action="store_true", help="haqiqatan o'chirish (standart: quruq ish)"
    )
    ns = p.parse_args()
    for name in ("outbox_days", "access_logs_days", "audit_days", "ai_cache_days"):
        v = getattr(ns, name)
        if v is not None and v < 1:
            print(f"{name}: kun soni 1 dan kichik bo'lmasligi kerak", file=sys.stderr)
            raise SystemExit(2)
    asyncio.run(main(ns))
