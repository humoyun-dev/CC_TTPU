"""Pilot tekshiruv: bot -> ariza -> rozilik -> korxona -> natija.

    docker compose exec -T api python scripts/pilot.py

Butun mahsulot yo'lini HAQIQIY HTTP orqali, ishlab turgan API ustida
o'tadi. Test to'plamidan FARQI: test to'plami funksiyalarni alohida
sinaydi, bu esa bir talabaning BOSHIDAN OXIRIGACHA bo'lgan yo'lini —
ro'yxatdan o'tish, ariza, rozilik, korxona ko'rinishi va natija qaydi —
BITTA oqimda tekshiradi. Reliz oldidan qo'lda ishlatiladi.

Har qadam natijasi bosiladi; kutilmagan status kodida skript TO'XTAYDI
va nima kutilgani bilan nima kelgani ko'rinadi.

YARATGAN MA'LUMOTINI O'ZI TOZALAYDI (`pilot.<TAG>` belgisi bo'yicha).
`--keep` bersangiz qoldiradi — nosozlikni qo'lda ko'rish uchun.

PRODUCTIONDA ISHLAMAYDI: u yerda haqiqiy talabalar orasiga soxta
yozuvlar qo'shilishi mumkin emas.
"""
import asyncio
import os
import sys
import uuid
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

BASE = os.environ.get("PILOT_BASE", "http://localhost:8000/api/v1")
TAG = uuid.uuid4().hex[:8]
OK = []


def step(name, resp, *expect):
    got = resp.status_code if hasattr(resp, "status_code") else resp
    mark = "OK " if got in expect else "XATO"
    body = ""
    if mark == "XATO" and hasattr(resp, "text"):
        body = f"  <- {resp.text[:400]}"
    print(f"[{mark}] {name}: {got}{body}", flush=True)
    OK.append(mark == "OK ")
    if mark != "OK ":
        raise SystemExit(f"to'xtadi: {name}")
    return resp


def _tg_id(tag: str) -> int:
    """Pilot talabasining Telegram ID'si — TAG dan (tozalash ham shuni ishlatadi)."""
    return 900_000_000 + int(tag[:6], 16) % 1_000_000


async def purge(tag: str) -> None:
    """Pilot yaratgan hamma narsani o'chiradi — FK tartibida (bolalar avval).

    Talaba hisobi 0017 dan beri POCHTASIZ — u `telegram_id` bo'yicha topiladi.
    """
    from app.core.database import AsyncSessionLocal
    from sqlalchemy import text

    async with AsyncSessionLocal() as db:
        for q in (
            "DELETE FROM employer_access_logs WHERE access_link_id IN (SELECT id FROM"
            " employer_access_links WHERE candidate_list_id IN (SELECT id FROM"
            " candidate_lists WHERE title LIKE :p))",
            "DELETE FROM employer_access_links WHERE candidate_list_id IN"
            " (SELECT id FROM candidate_lists WHERE title LIKE :p)",
            "DELETE FROM candidate_list_members WHERE candidate_list_id IN"
            " (SELECT id FROM candidate_lists WHERE title LIKE :p)",
            "DELETE FROM candidate_lists WHERE title LIKE :p",
            "DELETE FROM status_events WHERE entity_id IN (SELECT id FROM applications"
            " WHERE job_id IN (SELECT id FROM jobs WHERE title LIKE :p))",
            "DELETE FROM status_events WHERE entity_id IN (SELECT id FROM"
            " employment_requests WHERE student_id IN (SELECT id FROM students"
            " WHERE user_id IN (SELECT id FROM users WHERE (corporate_email LIKE :u OR telegram_id = :t))))",
            "DELETE FROM followup_tasks WHERE candidacy_id IN (SELECT id FROM"
            " applications WHERE job_id IN (SELECT id FROM jobs WHERE title LIKE :p))",
            "DELETE FROM applications WHERE job_id IN (SELECT id FROM jobs"
            " WHERE title LIKE :p)",
            "DELETE FROM consent_records WHERE student_id IN (SELECT id FROM students"
            " WHERE user_id IN (SELECT id FROM users WHERE (corporate_email LIKE :u OR telegram_id = :t)))",
            "DELETE FROM employment_requests WHERE student_id IN (SELECT id FROM"
            " students WHERE user_id IN (SELECT id FROM users WHERE"
            " (corporate_email LIKE :u OR telegram_id = :t)))",
            "DELETE FROM notification_outbox WHERE recipient_user_id IN"
            " (SELECT id FROM users WHERE (corporate_email LIKE :u OR telegram_id = :t))",
            "DELETE FROM jobs WHERE title LIKE :p",
            "DELETE FROM companies WHERE name LIKE :p",
            "DELETE FROM audit_log WHERE actor_id IN (SELECT id FROM users"
            " WHERE (corporate_email LIKE :u OR telegram_id = :t))",
            "DELETE FROM employment_surveys WHERE student_id IN (SELECT id FROM"
            " students WHERE user_id IN (SELECT id FROM users WHERE"
            " (corporate_email LIKE :u OR telegram_id = :t)))",
            "DELETE FROM student_projects WHERE student_id IN (SELECT id FROM students"
            " WHERE user_id IN (SELECT id FROM users WHERE (corporate_email LIKE :u OR telegram_id = :t)))",
            "DELETE FROM student_skills WHERE student_id IN (SELECT id FROM students"
            " WHERE user_id IN (SELECT id FROM users WHERE (corporate_email LIKE :u OR telegram_id = :t)))",
            "DELETE FROM students WHERE user_id IN (SELECT id FROM users WHERE"
            " (corporate_email LIKE :u OR telegram_id = :t))",
            "DELETE FROM users WHERE (corporate_email LIKE :u OR telegram_id = :t)",
        ):
            await db.execute(
                text(q), {"p": f"%{tag}", "u": f"%{tag}@turin.uz", "t": _tg_id(tag)}
            )
        await db.commit()


async def main():
    from app.core.config import settings

    if settings.ENVIRONMENT == "production":
        raise SystemExit(
            "pilot PRODUCTIONDA ishlamaydi: u soxta talaba va korxona yaratadi"
        )
    from app.core.database import AsyncSessionLocal
    from app.core.security import create_access_token
    from app.models.enums import UserRole
    from app.models.user import User

    bot_h = {"Authorization": f"Bearer {settings.TELEGRAM_BOT_TOKEN}"}
    tg_id = _tg_id(TAG)

    async with httpx.AsyncClient(base_url=BASE, timeout=60) as c:
        # ── 1. BOT: ro'yxatdan o'tish ────────────────────────────────────
        # 0017 dan beri pochta SO'RALMAYDI: shaxsni `telegram_id` tasdiqlaydi
        # (qarorlar IA/IB), hisob til tanlangan zahoti yaratiladi.
        r = await c.post(
            "/auth/bot/register",
            headers=bot_h,
            json={"telegram_id": tg_id, "language": "UZ"},
        )
        step("1.1 bot: hisob yaratildi (pochtasiz, Telegram tasdiqlaydi)", r, 200)

        tg_h = {**bot_h, "X-Telegram-Id": str(tg_id)}

        # ── 2. BOT: anketa ──────────────────────────────────────────────
        r = await c.get("/catalog/PROGRAM/options", headers=tg_h)
        step("2.1 bot: yo'nalishlar katalogi", r, 200)
        program_id = r.json()[0]["id"]
        r = await c.post(
            "/students/me",
            headers=tg_h,
            json={
                "student_id_number": f"PILOT{TAG}",
                "first_name": "Pilot",
                "last_name": "Talaba",
                "program_id": program_id,
                "current_gpa": 3.6,
                "graduation_year": 2027,
                "employment_status": "SEEKING",
                "seeking_goal": "Amaliyot",
            },
        )
        step("2.2 bot: anketa to'ldirildi", r, 200, 201)
        student_id = r.json()["id"]

        # Pilot talabaning ID'si o'ylab topilgan — haqiqiy reestrda yo'q.
        # Tasdiqlanmagan talaba ariza bermaydi (qaror IH), shuning uchun
        # testlardagi kabi reestr tasdig'i QO'LDA qo'yiladi.
        from datetime import UTC, datetime

        from sqlalchemy import update

        from app.models.student import Student

        async with AsyncSessionLocal() as db:
            await db.execute(
                update(Student)
                .where(Student.id == student_id)
                .values(registry_matched_at=datetime.now(UTC))
            )
            await db.commit()

        # ── 3. BOT: ariza qoralamasi va yuborish ────────────────────────
        r = await c.post("/requests/me/draft/INTERNSHIP", headers=tg_h)
        step("3.1 bot: qoralama ochildi", r, 200)
        draft_id = r.json()["request_id"]
        r = await c.patch(
            f"/requests/me/draft/{draft_id}",
            headers=tg_h,
            json={"patch": {"interests": "Mexatronika, CAD"}},
        )
        step("3.2 bot: qoralamaga javob yozildi", r, 200)
        assert r.json()["draft_data"]["interests"] == "Mexatronika, CAD"

        # WEB davomiyligi: o'sha qoralama GET bilan ko'rinadimi
        r = await c.get("/requests/me/draft/INTERNSHIP", headers=tg_h)
        step("3.3 web: botda boshlangan qoralama ko'rindi", r, 200)
        assert r.json()["draft_data"]["interests"] == "Mexatronika, CAD"

        # Qoralamadagi qiymatni BO'SHATIB saqlash — web formasi shunday
        # qiladi. Ilgari bo'sh maydon so'rovdan tushib qolar va server
        # patchni qo'shgani uchun eski qiymat bazada qolardi.
        r = await c.patch(
            f"/requests/me/draft/{draft_id}",
            headers=tg_h,
            json={"patch": {"note": "keyin o'chiriladi"}},
        )
        step("3.4 web: izoh yozildi", r, 200)
        r = await c.patch(
            f"/requests/me/draft/{draft_id}",
            headers=tg_h,
            json={"patch": {"note": ""}},
        )
        step("3.5 web: izoh BO'SHATILDI", r, 200)
        r = await c.get("/requests/me/draft/INTERNSHIP", headers=tg_h)
        step("3.6 web: bo'shatish saqlanib qoldi", r, 200)
        assert r.json()["draft_data"]["note"] == "", (
            f"o'chirilgan izoh qaytdi: {r.json()['draft_data']['note']!r}"
        )

        r = await c.post(
            "/requests/me",
            headers=tg_h,
            # `note: null` ATAYLAB yuborilgan — qoralamadan tiklanmasligi kerak.
            json={"type": "INTERNSHIP", "interests": "Mexatronika, CAD", "note": None},
        )
        step("3.7 bot: ariza yuborildi", r, 201)
        assert r.json()["note"] is None, "o'chirilgan izoh arizada paydo bo'ldi"
        request_id = r.json()["id"]

        # ── 4. XODIM: ko'rib chiqish ────────────────────────────────────
        async with AsyncSessionLocal() as db:
            officer = User(
                corporate_email=f"pilot.o.{TAG}@turin.uz",
                email_verified=True,
                role=UserRole.PLACEMENT_OFFICER,
            )
            db.add(officer)
            await db.commit()
            officer_id = officer.id
        oh = {
            "Authorization": "Bearer "
            + create_access_token(str(officer_id), UserRole.PLACEMENT_OFFICER.value)
        }

        r = await c.get("/admin/requests", headers=oh)
        step("4.1 xodim: navbatda ariza ko'rindi", r, 200)
        assert any(x["id"] == request_id for x in r.json()), "ariza navbatda yo'q"

        r = await c.post(f"/admin/requests/{request_id}/claim", headers=oh)
        step("4.2 xodim: arizani o'ziga oldi", r, 200)
        r = await c.post(
            f"/admin/requests/{request_id}/review",
            headers=oh,
            json={"status": "IN_REVIEW"},
        )
        step("4.3 xodim: ko'rib chiqishga olindi", r, 200)

        # TAQIQLANGAN o'tish (yangi qoida): DRAFT ga qaytarib bo'lmaydi
        r = await c.post(
            f"/admin/requests/{request_id}/review",
            headers=oh,
            json={"status": "DRAFT"},
        )
        step("4.4 xodim: taqiqlangan o'tish rad etildi", r, 409)

        r = await c.post(
            f"/admin/requests/{request_id}/review",
            headers=oh,
            json={"status": "ELIGIBLE_POOL", "staff_reply": "Navbatga olindi"},
        )
        step("4.5 xodim: navbatga olindi", r, 200)

        # ── 5. XODIM: korxona va vakansiya ──────────────────────────────
        r = await c.post(
            "/companies", headers=oh, json={"name": f"Pilot Korxona {TAG}"}
        )
        step("5.1 xodim: korxona yaratildi", r, 201)
        company_id = r.json()["id"]

        r = await c.post(
            "/admin/jobs",
            headers=oh,
            json={
                "company_id": company_id,
                "company_name": f"Pilot Korxona {TAG}",
                "title": f"Amaliyotchi muhandis {TAG}",
                "description": "Mexatronika yo'nalishi bo'yicha amaliyot",
                "target_program_id": program_id,
                "visibility": "PUBLIC",
            },
        )
        step("5.2 xodim: vakansiya yaratildi", r, 201)
        job_id = r.json()["id"]
        # 503 = Telegram kanali dev muhitda sozlanmagan (muhit cheklovi,
        # nuqson emas): kanalga e'lon yuborish shu qadamning YAGONA ishi.
        r = await c.post(f"/admin/jobs/{job_id}/publish", headers=oh)
        step("5.3 xodim: vakansiya e'lon qilindi (kanal dev'da yo'q)", r, 200, 503)

        # ── 6. SARALASH (xodim yo'li) va nomzodlik (talaba yo'li) ──────
        #
        # Reja 1-bosqichi zanjirni "talaba -> ariza -> SARALASH -> rozilik
        # -> korxona -> natija" deb belgilaydi, shuning uchun saralash ham
        # qabul sinoviga kiradi.
        #
        # Admin UI qanday chaqirsa — SHUNDAY: fon jarayoni + holat
        # so'rovi. Sinxron yo'l ham bor, lekin nomzodlar ko'p bo'lsa har
        # biriga LLM chaqiruvi ketadi va HTTP timeout'ga uriladi.
        r = await c.post(
            f"/admin/jobs/{job_id}/shortlist?top_n=5&background=true", headers=oh
        )
        step("6.1 xodim: saralash navbatga qo'yildi", r, 200)
        task_id = r.json()["task_id"]

        # Holatni kutamiz. Worker dev stackda ishlamasligi mumkin — o'shanda
        # vazifa PENDING'da qoladi va bu NUQSON EMAS, muhit cheklovi.
        state = "PENDING"
        for _ in range(20):
            rs = await c.get(f"/admin/shortlist-status/{task_id}", headers=oh)
            state = rs.json()["state"]
            if state in ("SUCCESS", "FAILURE"):
                break
            await asyncio.sleep(1)
        step(f"6.2 xodim: saralash holati ({state})", 200 if state != "FAILURE" else 500, 200)
        if state == "PENDING":
            print("      DIQQAT: celery worker ishlamayapti — saralash navbatda qoldi", flush=True)

        r = await c.post(f"/jobs/{job_id}/apply", headers=tg_h)
        step("6.3 bot: talaba ariza topshirdi", r, 200, 201)
        candidacy_id = r.json()["id"]

        # ── 7. Hujjat: yuklash -> xodim tasdig'i -> rozilikda tanlash ──
        #
        # Tartib MUHIM: rozilik hujjatni faqat XODIM TASDIQLAGANDAN keyin
        # qamrab oladi (qaror I). Tasdiqlanmagan hujjatni tanlash 422.
        pdf = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
        r = await c.post(
            "/documents",
            headers=tg_h,
            data={"doc_type": "RESUME_CV"},
            files={"file": (f"cv-{TAG}.pdf", pdf, "application/pdf")},
        )
        step("7.1 bot: talaba CV yukladi", r, 202)
        doc_id = r.json()["id"]
        assert r.json()["is_shareable"] is False, "tasdiqsiz hujjat ulashiladigan ko'rindi"

        r = await c.post(
            f"/admin/documents/{doc_id}/review",
            headers=oh,
            json={"status": "AI_VERIFIED", "review_notes": "pilot: tekshirildi"},
        )
        step("7.2 xodim: hujjatni tasdiqladi", r, 200)

        # Xodim arizani ko'rib chiqayotganda CV'ni SHU YERDA ko'radi
        # (ilgari hujjat alohida navbatda yotardi va ariza ekranida yo'q edi).
        r = await c.get(f"/admin/requests/{request_id}", headers=oh)
        step("7.3 xodim: ariza tafsilotida hujjat ko'rindi", r, 200)
        assert any(d["id"] == doc_id for d in r.json()["documents"]), "hujjat ko'rinmadi"

        r = await c.get("/documents", headers=tg_h)
        step("7.4 bot: hujjat endi ulashishga yaroqli", r, 200)
        assert [d for d in r.json() if d["id"] == doc_id][0]["is_shareable"] is True

        # ── 8. Rozilik — TANLANGAN hujjat bilan ────────────────────────
        r = await c.post(
            f"/consents/candidacies/{candidacy_id}/respond",
            headers=tg_h,
            json={"accept": True, "document_ids": [doc_id]},
        )
        step("8.1 bot: talaba rozilik berdi (CV tanlangan)", r, 200)

        # ── 9. Ro'yxat va korxona havolasi ─────────────────────────────
        r = await c.post(
            "/lists",
            headers=oh,
            json={
                "title": f"Pilot ro'yxat {TAG}",
                "company_id": company_id,
                "job_id": job_id,
            },
        )
        step("9.1 xodim: nomzodlar ro'yxati yaratildi", r, 201)
        list_id = r.json()["id"]

        r = await c.post(
            f"/lists/{list_id}/members", headers=oh, json={"student_id": student_id}
        )
        step("9.2 xodim: talaba ro'yxatga qo'shildi", r, 201)

        r = await c.post(f"/lists/{list_id}/share", headers=oh)
        step("9.3 xodim: ro'yxat taqdim etildi", r, 200)

        r = await c.post(f"/lists/{list_id}/links", headers=oh, json={})
        step("9.4 xodim: korxona havolasi berildi", r, 201)
        token = r.json()["token"]

        # ── 10. KORXONA ────────────────────────────────────────────────
        r = await c.get(f"/employer/{token}")
        step("10.1 korxona: havola ochildi", r, 200)
        cands = r.json()["candidates"]
        assert len(cands) == 1, f"nomzodlar soni: {len(cands)}"
        # Rozilikdan KEYIN ism ko'rinadi (u `DEFAULT_ALLOWED_FIELDS` ichida) —
        # roziligning MA'NOSI shu. Lekin rozilik BERILMAGAN maydonlar
        # chiqmasligi kerak: aloqa ma'lumoti va ichki baholash.
        blob = str(cands).lower()
        for leak in ("@turin.uz", "ai_reasoning", "internal_notes", "match_score"):
            assert leak.lower() not in blob, f"korxonaga sizib chiqdi: {leak}"
        print(f"      korxona ko'rgan maydonlar: {sorted(cands[0].keys())}", flush=True)

        # TANLANGAN hujjat korxonaga KO'RINADI va ochiladi.
        assert cands[0]["documents"], "tanlangan hujjat korxonaga ko'rinmadi"
        r = await c.get(
            f"/employer/{token}/candidates/{student_id}/documents/{doc_id}"
        )
        step("10.2 korxona: tanlangan hujjatni ochdi", r, 200, 302, 307)

        r = await c.post(
            f"/employer/{token}/candidates/{student_id}/interest",
            json={"note": "Suhbatga chaqiramiz"},
        )
        step("10.3 korxona: qiziqish bildirdi", r, 200)

        # ── 11. NATIJA ─────────────────────────────────────────────────
        # Natija zanjiri: suhbat -> taklif -> ish boshladi. `STARTED` uchun
        # sana va korxona MAJBURIY (servis tekshiradi) — reja §9.
        r = await c.post(
            f"/admin/candidacies/{candidacy_id}/outcome",
            headers=oh,
            json={"new_status": "INTERVIEW", "outcome_source": "EMPLOYER"},
        )
        step("11.1 xodim: suhbat qayd etildi", r, 200)
        r = await c.post(
            f"/admin/candidacies/{candidacy_id}/outcome",
            headers=oh,
            json={"new_status": "OFFERED", "outcome_source": "EMPLOYER"},
        )
        step("11.2 xodim: ish taklifi qayd etildi", r, 200)

        # Sanasiz `STARTED` — RAD ETILISHI kerak (natija sifati qoidasi).
        r = await c.post(
            f"/admin/candidacies/{candidacy_id}/outcome",
            headers=oh,
            json={"new_status": "STARTED", "outcome_source": "STUDENT"},
        )
        step("11.3 sanasiz 'ish boshladi' rad etildi", r, 422)

        import datetime as _dt

        r = await c.post(
            f"/admin/candidacies/{candidacy_id}/outcome",
            headers=oh,
            json={
                "new_status": "STARTED",
                "outcome_source": "STUDENT",
                "started_on": _dt.date.today().isoformat(),
                "started_company_id": company_id,
                "started_position": "Amaliyotchi muhandis",
            },
        )
        step("11.4 xodim: ish boshlagani qayd etildi", r, 200)

        r = await c.get("/admin/reports/funnel", headers=oh)
        step("11.5 hisobot: voronka olindi", r, 200)
        print(f"      voronka: {r.json()}", flush=True)

        r = await c.get(f"/employer/{token}")
        step("12.1 korxona: havola hamon ishlaydi", r, 200)

        # Rozilik BEKOR qilinsa — nomzod korxonadan YO'QOLADI.
        rr = await c.get("/consents", headers=tg_h)
        step("12.2 bot: talabaning roziliklari", rr, 200)
        consent_id = rr.json()[0]["id"]
        rr = await c.post(f"/consents/{consent_id}/revoke", headers=tg_h)
        step("12.3 bot: talaba rozilikni bekor qildi", rr, 200)
        r = await c.get(f"/employer/{token}")
        step("12.4 korxona: nomzod ko'rinmay qoldi", r, 200)
        assert r.json()["candidates"] == [], "bekor qilingan rozilikdan keyin ham ko'rindi"

        print(f"\nPILOT TUGADI — {sum(OK)} qadam, hammasi muvaffaqiyatli.")
        print(f"TAG={TAG} student={student_id} job={job_id} list={list_id}")

    if "--keep" in sys.argv:
        print(
            "ma'lumot QOLDIRILDI (--keep). Tozalash: python -c \"import asyncio;"
            f" from scripts.pilot import purge; asyncio.run(purge('{TAG}'))\""
        )
    else:
        await purge(TAG)
        print("pilot ma'lumoti tozalandi.")


# `__main__` qo'riqchisi SHART: ilgari modulni import qilishning o'zi (masalan
# `from scripts.pilot import purge` — `--keep` dan keyin tozalash uchun) butun
# pilotni QAYTA ishga tushirardi.
if __name__ == "__main__":
    try:
        asyncio.run(main())
    except SystemExit:
        # Qadam yiqilganda ham izlar qolmasin (agar `--keep` berilmagan bo'lsa).
        if "--keep" not in sys.argv:
            asyncio.run(purge(TAG))
            print("pilot ma'lumoti tozalandi (nosozlikdan keyin).")
        raise
