"""M59 — xodim talabani tahrirlaydi (qaror LG).

    docker compose exec -T api python -m pytest -q tests/test_m59.py
"""
from __future__ import annotations

import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://ttpu:ttpu_secret@db:5432/ttpu_placement")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-test-secret-test-secret-32")
os.environ.setdefault("TELEGRAM_BOT_TOKEN", "test:token")
os.environ.setdefault("GEMINI_API_KEY", "test")
os.environ["ENVIRONMENT"] = "staging"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from sqlalchemy import select, text  # noqa: E402
from sqlalchemy.orm import selectinload  # noqa: E402

from app.core.database import AsyncSessionLocal  # noqa: E402
from app.models.enums import OutboxStatus, UserLanguage, UserRole  # noqa: E402
from app.models.event import NotificationOutbox  # noqa: E402
from app.models.student import Student  # noqa: E402
from app.models.user import User  # noqa: E402


@pytest.fixture(autouse=True)
async def _dispose():
    yield
    from app.core import tokens
    from app.core.database import engine

    await engine.dispose()
    if tokens._client_singleton is not None:
        await tokens._client_singleton.aclose()
        tokens._client_singleton = None


def _m16():
    from tests import test_m16

    return test_m16


async def _cleanup(tag: str, student_id) -> None:
    """m16 tozalovchisidan OLDIN: bizning outbox, jurnal, reestr va xodim qatorlari."""
    async with AsyncSessionLocal() as db:
        for q, p in (
            ("DELETE FROM notification_outbox WHERE template_key = 'notify.profile_edited'"
             " AND recipient_user_id IN (SELECT user_id FROM students WHERE id = :s)", {"s": student_id}),
            ("DELETE FROM employment_surveys WHERE student_id = :s AND recorded_by IS NOT NULL",
             {"s": student_id}),
            ("DELETE FROM student_registry WHERE source_file = :f", {"f": f"m59-{tag}"}),
            ("DELETE FROM audit_log WHERE actor_email LIKE :u", {"u": f"m59.{tag}%"}),
            ("DELETE FROM users WHERE corporate_email LIKE :u", {"u": f"m59.{tag}%"}),
        ):
            await db.execute(text(q), p)
        await db.commit()


async def _student(student_id) -> Student:
    async with AsyncSessionLocal() as db:
        return (await db.execute(select(Student).options(selectinload(Student.user))
                                 .where(Student.id == student_id))).scalar_one()


async def _digests(user_id) -> list[NotificationOutbox]:
    async with AsyncSessionLocal() as db:
        return list((await db.execute(
            select(NotificationOutbox).where(NotificationOutbox.recipient_user_id == user_id,
                                             NotificationOutbox.template_key == "notify.profile_edited")
            .order_by(NotificationOutbox.created_at))).scalars())


# ── 1. Xabar ──────────────────────────────────────────────────────────────

def test_render_joins_translated_list() -> None:
    from app.services.outbox_service import render

    uz = render("notify.profile_edited", UserLanguage.UZ, {"fields": ["@field.program_id", "@field.phone_number"]})
    assert "yo'nalish, telefon" in uz
    assert "направление" in render("notify.profile_edited", UserLanguage.RU, {"fields": ["@field.program_id"]})
    assert render("notify.profile_edited", UserLanguage.UZ, {"fields": ["@field.yoq_maydon"]}) is None


async def test_edits_fold_into_one_delayed_message() -> None:
    from app.services import student_edit_service

    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        st = await _student(w.student_id)
        for fields in (["phone_number"], ["program_id", "phone_number"]):
            async with AsyncSessionLocal() as db:
                st = (await db.execute(select(Student).options(selectinload(Student.user))
                                       .where(Student.id == w.student_id))).scalar_one()
                await student_edit_service.notify_profile_edited(db, st, fields)
                await db.commit()
        (row,) = await _digests(st.user_id)
        assert row.payload["fields"] == ["@field.phone_number", "@field.program_id"]
        assert row.status == OutboxStatus.PENDING
        assert row.next_attempt_at > datetime.now(UTC) + timedelta(minutes=9), "darhol yuborilmasin"

        async with AsyncSessionLocal() as db:   # yuborildi -> keyingi tahrir YANGI xabar
            await db.execute(text("UPDATE notification_outbox SET status = 'SENT' WHERE id = :i"), {"i": row.id})
            await db.commit()
        async with AsyncSessionLocal() as db:
            st = (await db.execute(select(Student).options(selectinload(Student.user))
                                   .where(Student.id == w.student_id))).scalar_one()
            await student_edit_service.notify_profile_edited(db, st, ["bio"])
            await db.commit()
        rows = await _digests(st.user_id)
        assert len(rows) == 2 and rows[-1].payload["fields"] == ["@field.bio"]
    finally:
        if w is not None:
            await _cleanup(tag, w.student_id)
        await _m16()._purge(tag)


# ── 2. Asosiy maydonlar ───────────────────────────────────────────────────

def _client():
    return _m16()._client()


async def _user_headers(tag: str, role: UserRole) -> dict:
    from app.core.security import create_access_token

    async with AsyncSessionLocal() as db:
        u = User(corporate_email=f"m59.{tag}.{role.value.lower()}@turin.uz", email_verified=True,
                 role=role, full_name=f"Xodim {tag}")
        db.add(u)
        await db.commit()
        return {"Authorization": f"Bearer {create_access_token(str(u.id), u.role.value)}"}


async def _stamp(c, w) -> str:
    r = await c.get(f"/admin/students/{w.student_id}", headers=w.headers)
    assert r.status_code == 200, r.text
    return r.json()["version"]


async def test_only_officer_and_head_can_edit() -> None:
    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        st = await _student(w.student_id)
        from app.core.security import create_access_token

        stu = {"Authorization": f"Bearer {create_access_token(str(st.user_id), 'STUDENT')}"}
        async with _client() as c:
            for headers, code in ((w.headers, 200),
                                  (await _user_headers(tag, UserRole.DEPARTMENT_HEAD), 200),
                                  (stu, 403),
                                  (await _user_headers(tag, UserRole.SUPER_ADMIN), 403)):
                r = await c.patch(f"/admin/students/{w.student_id}", headers=headers,
                                  json={"phone_number": "+998901112233"})
                assert r.status_code == code, (code, r.text)
    finally:
        if w is not None:
            await _cleanup(tag, w.student_id)
        await _m16()._purge(tag)


async def test_patch_saves_audits_and_notifies() -> None:
    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        async with AsyncSessionLocal() as db:   # onboard belgisini tozalaymiz — aks holda tekshiruv bo'sh
            await db.execute(text("UPDATE students SET embedding_stale_at = NULL WHERE id = :s"),
                             {"s": w.student_id})
            await db.commit()
        async with _client() as c:
            r = await c.patch(f"/admin/students/{w.student_id}", headers=w.headers, json={
                "expected_version": await _stamp(c, w),
                "phone_number": "+998901112233", "current_gpa": 3.7, "bio": "  Robototexnika  ",
                "work_mode": "HYBRID", "available_from": "2026-11-01", "gender": "FEMALE", "course": 3,
            })
            assert r.status_code == 200, r.text
            body = r.json()
            assert (body["phone_number"], body["current_gpa"], body["course_year"]) == ("+998901112233", 3.7, 3)
            assert body["bio"] == "Robototexnika" and body["work_mode"] == "HYBRID"
            # O'zgarmagan qiymat (3.70 -> 3.7) — o'zgarish emas
            r2 = await c.patch(f"/admin/students/{w.student_id}", headers=w.headers,
                               json={"current_gpa": 3.70})
            assert r2.status_code == 200
        async with AsyncSessionLocal() as db:
            rows = (await db.execute(text(
                "SELECT meta FROM audit_log WHERE action = 'student.edit' AND target_id = :s"),
                {"s": str(w.student_id)})).scalars().all()
            st = await db.get(Student, w.student_id)
            assert st.embedding_stale_at is not None
        assert len(rows) == 1, "o'zgarmagan qayta saqlash jurnalga tushdi"
        assert rows[0]["changes"]["phone_number"][1] == "+998901112233"
        (digest,) = await _digests(st.user_id)
        assert "@field.current_gpa" in digest.payload["fields"]
        from app.services.outbox_service import render

        msg = render(digest.template_key, UserLanguage.UZ, digest.payload)
        assert "telefon" in msg and "+998901112233" not in msg, "xabarda qiymat bo'lmasligi kerak"
    finally:
        if w is not None:
            await _cleanup(tag, w.student_id)
        await _m16()._purge(tag)


async def test_rejects_bad_values_conflicts_and_stale() -> None:
    tag = uuid.uuid4().hex[:8]
    w = other = None
    try:
        w = await _m16()._world(tag)
        other = await _m16()._world(tag + "b")
        st2 = await _student(other.student_id)
        async with _client() as c:
            url = f"/admin/students/{w.student_id}"
            stamp = await _stamp(c, w)
            for bad in ({"current_gpa": 7}, {"student_id_number": "a b"}, {"program_id": str(uuid.uuid4())},
                        {"first_name": "  "}, {"student_id_number": None}, {"email": "emas-email"}):
                assert (await c.patch(url, headers=w.headers, json=bad)).status_code == 422, bad
            # band ID — boshqacha yozilishda ham (normalize)
            taken = st2.student_id_number.lower()
            assert (await c.patch(url, headers=w.headers, json={"student_id_number": taken})).status_code == 409
            assert (await c.patch(url, headers=w.headers,
                                  json={"email": st2.user.corporate_email})).status_code == 409
            # boshqa xodim o'zgartirdi
            await c.patch(url, headers=w.headers, json={"phone_number": "+998900000001"})
            r = await c.patch(url, headers=w.headers, json={"expected_version": stamp, "bio": "x"})
            assert r.status_code == 412, r.text
            # bo'shatish mumkin (majburiy bo'lmagan maydon)
            r = await c.patch(url, headers=w.headers, json={"phone_number": None})
            assert r.status_code == 200 and r.json()["phone_number"] is None
        async with AsyncSessionLocal() as db:
            await db.execute(text("UPDATE students SET archived_at = now() WHERE id = :s"), {"s": w.student_id})
            await db.commit()
        async with _client() as c:
            assert (await c.patch(f"/admin/students/{w.student_id}", headers=w.headers,
                                  json={"bio": "y"})).status_code == 409
    finally:
        for x, tg in ((w, tag), (other, tag + "b")):
            if x is not None:
                await _cleanup(tg, x.student_id)
                await _m16()._purge(tg)


async def test_identity_fix_keeps_verified_or_verifies() -> None:
    from app.models.registry import StudentRegistryEntry

    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        async with AsyncSessionLocal() as db:   # 1) tasdiqlangan talaba
            st = await db.get(Student, w.student_id)
            st.registry_matched_at = datetime.now(UTC)
            await db.commit()
        async with _client() as c:
            r = await c.patch(f"/admin/students/{w.student_id}", headers=w.headers,
                              json={"first_name": "Sevinchoy"})
            assert r.status_code == 200
        async with AsyncSessionLocal() as db:
            st = await db.get(Student, w.student_id)
            officer = await db.get(User, w.officer_id)
            assert st.registry_matched_at is not None and st.registry_verified_by == officer.id

        new_id = f"MX{tag}"   # kichik harf: m16 `_purge` `%{tag}` bilan izlaydi
        async with AsyncSessionLocal() as db:   # 2) tasdiqlanmagan + reestrga mos ID
            st = await db.get(Student, w.student_id)
            st.registry_matched_at, st.registry_verified_by = None, None
            db.add(StudentRegistryEntry(
                student_id_number=new_id.upper(), full_name="ALIYEVA SEVINCHOY", source_sheet="t",   # import `normalize_id` qiladi
                source_file=f"m59-{tag}", import_batch=uuid.uuid4(), is_active=True,
            ))
            await db.commit()
        async with _client() as c:
            r = await c.patch(f"/admin/students/{w.student_id}", headers=w.headers,
                              json={"student_id_number": new_id})
            assert r.status_code == 200, r.text
        st = await _student(w.student_id)
        assert st.registry_matched_at is not None
        assert st.user.username == new_id.lower(), "web login eski ID'da qolib ketdi"
    finally:
        if w is not None:
            await _cleanup(tag, w.student_id)
        await _m16()._purge(tag)


# ── 3. Ro'yxatlar va bandlik ──────────────────────────────────────────────

async def test_skills_languages_projects_and_employment() -> None:
    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        base = f"/admin/students/{w.student_id}"
        skill = f"Zq{tag}"   # katalogda yo'q nom — natija katalog tarkibiga bog'liq bo'lmasin
        async with _client() as c:
            r = await c.post(f"{base}/skills", headers=w.headers, json={"name": skill, "verified": True})
            assert r.status_code == 200, r.text
            sk = next(s for s in r.json()["skills"] if s["name"] == skill)
            assert sk["verified"] is True and sk["source"] == "STAFF"
            assert (await c.post(f"{base}/skills", headers=w.headers,
                                 json={"name": f"  {skill.lower()} "})).status_code == 409   # takror
            r = await c.patch(f"{base}/skills/{sk['id']}", headers=w.headers, json={"verified": False})
            assert next(s for s in r.json()["skills"] if s["id"] == sk["id"])["verified"] is False
            r = await c.delete(f"{base}/skills/{sk['id']}", headers=w.headers)
            assert all(s["name"] != skill for s in r.json()["skills"])
            assert (await c.delete(f"{base}/skills/{sk['id']}", headers=w.headers)).status_code == 404

            r = await c.post(f"{base}/languages", headers=w.headers, json={"code": "DE", "level": "A2"})
            lang = next(x for x in r.json()["languages"] if x["code"] == "de")
            assert (await c.post(f"{base}/languages", headers=w.headers,
                                 json={"code": "de", "level": "B1"})).status_code == 409
            r = await c.patch(f"{base}/languages/{lang['id']}", headers=w.headers,
                              json={"level": "B1", "verified": True})
            assert next(x for x in r.json()["languages"] if x["id"] == lang["id"])["level"] == "B1"
            r = await c.delete(f"{base}/languages/{lang['id']}", headers=w.headers)
            assert all(x["code"] != "de" for x in r.json()["languages"])

            r = await c.post(f"{base}/projects", headers=w.headers,
                             json={"title": "Robot qo'l", "skills": [skill, f" {skill.lower()}  "]})
            pr = r.json()["projects"][-1]
            assert pr["title"] == "Robot qo'l" and pr["skills"] == [skill]   # skill_catalog.normalize
            r = await c.patch(f"{base}/projects/{pr['id']}", headers=w.headers,
                              json={"description": "ROS bilan"})
            assert r.json()["projects"][-1]["description"] == "ROS bilan"
            r = await c.delete(f"{base}/projects/{pr['id']}", headers=w.headers)
            assert all(p["id"] != pr["id"] for p in r.json()["projects"])

            r = await c.post(f"{base}/employment", headers=w.headers,
                             json={"status": "EMPLOYED", "company_name": "Uzauto", "position": "Muhandis"})
            assert r.status_code == 200
            latest = r.json()["surveys"][0]
            assert (latest["status"], latest["company_name"]) == ("EMPLOYED", "Uzauto")
        async with AsyncSessionLocal() as db:
            actions = set((await db.execute(text(
                "SELECT action FROM audit_log WHERE target_id = :s"), {"s": str(w.student_id)})).scalars())
            rec = (await db.execute(text(
                "SELECT recorded_by, source FROM employment_surveys WHERE student_id = :s"
                " AND recorded_by IS NOT NULL"), {"s": w.student_id})).one()
        assert {"student.skill_add", "student.skill_verify", "student.skill_remove",
                "student.language_add", "student.language_edit", "student.language_remove",
                "student.project_add", "student.project_edit", "student.project_remove",
                "student.employment"} <= actions
        assert rec.source == "SURVEY" and rec.recorded_by == w.officer_id
    finally:
        if w is not None:
            await _cleanup(tag, w.student_id)
        await _m16()._purge(tag)


# ── Yakuniy review topilmalari ────────────────────────────────────────────

async def test_staff_email_is_vouched_and_cannot_be_reclaimed() -> None:
    """Review: xodim qo'ygan pochta `email_verified=False` bo'lsa, eski parolli hisob
    `/auth/register` orqali "qayta da'vo" qilinib, begona odam parolni almashtirardi."""
    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        st = await _student(w.student_id)
        async with AsyncSessionLocal() as db:   # bot orqali kelgan, web paroli bor, eski hisob
            await db.execute(text("UPDATE users SET password_hash = 'eski-xesh',"
                                  " created_at = now() - interval '3 days' WHERE id = :u"), {"u": st.user_id})
            await db.commit()
        url = f"/admin/students/{w.student_id}"
        new = f"m59new.{tag}@turin.uz"
        async with _client() as c:
            assert (await c.patch(url, headers=w.headers, json={"email": "kimdir@gmail.com"})).status_code == 422
            assert (await c.patch(url, headers=w.headers, json={"email": new})).status_code == 200
            # Parol ish vaqtida yasaladi — koddagi literal maxfiy kalit skanerini (GitGuardian) chalg'itardi.
            await c.post("/auth/register", json={"email": new, "password": f"B-{uuid.uuid4().hex}"})
        st = await _student(w.student_id)
        assert st.user.email_verified is True, "xodim pochtani kafolatlaydi"
        assert st.user.password_hash == "eski-xesh", "begona odam talaba parolini almashtirdi"
    finally:
        if w is not None:
            await _cleanup(tag, w.student_id)
        await _m16()._purge(tag)


async def test_embedding_worker_is_not_a_concurrent_edit(monkeypatch) -> None:
    """Review: worker vektor belgisini tozalaganda `updated_at` o'zgaradi (DB trigger) —
    u bilan tekshirilsa keyingi tahrir soxta 412 bo'lib, kiritilgan qiymat yo'qolardi."""
    from time import monotonic

    from app.services import student_service
    from app.workers import embedding_tasks

    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        url = f"/admin/students/{w.student_id}"
        async with _client() as c:
            assert (await c.patch(url, headers=w.headers, json={"bio": "Robototexnika"})).status_code == 200
            async with AsyncSessionLocal() as db:   # navbatda birinchi bo'lsin
                await db.execute(text("UPDATE students SET embedding_stale_at = '2000-01-01' WHERE id = :s"),
                                 {"s": w.student_id})
                await db.commit()
            stamp = await _stamp(c, w)
            monkeypatch.setattr(embedding_tasks, "_BATCH", 1)
            await embedding_tasks._drain(
                Student, student_service.embedding_text, student_service.build_embedding,
                "profile_embedding", {"ok": 0, "failed": 0, "skipped": 0}, monotonic() + 30,
                options=(selectinload(Student.skills), selectinload(Student.projects)),
            )
            assert (await _student(w.student_id)).embedding_stale_at != datetime(2000, 1, 1, tzinfo=UTC)
            assert await _stamp(c, w) == stamp, "worker yozuvi tahrir versiyasini o'zgartirdi"
            r = await c.patch(url, headers=w.headers, json={"expected_version": stamp, "bio": "ROS"})
            assert r.status_code == 200, r.text
    finally:
        if w is not None:
            await _cleanup(tag, w.student_id)
        await _m16()._purge(tag)


async def test_unchanged_save_does_not_touch_the_row() -> None:
    """Review: o'zgarmagan qiymat (Decimal 3.60 vs 3.6) ham `setattr` qilinib qator
    yangilanardi — boshqa xodimga soxta 412."""
    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        url = f"/admin/students/{w.student_id}"
        async with _client() as c:
            before = (await c.get(url, headers=w.headers)).json()
            assert (await c.patch(url, headers=w.headers,
                                  json={"current_gpa": before["current_gpa"]})).status_code == 200
            assert (await c.get(url, headers=w.headers)).json()["updated_at"] == before["updated_at"]
    finally:
        if w is not None:
            await _cleanup(tag, w.student_id)
        await _m16()._purge(tag)


async def test_employed_without_company_is_422_not_500() -> None:
    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        async with _client() as c:
            r = await c.post(f"/admin/students/{w.student_id}/employment", headers=w.headers,
                             json={"status": "EMPLOYED"})
            assert r.status_code == 422, r.text
    finally:
        if w is not None:
            await _cleanup(tag, w.student_id)
        await _m16()._purge(tag)


async def test_audit_hides_student_values_from_tech_admin() -> None:
    """Review: `student.edit` jurnalida telefon/email/ism qiymatlari bor; texnik admin
    (`CANDIDATE_READ` yo'q) faoliyat jurnalida ularni ko'rardi."""
    import json

    tag = uuid.uuid4().hex[:8]
    w = None
    try:
        w = await _m16()._world(tag)
        head = await _user_headers(tag, UserRole.DEPARTMENT_HEAD)
        admin = await _user_headers(tag, UserRole.SUPER_ADMIN)
        async with _client() as c:
            assert (await c.patch(f"/admin/students/{w.student_id}", headers=w.headers,
                                  json={"phone_number": "+998907776655"})).status_code == 200
            for headers, visible in ((head, True), (admin, False)):
                r = await c.get("/admin/audit", headers=headers, params={"action": "student.edit", "limit": 200})
                assert r.status_code == 200, r.text
                row = next(x for x in r.json() if x["target_id"] == str(w.student_id))
                assert ("+998907776655" in json.dumps(row)) is visible, (visible, row["meta"])
                assert "phone_number" in json.dumps(row["meta"]), "maydon nomi ko'rinib tursin"
    finally:
        if w is not None:
            await _cleanup(tag, w.student_id)
        await _m16()._purge(tag)
