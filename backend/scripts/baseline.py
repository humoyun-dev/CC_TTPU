"""Pilot ko'rsatkichlarining SURATI — olish, saqlash va solishtirish.

    docker compose exec -T api python scripts/baseline.py                  # ko'rsatish
    docker compose exec -T api python scripts/baseline.py --save boshlangich.json
    docker compose exec -T api python scripts/baseline.py --compare boshlangich.json

NEGA KERAK: reja "boshlang'ich ko'lchovni o'lchash"ni va keyin "pilot
boshlanishi bilan TAQQOSLASH"ni talab qiladi. Taqqoslash adolatli
bo'lishi uchun ikkala o'lchov BITTA usul bilan olinishi shart — shuning
uchun bu skript hisobot funksiyasining O'ZINI chaqiradi, raqamlarni
qayta hisoblamaydi.

Suratni pilot BOSHLANISHIDAN OLDIN oling: keyin olingan "boshlang'ich"
allaqachon o'zgargan jarayonni o'lchaydi va yaxshilanishni ko'rsatmaydi.

6-bosqichdan: surat BAZADA ham saqlanadi va panelda maqsadlar bilan
taqqoslanadi (Hisobotlar -> Pilot bahosi; `POST /admin/reports/pilot/snapshots`).
Bu skript fayl bilan ishlash uchun qoladi (masalan boshqa serverga ko'chirish).
"""
from __future__ import annotations

import asyncio
import json
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _fmt(value) -> str:
    return "—" if value is None else str(value)


def _show(snap: dict) -> None:
    m = snap["metrics"]
    s, f, c = m["saralash_vaqti"], m["korxona_fikri"], m["rozilik_yaxlitligi"]
    print(f"\nSurat: {snap['taken_at']}  oraliq: {m['oraliq']['dan'] or '—'} .. {m['oraliq']['gacha'] or '—'}")
    print("\n1. Dastlabki saralash vaqti")
    print(f"   mediana: {_fmt(s['mediana_soat'])} soat   p90: {_fmt(s['p90_soat'])} soat")
    print(f"   o'lchangan: {s['o_lchangan']}/{s['vakansiyalar']}   noma'lum: {s['noma_lum']}")
    print("\n2. Korxona fikri qayd etilgan nomzodlar")
    print(f"   {f['fikr_bor']}/{f['taqdim_etilgan']} = {_fmt(f['foiz'])}%")
    print(f"   bosqich o'zgargan: {f['bosqich_o_zgargan']}   qiziqish bosilgan: {f['qiziqish_bosilgan']}")
    print("\n3. Rozilik yaxlitligi")
    print(f"   muvaffaqiyatli ochilish: {c['muvaffaqiyatli_ochilish']}")
    print(f"   ROZILIKSIZ ochilish: {c['roziliksiz_ochilish']}  (maqsad: 0)")
    print(f"   rad etilgan urinishlar: {c['rad_etilgan'] or '—'}")
    stages = m["voronka"]["stages"]
    print("\n4. Voronka")
    for st in stages:
        print(f"   {st['stage']:<12} {st['count']:>5}  {_fmt(st['pct_of_invited'])}%")


def _compare(old: dict, new: dict) -> None:
    print("\n── TAQQOSLASH ──────────────────────────────────────────────")
    print(f"boshlang'ich: {old['taken_at']}")
    print(f"joriy:        {new['taken_at']}")

    o, n = old["metrics"]["saralash_vaqti"], new["metrics"]["saralash_vaqti"]
    if o["mediana_soat"] and n["mediana_soat"] is not None:
        delta = (n["mediana_soat"] - o["mediana_soat"]) / o["mediana_soat"] * 100
        # Maqsad: kamida 30% QISQARISH.
        mark = "MAQSADGA YETDI" if delta <= -30 else "maqsadga yetmadi"
        print(f"\nSaralash vaqti: {o['mediana_soat']} -> {n['mediana_soat']} soat "
              f"({delta:+.1f}%)  {mark}")
    else:
        print("\nSaralash vaqti: taqqoslash uchun ma'lumot YETARLI EMAS "
              "(boshlang'ich o'lchovda saralangan vakansiya yo'q)")

    o, n = old["metrics"]["korxona_fikri"], new["metrics"]["korxona_fikri"]
    if o["foiz"] is not None and n["foiz"] is not None:
        mark = "MAQSADGA YETDI" if n["foiz"] >= 80 else "maqsadga yetmadi"
        print(f"Korxona fikri:  {o['foiz']}% -> {n['foiz']}%  (maqsad >=80%)  {mark}")
    else:
        print("Korxona fikri:  taqqoslash uchun ma'lumot yetarli emas")

    n_c = new["metrics"]["rozilik_yaxlitligi"]["roziliksiz_ochilish"]
    print(f"Roziliksiz ochilish: {n_c}  (maqsad: 0)  "
          f"{'MAQSADGA YETDI' if n_c == 0 else 'BUZILGAN'}")


async def main() -> None:
    from app.core.database import AsyncSessionLocal
    from app.services import report_service

    args = sys.argv[1:]
    date_from = date_to = None
    if "--from" in args:
        date_from = date.fromisoformat(args[args.index("--from") + 1])
    if "--to" in args:
        date_to = date.fromisoformat(args[args.index("--to") + 1])

    async with AsyncSessionLocal() as db:
        metrics = await report_service.pilot_report(db, date_from=date_from, date_to=date_to)
    snap = {"taken_at": datetime.now().isoformat(timespec="seconds"), "metrics": metrics}
    _show(snap)

    if "--save" in args:
        path = Path(args[args.index("--save") + 1])
        path.write_text(json.dumps(snap, ensure_ascii=False, indent=2))
        print(f"\nsaqlandi: {path}")
    if "--compare" in args:
        old = json.loads(Path(args[args.index("--compare") + 1]).read_text())
        _compare(old, snap)


if __name__ == "__main__":
    asyncio.run(main())
