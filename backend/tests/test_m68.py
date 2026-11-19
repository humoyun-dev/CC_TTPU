"""M68 — dekan varag'i: bitiruvchi profili, amaliyot krediti/xaritasi, kompaniya kvotasi, bosh sahifa.

    docker compose exec -T api python -m pytest -q tests/test_m68.py
"""
from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlalchemy import select, text  # noqa: E402

from app.core import academic  # noqa: E402
from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.services.practice_service import earned_credits  # noqa: E402
from test_m41 import _ids, _profile, _purge  # noqa: E402
from test_m63 import _cleanup, _client, _dispose, _staff  # noqa: E402,F401


async def _make_graduate(c, tg: int, sid: str) -> uuid.UUID:
    await _profile(c, tg, sid, course="4")
    async with AsyncSessionLocal() as db:
        st = (await db.execute(select(Student).where(Student.student_id_number == sid))).scalar_one()
        st.cohort_year = academic.cohort_from_course(5)   # kurs cohort'dan hisoblanadi
        await db.commit()
        return st.id


def test_earned_credits_floors_and_caps() -> None:
    # 20 soatlik norma, 10 kredit: har 2 soat = 1 kredit, pastga yaxlitlanadi.
    assert earned_credits(0, 20, 10) == 0
    assert earned_credits(119, 20, 10) == 0, "2 soatdan kam — kredit yo'q"
    assert earned_credits(120, 20, 10) == 1
    assert earned_credits(1199, 20, 10) == 9, "99% — to'liq kredit emas"
    assert earned_credits(1200, 20, 10) == 10
    assert earned_credits(5000, 20, 10) == 10, "norma oshsa ham kredit normadan oshmaydi"
    assert earned_credits(100, 0, 10) == 0 and earned_credits(100, 20, 0) == 0


async def test_alumni_profile_only_for_graduates_and_shows_in_list() -> None:
    tag = uuid.uuid4().hex[:8]
    (tg_a, sid_a), (tg_g, sid_g) = _ids(), _ids()
    try:
        officer = await _staff(UserRole.PLACEMENT_OFFICER, tag)
        head = await _staff(UserRole.DEPARTMENT_HEAD, tag)
        async with _client() as c:
            await _profile(c, tg_a, sid_a, course="2")
            grad_id = await _make_graduate(c, tg_g, sid_g)
            async with AsyncSessionLocal() as db:
                active_id = (await db.execute(
                    select(Student.id).where(Student.student_id_number == sid_a))).scalar_one()

            body = {"workplace": "  Uzum Bank ", "position": "Backend", "contact": "+998901234567",
                    "degree_level": "MASTER", "study_place": "TTPU", "access_granted": True,
                    "comment": "Qayta bog'lanildi"}
            # Bitirmagan talabaga yozib bo'lmaydi.
            bad = await c.put(f"/admin/students/{active_id}/alumni", headers=officer, json=body)
            assert bad.status_code == 409, bad.text
            assert (await c.get(f"/admin/students/{active_id}/alumni", headers=officer)).status_code == 409

            # Bo'sh profil — standart qiymatlar, xato emas.
            empty = await c.get(f"/admin/students/{grad_id}/alumni", headers=officer)
            assert empty.status_code == 200 and empty.json()["workplace"] == ""
            assert empty.json()["degree_level"] is None and empty.json()["access_granted"] is False

            ok = await c.put(f"/admin/students/{grad_id}/alumni", headers=officer, json=body)
            assert ok.status_code == 200, ok.text
            assert ok.json()["workplace"] == "Uzum Bank", "chetdagi bo'shliq olib tashlanadi"
            # Qayta saqlash — yangilaydi (UPSERT), takror qator emas.
            body2 = {**body, "degree_level": "PHD", "access_granted": False}
            assert (await c.put(f"/admin/students/{grad_id}/alumni", headers=officer, json=body2)).status_code == 200

            # Noto'g'ri qiymat — 422.
            assert (await c.put(f"/admin/students/{grad_id}/alumni", headers=officer,
                                json={**body, "degree_level": "DOCTOR"})).status_code == 422

            # Rahbar o'qiy oladi, yoza oladi (STUDENT_EDIT unda ham bor) — lekin talaba kirolmaydi.
            assert (await c.get(f"/admin/students/{grad_id}/alumni", headers=head)).status_code == 200
            anon = await c.get(f"/admin/students/{grad_id}/alumni")
            assert anon.status_code in (401, 403)

            rows = (await c.get("/admin/students", headers=officer,
                                params={"graduated": "true", "q": sid_g, "limit": 50})).json()
            row = next(r for r in rows if r["student_id_number"] == sid_g)
            assert row["alumni"]["degree_level"] == "PHD" and row["alumni"]["workplace"] == "Uzum Bank"
            assert row["degree_level"] == "PHD", "xodim tuzatgan daraja ro'yxat qatoriga ham chiqadi (bitta manba)"
            # Darajani yubormasa — o'zgarmaydi.
            keep = {k: v for k, v in body2.items() if k != "degree_level"}
            kept = await c.put(f"/admin/students/{grad_id}/alumni", headers=officer, json=keep)
            assert kept.json()["degree_level"] == "PHD"
            # Bitirmagan talaba qatorida alumni bo'lmaydi.
            act = (await c.get("/admin/students", headers=officer,
                               params={"graduated": "false", "q": sid_a, "limit": 50})).json()
            assert act and act[0]["alumni"] is None
    finally:
        await _purge(tg_a)
        await _purge(tg_g)
        await _cleanup(tag)


async def test_students_list_has_registry_group_name() -> None:
    tag, (tg, sid) = uuid.uuid4().hex[:8], _ids()
    try:
        officer = await _staff(UserRole.PLACEMENT_OFFICER, tag)
        async with _client() as c:
            await _profile(c, tg, sid, course="2")
            rows = (await c.get("/admin/students", headers=officer, params={"q": sid, "limit": 5})).json()
        assert rows and "group_name" in rows[0], "qatorda guruh maydoni bor (reestrdan, bo'lmasa null)"
    finally:
        await _purge(tg)
        await _cleanup(tag)


async def test_company_stir_and_quotas() -> None:
    tag = uuid.uuid4().hex[:8]
    name = f"m68 Kompaniya {tag}"
    try:
        officer = await _staff(UserRole.PLACEMENT_OFFICER, tag)
        async with _client() as c:
            r = await c.post("/companies", headers=officer, json={
                "name": name, "stir": " 123 456 789 ", "practice_quota": 5, "job_quota": 3})
            assert r.status_code == 201, r.text
            cid = r.json()["id"]
            assert r.json()["stir"] == "123456789", "STIR bo'shliqsiz saqlanadi"
            assert (r.json()["practice_quota"], r.json()["job_quota"]) == (5, 3)

            for bad in ({"stir": "12345"}, {"stir": "12345678a"}, {"practice_quota": -1}, {"job_quota": 10001}):
                assert (await c.post("/companies", headers=officer,
                                     json={"name": f"{name} x", **bad})).status_code == 422, bad

            # Standart: kvota 0, STIR yo'q.
            d = await c.post("/companies", headers=officer, json={"name": f"{name} d"})
            assert d.status_code == 201 and d.json()["stir"] is None and d.json()["practice_quota"] == 0

            up = await c.patch(f"/companies/{cid}", headers=officer, json={"job_quota": 9, "stir": ""})
            assert up.status_code == 200, up.text
            assert up.json()["job_quota"] == 9 and up.json()["practice_quota"] == 5
            assert up.json()["stir"] is None, "bo'sh STIR = olib tashlash"
            await c.patch(f"/companies/{cid}", headers=officer, json={"stir": "123456789"})

            found = await c.get("/companies", headers=officer, params={"q": "123456789"})
            assert any(x["id"] == cid for x in found.json()), "STIR bo'yicha qidiruv"
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM companies WHERE name LIKE :n"), {"n": f"m68 Kompaniya {tag}%"})
            await db.commit()
        await _cleanup(tag)


async def test_practice_requirement_credits_and_map_shape() -> None:
    tag = uuid.uuid4().hex[:8]
    try:
        officer = await _staff(UserRole.PLACEMENT_OFFICER, tag)
        async with _client() as c:
            body = {"title": f"m68-{tag}", "course_year": 2, "required_hours": 40, "credits": 8,
                    "starts_on": "2031-02-01", "ends_on": "2031-05-01"}
            r = await c.post("/admin/practice/requirements", headers=officer, json=body)
            assert r.status_code == 201, r.text
            rid = r.json()["id"]
            listed = (await c.get("/admin/practice/requirements", headers=officer)).json()
            mine = next(x for x in listed if x["id"] == rid)
            assert mine["credits"] == 8
            # Kredit tushirib qoldirilsa standart 10.
            body2 = {k: v for k, v in body.items() if k != "credits"} | {"title": f"m68-{tag}-b"}
            r2 = await c.post("/admin/practice/requirements", headers=officer, json=body2)
            assert r2.status_code == 201
            for bad in (0, 101):
                assert (await c.post("/admin/practice/requirements", headers=officer,
                                     json={**body, "credits": bad})).status_code == 422

            m = await c.get("/admin/practice/map", headers=officer, params={"requirement_id": rid})
            assert m.status_code == 200, m.text
            assert m.json() == {"items": [], "without_site": 0, "truncated": False}
            await c.delete(f"/admin/practice/requirements/{rid}", headers=officer)
            await c.delete(f"/admin/practice/requirements/{r2.json()['id']}", headers=officer)
    finally:
        async with AsyncSessionLocal() as db:
            await db.execute(text("DELETE FROM practice_requirements WHERE title LIKE :n"), {"n": f"m68-{tag}%"})
            await db.commit()
        await _cleanup(tag)


async def test_course_overview_counts_courses_graduates_and_alumni() -> None:
    tag = uuid.uuid4().hex[:8]
    (tg_a, sid_a), (tg_g, sid_g) = _ids(), _ids()
    try:
        officer = await _staff(UserRole.PLACEMENT_OFFICER, tag)
        async with _client() as c:
            base = (await c.get("/admin/reports/overview", headers=officer)).json()
            await _profile(c, tg_a, sid_a, course="3")
            grad_id = await _make_graduate(c, tg_g, sid_g)
            after = (await c.get("/admin/reports/overview", headers=officer)).json()
            await c.put(f"/admin/students/{grad_id}/alumni", headers=officer,
                        json={"workplace": "Yandex", "access_granted": True})
            filled = (await c.get("/admin/reports/overview", headers=officer)).json()

        assert [x["course"] for x in after["courses"]] == [1, 2, 3, 4]
        assert after["courses"][2]["students"] == base["courses"][2]["students"] + 1, "3-kursga +1"
        assert after["graduated"]["students"] == base["graduated"]["students"] + 1, "bitirganlarga +1"
        assert after["alumni"]["total"] == base["alumni"]["total"] + 1
        assert filled["alumni"]["filled"] == after["alumni"]["filled"] + 1, "ish joyi kiritilgan alumni"
        assert filled["alumni"]["access"] == after["alumni"]["access"] + 1
        p = after["courses"][2]["practice"]
        assert set(p) == {"started", "active", "completed", "failed", "needs_location", "not_started"}
    finally:
        await _purge(tg_a)
        await _purge(tg_g)
        await _cleanup(tag)


# ── O'quv yili: 1–4 kursda avtomatik, bitirganda so'raladi (2009 - 2010 ... ) ──────────

def test_graduation_years_list_and_labels() -> None:
    from datetime import date

    years = academic.graduation_years(date(2026, 11, 19))
    assert years[0] == 2025 and years[-1] == 2009, "2025 - 2026 dan 2009 - 2010 gacha"
    assert 2026 not in years, "joriy (tugamagan) o'quv yili ro'yxatda yo'q"
    assert years == sorted(years, reverse=True) and len(years) == len(set(years))
    assert academic.year_label(2009) == "2009 - 2010" and academic.year_label(2026) == "2026 - 2027"


def test_next_step_asks_graduation_year_only_for_graduates() -> None:
    from app.services import registration_service as rs

    base = {k: "x" for k in rs.PROFILE_STEPS}
    assert rs.next_step({**base, "course": "1"}) == "employment", "1 kurs: o'quv yili so'ralmaydi"
    assert rs.next_step({**base, "course": "4"}) == "employment"
    assert rs.next_step({**base, "course": "GRADUATED"}) == "graduation_year"
    assert rs.next_step({**base, "course": "GRADUATED", "graduation_year": "2009"}) == "degree_level"
    done = {**base, "course": "GRADUATED", "graduation_year": "2009", "degree_level": "PHD"}
    assert rs.next_step(done) == "employment", "daraja bitirganlardan, o'quv yilidan keyin so'raladi"
    assert rs.next_step({**base, "course": "2", "degree_level": "PHD"}) == "employment", "bitirmaganda so'ralmaydi"


async def test_graduate_registration_asks_year_and_stores_it() -> None:
    from test_m41 import _h

    tag = uuid.uuid4().hex[:8]
    (tg, sid), (tg2, sid2) = _ids(), _ids()
    try:
        async with _client() as c:
            st = await _profile(c, tg, sid, course="GRADUATED")
            assert st["step"] == "graduation_year", st
            # Ro'yxatdan tashqari qiymatlar rad etiladi: joriy yil, 2009 dan oldin, matn.
            for bad in (str(academic.academic_year()), "2008", "abc", "2010.5"):
                r = await c.patch("/registration/me", headers=_h(tg), json={"step": "graduation_year", "value": bad})
                assert r.status_code == 422, (bad, r.text)
            r = await c.patch("/registration/me", headers=_h(tg), json={"step": "graduation_year", "value": "2009"})
            assert r.status_code == 200, r.text
            assert r.json()["step"] == "degree_level", "o'quv yilidan keyin ta'lim darajasi"
            for bad in ("DOCTOR", "master", ""):
                r = await c.patch("/registration/me", headers=_h(tg), json={"step": "degree_level", "value": bad})
                assert r.status_code == 422, (bad, r.text)
            r = await c.patch("/registration/me", headers=_h(tg), json={"step": "degree_level", "value": "DSC"})
            assert r.status_code == 200, r.text
            assert r.json()["step"] == "employment"

            # 1-kurs: so'ralmaydi, o'quv yili joriy yil (avtomatik).
            st2 = await _profile(c, tg2, sid2, course="1")
            assert st2["step"] == "employment", st2

        officer = await _staff(UserRole.PLACEMENT_OFFICER, tag)
        async with _client() as c:
            hit = await c.get("/admin/students", headers=officer,
                              params={"graduated": "true", "degree_level": "DSC", "q": sid})
            miss = await c.get("/admin/students", headers=officer,
                               params={"graduated": "true", "degree_level": "BACHELOR", "q": sid})
            bad = await c.get("/admin/students", headers=officer, params={"degree_level": "DOCTOR"})
        assert [r["degree_level"] for r in hit.json()] == ["DSC"], "ro'yxat qatorida daraja va filtr"
        assert miss.json() == [] and bad.status_code == 422

        async with AsyncSessionLocal() as db:
            grad = (await db.execute(select(Student).where(Student.student_id_number == sid))).scalar_one()
            first = (await db.execute(select(Student).where(Student.student_id_number == sid2))).scalar_one()
            assert (grad.graduation_year, grad.cohort_year) == (2010, 2006), "2009 - 2010 -> bitiruv 2010, cohort 2006"
            assert grad.degree_level == "DSC" and first.degree_level is None, "daraja faqat bitirganda"
            assert grad.course_year == academic.GRADUATED, "kurs hisobi 'bitirgan' bo'lib qoladi"
            assert first.cohort_year == academic.cohort_from_course(1) and first.course_year == 1
    finally:
        await _purge(tg)
        await _purge(tg2)
        await _cleanup(tag)
