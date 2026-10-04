"""Talabalar reestri — import, izlash va ro'yxatdan o'tishdagi tekshiruv (0016).

    docker compose run --rm api pytest -q tests/test_m32.py

Reestr TO'SIQ EMAS: topilmagan talaba ham ro'yxatdan o'tadi, lekin
tasdiqlanmaydi va "shaxsan kelib tasdiqlang" xabarini oladi. Shu yerdagi
testlar ayni shu ikkilikni qo'riqlaydi — to'siqqa aylanib ketmasin, va
jimgina tasdiqlab ham yubormasin.
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from sqlalchemy import select, text  # noqa: E402

from _helpers import program_id  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import EmploymentStatus, UserLanguage  # noqa: E402
from app.models.event import NotificationOutbox  # noqa: E402
from app.models.registry import StudentRegistryEntry  # noqa: E402
from app.models.user import User  # noqa: E402
from app.schemas.student import StudentOnboarding  # noqa: E402
from app.services import outbox_service, registry_service, student_service  # noqa: E402

_SHEET = "test_m32"


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core.database import engine

    await engine.dispose()


async def _purge(tag: str) -> None:
    """Shu test yaratgan qatorlarni tozalaydi.

    Reestr qatorlari `source_sheet` bo'yicha topiladi: haqiqiy import bilan
    bir jadvalda yashaydi va uni buzmasligi kerak.
    """
    async with AsyncSessionLocal() as db:
        for q in (
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM"
            " students WHERE user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u))",
            "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE"
            " corporate_email LIKE :u)",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN (SELECT id FROM users WHERE corporate_email LIKE :u)",
            "DELETE FROM users WHERE corporate_email LIKE :u",
        ):
            await db.execute(text(q), {"u": f"%{tag}@turin.uz"})
        await db.execute(
            text("DELETE FROM student_registry WHERE source_sheet = :s"), {"s": _SHEET}
        )
        await db.commit()


def _entry(sid: str, name: str, **kw) -> StudentRegistryEntry:
    return StudentRegistryEntry(
        student_id_number=registry_service.normalize_id(sid),
        full_name=name,
        source_sheet=_SHEET,
        source_file="test_m32.xlsx",
        import_batch=uuid.uuid4(),
        **kw,
    )


async def _onboard(db, tag: str, sid: str):
    user = User(corporate_email=f"m32.{tag}@turin.uz", email_verified=True)
    db.add(user)
    await db.flush()
    student = await student_service.onboard(
        db, user,
        StudentOnboarding(
            # Ism reestr qatoriga MOS (0022: tasdiq ID + ism + sana).
            student_id_number=sid, first_name="Test", last_name="Talabov",
            program_id=await program_id(db), current_gpa=3.0,
            graduation_year=2028, employment_status=EmploymentStatus.SEEKING,
        ),
    )
    return user, student


# ── Izlash: uchta natija ────────────────────────────────────────────────────

async def test_lookup_ignores_case_and_punctuation_in_the_id() -> None:
    """`ba16008`, `BA-16008` va `BA16008` — BITTA talaba.

    Manba fayl aynan shunday: bir varaqda ID kichik harfda, boshqasida
    katta. Normallashtirish bo'lmasa reestr to'la, lekin hech kimga mos
    kelmaydigan bo'lib qolardi.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            db.add(_entry(f"XX{tag[:4]}999", "TESTOV TEST"))
            await db.commit()
        async with AsyncSessionLocal() as db:
            for written in (f"xx{tag[:4]}999", f"XX-{tag[:4]}-999", f" XX{tag[:4]}999 "):
                m = await registry_service.lookup(db, written)
                assert m.verified, f"{written!r} topilmadi"
    finally:
        await _purge(tag)


async def test_one_id_on_two_people_is_ambiguous_not_a_match() -> None:
    """Bitta ID ikki xil odamda — TASDIQLANMAYDI.

    Manba faylda haqiqatan uchradi (`U13045`). Birinchi topilganini olib
    qo'ysak, reestr yolg'on gapirardi: talaba boshqa odamning qatori bilan
    tasdiqlangan bo'lardi.
    """
    tag = uuid.uuid4().hex[:8]
    sid = f"XY{tag[:4]}111"
    try:
        async with AsyncSessionLocal() as db:
            db.add(_entry(sid, "BIRINCHI ODAM"))
            db.add(_entry(sid, "IKKINCHI ODAM"))
            await db.commit()
        async with AsyncSessionLocal() as db:
            m = await registry_service.lookup(db, sid)
            assert m.ambiguous and not m.verified
            assert m.entry is None, "noaniq holatda qator QAYTARILMASLIGI kerak"
    finally:
        await _purge(tag)


async def test_inactive_rows_are_invisible_to_lookup() -> None:
    """Nofaol qator tasdiqlamaydi, lekin JADVALDA qoladi ("nega yo'q?" javobi)."""
    tag = uuid.uuid4().hex[:8]
    sid = f"XZ{tag[:4]}222"
    try:
        async with AsyncSessionLocal() as db:
            db.add(_entry(sid, "CHETLATILGAN TALABA", is_active=False))
            await db.commit()
        async with AsyncSessionLocal() as db:
            m = await registry_service.lookup(db, sid)
            assert not m.verified and not m.ambiguous
            rows = (
                await db.execute(
                    select(StudentRegistryEntry).where(
                        StudentRegistryEntry.student_id_number
                        == registry_service.normalize_id(sid)
                    )
                )
            ).scalars().all()
            assert len(rows) == 1, "nofaol qator O'CHIRILGAN"
    finally:
        await _purge(tag)


# ── Ro'yxatdan o'tish ───────────────────────────────────────────────────────

async def test_registered_student_found_in_the_registry_is_marked_verified() -> None:
    """Reestrda bor talaba TASDIQLANADI va unga ogohlantirish KETMAYDI."""
    tag = uuid.uuid4().hex[:8]
    sid = f"YA{tag[:4]}333"
    try:
        async with AsyncSessionLocal() as db:
            db.add(_entry(sid, "TALABOV TEST VALI O'G'LI", course_year=3, group_name="IT1-23"))
            await db.commit()
        async with AsyncSessionLocal() as db:
            user, student = await _onboard(db, tag, sid)
            await db.commit()
            assert student.registry_matched_at is not None, "tasdiqlanmadi"
            assert student.registry_entry_id is not None
            # Kurs talaba aytmagan bo'lsa REESTRDAN to'ldiriladi.
            assert student.course_year == 3
            n = (
                await db.execute(
                    select(NotificationOutbox).where(
                        NotificationOutbox.recipient_user_id == user.id,
                        NotificationOutbox.template_key == "notify.registry_unverified",
                    )
                )
            ).scalars().all()
            assert not n, "tasdiqlangan talabaga ogohlantirish ketdi"
    finally:
        await _purge(tag)


async def test_unknown_student_still_registers_and_is_told_where_to_come() -> None:
    """Reestrda YO'Q talaba ham ro'yxatdan o'tadi — lekin xabar oladi.

    Bu testning maqsadi TO'SIQ paydo bo'lishini oldini olish: manba fayl
    to'liq emas (ismsiz qatorlar, alohida varaqdagi yangi qabul), shuning
    uchun "topilmadi" degani "talaba emas" degani EMAS.
    """
    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            # Reestrda BOSHQA talaba bor — ya'ni ro'yxat yuklangan. Bu shart:
            # bo'sh reestrda xabar ATAYLAB ketmaydi (solishtiradigan narsa
            # yo'q), va busiz test bazadagi holatga qarab goh o'tib, goh
            # yiqilardi.
            db.add(_entry(f"YZ{tag[:4]}000", "BOSHQA TALABA"))
            user, student = await _onboard(db, tag, f"YB{tag[:4]}444")
            await db.commit()
            assert student.id is not None, "profil yaratilmadi — to'siqqa aylangan"
            assert student.registry_matched_at is None
            row = (
                await db.execute(
                    select(NotificationOutbox).where(
                        NotificationOutbox.recipient_user_id == user.id,
                        NotificationOutbox.template_key == "notify.registry_unverified",
                    )
                )
            ).scalar_one()
            assert row.payload["office"] == settings.REGISTRY_VERIFY_OFFICE
            # Xabar UCH TILDA ham o'qiladigan bo'lishi kerak: render
            # muvaffaqiyatsiz bo'lsa worker uni FAILED qilib tashlaydi va
            # talaba nima qilishini bilmasdi.
            for lang in UserLanguage:
                textual = outbox_service.render(row.template_key, lang, row.payload)
                assert textual, f"{lang.value} tilida shablon yo'q"
                assert settings.REGISTRY_VERIFY_OFFICE in textual
    finally:
        await _purge(tag)


async def test_ambiguous_registry_does_not_quietly_verify_the_student() -> None:
    """Bir nechta mos qator bo'lsa — tasdiqlanmaydi va xabar ketadi."""
    tag = uuid.uuid4().hex[:8]
    sid = f"YC{tag[:4]}555"
    try:
        async with AsyncSessionLocal() as db:
            db.add(_entry(sid, "BIRINCHI"))
            db.add(_entry(sid, "IKKINCHI"))
            await db.commit()
        async with AsyncSessionLocal() as db:
            user, student = await _onboard(db, tag, sid)
            await db.commit()
            assert student.registry_matched_at is None
            assert (
                await db.execute(
                    select(NotificationOutbox).where(
                        NotificationOutbox.recipient_user_id == user.id,
                        NotificationOutbox.template_key == "notify.registry_unverified",
                    )
                )
            ).scalar_one() is not None
    finally:
        await _purge(tag)


# ── Import: ustunlarni topish va takrorlar ──────────────────────────────────

def _workbook(tmp_path: Path) -> Path:
    """Manba faylning QIYIN joylarini takrorlaydigan sinov fayli.

    Bu shakl o'ylab topilmagan — dekanat faylidan olingan:
      1-varaq  sarlavha `'F'` (ma'nosiz), familiya/ism/to'liq ism UCHTA
               alohida ustunda, jins ustuni bor;
      2-varaq  guruh/kurs YO'Q, lekin pasport, telefon va yo'nalish BOR —
               pasport ham "ikki so'z" bo'lib, ism ustuniga o'xshaydi.
    """
    import openpyxl

    def sfx(n: int) -> str:
        return chr(ord("A") + n)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "asosiy"
    ws.append(["F", None, None, None, None, None, None, None, None])
    for i, tail in enumerate("ABCDEFGHIJKL", start=1):
        # Oxirgi ustun — tug'ilgan sana (asosiy varaqdagidek Excel sanasi).
        ws.append([i, f"U1{i:04d}", f"IT1-2{i % 4}", 3, "M",
                   f"FAMILIYA{tail}", f"ISM{tail}", f"FAMILIYA{tail} ISM{tail} OTASI{tail}",
                   datetime(2003, 1, i)])

    ws2 = wb.create_sheet("qabul")
    ws2.append(["№", "Talaba ID", "To'liq ismi", "Telefon", "Passport Id", "Yo'nalish"])
    for i in range(1, 7):
        ws2.append([i, f"ADN2{i:04d}", f"Yangi{sfx(i)} Talaba{sfx(i)} O'g'li",
                    f"9{i}1234567", f"AD 77444{i}",
                    "Arxitektura va dizayn" if i % 2 else "Aviatsiya muhandisligi"])

    path = tmp_path / "sinov.xlsx"
    wb.save(path)
    return path


def test_columns_are_found_by_content_not_by_header(tmp_path) -> None:
    """Sarlavhasiz, tartibsiz varaqda ham to'g'ri ustun tanlanadi.

    Ayniqsa TO'LIQ ism: familiya va ism alohida ustunlarda turganda ulardan
    birini olib qo'ysak, reestrda yarim ism qolardi.
    """
    from scripts.import_registry import read_workbook

    entries, report = read_workbook(_workbook(tmp_path))

    main = report["asosiy"]["cols"]
    assert (main["id"], main["name"], main["group"], main["year"]) == (1, 7, 2, 3)

    intake = report["qabul"]["cols"]
    assert intake["name"] == 2, "pasport yoki yo'nalish ism deb olindi"
    assert intake["program"] == 5, "yo'nalish topilmadi"
    assert intake["group"] is None and intake["year"] is None

    first = entries[0]
    assert first["full_name"] == "FAMILIYAA ISMA OTASIA"
    assert first["course_year"] == 3


def test_small_sheet_header_does_not_hide_course_and_birth_columns(tmp_path) -> None:
    """Kichik varaqda SARLAVHA qatori ustunni yashirmasin (E2E sinovi, 2026-09-30).

    Uch talaba + sarlavha: sarlavha ulushga qo'shilsa kurs 3/4 = 0.75 < 0.9,
    tug'ilgan sana 3/4 = 0.75 < 0.8 — ikkalasi ham topilmasdi va talabalar
    sana bo'yicha tasdiqlanmay qolardi. Haqiqiy faylda olti qatorli
    varaqlar bor ("Tiklash").
    """
    import datetime

    import openpyxl

    from scripts.import_registry import read_workbook

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Tiklash"
    ws.append(["№", "ID", "F.I.Sh", "Tug'ilgan sana", "Guruh", "Kurs"])
    ws.append([1, "SE22017", "TURSUNOV DILSHOD BAXTIYOROVICH", datetime.date(2004, 3, 14), "SE1-22", 4])
    ws.append([2, "ME23041", "KARIMOVA NILUFAR RUSTAMOVNA", datetime.date(2005, 7, 2), "ME2-23", 3])
    ws.append([3, "U24088", "ISMOILOV JASUR ODILOVICH", datetime.date(2006, 1, 20), "IT1-24", 2])
    path = tmp_path / "kichik.xlsx"
    wb.save(path)

    entries, report = read_workbook(path)

    cols = report["Tiklash"]["cols"]
    assert (cols["id"], cols["name"], cols["birth"], cols["group"], cols["year"]) == (1, 2, 3, 4, 5)
    assert [e["course_year"] for e in entries] == [4, 3, 2]
    assert entries[0]["birth_date"] == datetime.date(2004, 3, 14)


def test_import_row_carries_no_personal_identifiers(tmp_path) -> None:
    """Pasport va telefon IMPORT QILINMAYDI (reja §13).

    Tug'ilgan sana 0022 dan beri OLINADI — egasi tasdiqni ID + ism + sana
    bo'yicha talab qildi; sana aynan shu savolga kerak, boshqasiga emas.

    Faylda ular bor va ustun topish mantiqi ularni KO'RADI — shuning uchun
    tekshiruv kerak: reestr qatorining maydonlari ANIQ sanab berilgan
    to'plamdan chiqmasligi kerak.
    """
    from scripts.import_registry import read_workbook

    entries, _ = read_workbook(_workbook(tmp_path))
    allowed = {
        "student_id_number", "full_name", "group_name",
        "course_year", "program_hint", "source_sheet", "birth_date",
    }
    assert entries and all(set(e) == allowed for e in entries)
    main = [e for e in entries if e["source_sheet"] == "asosiy"]
    assert main and all(e["birth_date"] for e in main), "sana ustuni topilmadi"
    assert all(e["birth_date"] is None for e in entries if e["source_sheet"] == "qabul")
    blob = " ".join(str(v) for e in entries for v in e.values())
    assert "77444" not in blob and "1234567" not in blob


def test_same_id_on_two_sheets_collapses_but_two_people_do_not(tmp_path) -> None:
    """Varaqlar orasidagi takror BIRLASHADI, varaq ichidagi takror QOLADI.

    Sabab: kichik varaqlar (qarzdorlar, tiklanayotganlar) asosiy ro'yxatdan
    olingan kesmalar va ularda xato ko'p — bitta ID bir varaqda `Murodov`,
    boshqasida `Xojimurodov` bo'lib chiqdi. Ismni solishtirib bo'lmaydi:
    ayni talaba turli varaqlarda kirill va lotin yozuvida yozilgan.

    Varaq ICHIDAGI takror esa haqiqatan ikki xil odam (`U13045`) — u
    saqlanadi va izlash "noaniq" javobini beradi.
    """
    from scripts.import_registry import dedupe

    report = {"katta": {"rows": 100}, "kichik": {"rows": 5}}
    entries = [
        {"student_id_number": "U1", "full_name": "LOTIN YOZUVI", "source_sheet": "katta"},
        {"student_id_number": "U1", "full_name": "КИРИЛЛ ЁЗУВИ", "source_sheet": "kichik"},
        {"student_id_number": "U2", "full_name": "BIRINCHI ODAM", "source_sheet": "katta"},
        {"student_id_number": "U2", "full_name": "IKKINCHI ODAM", "source_sheet": "katta"},
    ]
    kept, dups = dedupe(entries, report)

    u1 = [e for e in kept if e["student_id_number"] == "U1"]
    assert len(u1) == 1 and u1[0]["source_sheet"] == "katta", "katta varaq ustun emas"
    assert len([e for e in kept if e["student_id_number"] == "U2"]) == 2
    assert dups == ["U2"]


async def test_backfill_verifies_students_who_registered_before_the_registry(tmp_path) -> None:
    """Reestrdan OLDIN kirgan talaba ham tasdiqlanadi, noaniqlar TEGILMAYDI.

    `onboard()` dagi tekshiruv faqat yangi talabaga ishlaydi. Bu SQL bo'lmasa
    pilotda allaqachon ro'yxatdan o'tganlar abadiy "tasdiqlanmagan" bo'lib
    qolardi.
    """
    from scripts.import_registry import _backfill

    tag = uuid.uuid4().hex[:8]
    ok_id, dup_id = f"YD{tag[:4]}666", f"YE{tag[:4]}777"
    try:
        async with AsyncSessionLocal() as db:
            _, s_ok = await _onboard(db, f"ok.{tag}", ok_id)
            _, s_dup = await _onboard(db, f"dup.{tag}", dup_id)
            await db.commit()
            ok_pk, dup_pk = s_ok.id, s_dup.id

        async with AsyncSessionLocal() as db:
            db.add(_entry(ok_id, "TALABOV TEST"))
            db.add(_entry(dup_id, "BIRINCHI"))
            db.add(_entry(dup_id, "IKKINCHI"))
            await db.commit()

        async with AsyncSessionLocal() as db:
            assert await _backfill(db) == 1
            await db.commit()

        async with AsyncSessionLocal() as db:
            from app.models.student import Student

            assert (await db.get(Student, ok_pk)).registry_matched_at is not None
            assert (await db.get(Student, dup_pk)).registry_matched_at is None
    finally:
        await _purge(f"ok.{tag}")
        await _purge(f"dup.{tag}")
        await _purge(tag)


async def test_import_tells_students_who_were_registered_before_the_list_arrived() -> None:
    """Import tasdiqlanmagan talabalarga xabar QO'YADI va takrorlamaydi.

    Kerak, chunki reestr bo'sh bo'lganda ro'yxatdan o'tgan talabaga hech
    narsa aytilmaydi (o'sha paytda solishtiradigan narsa yo'q). Import
    bo'lgach u to'satdan ariza bera olmay qoladi va SABABINI bilmasdi —
    bu aynan pilotdagi birinchi import holati.
    """
    from scripts.import_registry import _NOTIFY_UNMATCHED

    tag = uuid.uuid4().hex[:8]
    try:
        async with AsyncSessionLocal() as db:
            user, student = await _onboard(db, tag, f"YF{tag[:4]}888")
            await db.commit()
            assert student.registry_matched_at is None

        # "Reestr BO'SH paytda ro'yxatdan o'tgan" holatini takrorlaymiz:
        # o'shanda `onboard()` xabar qo'ymaydi (solishtiradigan narsa yo'q).
        async with AsyncSessionLocal() as db:
            await db.execute(
                text(
                    "DELETE FROM notification_outbox WHERE recipient_user_id = :u"
                    " AND template_key = 'notify.registry_unverified'"
                ),
                {"u": user.id},
            )
            await db.commit()

        async with AsyncSessionLocal() as db:
            await db.execute(
                _NOTIFY_UNMATCHED, {"office": settings.REGISTRY_VERIFY_OFFICE}
            )
            await db.commit()

        async with AsyncSessionLocal() as db:
            rows = (
                await db.execute(
                    select(NotificationOutbox).where(
                        NotificationOutbox.recipient_user_id == user.id,
                        NotificationOutbox.template_key == "notify.registry_unverified",
                    )
                )
            ).scalars().all()
            assert len(rows) == 1, "import xabar qo'ymadi"
            assert rows[0].payload["office"] == settings.REGISTRY_VERIFY_OFFICE

            # Ikkinchi import TAKRORLAMAYDI (`dedup_key`).
            again = (
                await db.execute(
                    _NOTIFY_UNMATCHED, {"office": settings.REGISTRY_VERIFY_OFFICE}
                )
            ).rowcount
            await db.commit()
            assert again == 0, "takroriy import ikkinchi xabar yozdi"
    finally:
        await _purge(tag)


async def test_id_alone_does_not_verify_name_and_birth_date_must_match() -> None:
    """ID sir emas (0022): begona ID bilan kirgan odam tasdiqlanmaydi.

    Egasi qarori — tasdiq ID + ism-familiya + tug'ilgan sana bo'yicha.
    Reestrda sana bo'lmasa (asosiy varaqdan boshqasi) ID + ism yetadi.
    """
    from datetime import date

    tag = uuid.uuid4().hex[:8]
    sid, sid2 = f"YF{tag[:4]}111", f"YG{tag[:4]}222"
    try:
        async with AsyncSessionLocal() as db:
            db.add(_entry(sid, "KARIMOV AZIZ", birth_date=date(2004, 3, 15)))
            db.add(_entry(sid2, "KARIMOV AZIZ"))
            await db.commit()
        async with AsyncSessionLocal() as db:
            ok = await registry_service.lookup(
                db, sid, first_name="Aziz", last_name="Karimov", birth_date=date(2004, 3, 15)
            )
            assert ok.verified and ok.reason == "ok"
            name = await registry_service.lookup(db, sid, first_name="Ali", last_name="Valiyev")
            assert not name.verified and name.reason == "name_mismatch"
            born = await registry_service.lookup(
                db, sid, first_name="Aziz", last_name="Karimov", birth_date=date(2004, 3, 16)
            )
            assert not born.verified and born.reason == "birth_date_mismatch"
            # Sanasiz SO'ROV (web ro'yxat) sanali qatorni TASDIQLAMAYDI — ilgari
            # sana umuman tekshirilmay, ID + ism yetib qolardi (E2E, 2026-09-30).
            no_given = await registry_service.lookup(
                db, sid, first_name="Aziz", last_name="Karimov"
            )
            assert not no_given.verified and no_given.reason == "birth_date_mismatch"
            # Sanasiz reestr qatori — ID + ism yetadi.
            no_date = await registry_service.lookup(
                db, sid2, first_name="Aziz", last_name="Karimov", birth_date=date(2001, 1, 1)
            )
            assert no_date.verified
    finally:
        await _purge(tag)
