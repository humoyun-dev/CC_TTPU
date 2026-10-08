# Xodim talabani tahrirlaydi — amalga oshirish rejasi

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Koordinator va bo'lim rahbari talaba profilida istalgan maydonni o'z joyida tahrirlaydi; har o'zgarish jurnalda, talabaga bitta umumiy kechiktirilgan xabar.

**Architecture:** Yangi `STUDENT_EDIT` ruxsati; `student_edit_service` (maydonlar, ro'yxatlar, bandlik, reestr qoidasi, xabar yig'ish) va `/admin/students/{id}` ostidagi PATCH/POST/DELETE yo'llari (javob — yangilangan `StaffStudentProfile`). Xabar outbox'da bitta qatorga yig'iladi va `next_attempt_at` bilan 10 daqiqa kechiktiriladi. Admin profil sahifasida `InlineEdit` komponenti.

**Tech Stack:** FastAPI, async SQLAlchemy 2.0, PostgreSQL 16, outbox (Celery beat), React 19 (admin).

**Spec:** `docs/superpowers/specs/2026-10-08-talaba-tahrirlash-design.md`

**Spec'dan ongli farqlar** (5-vazifada spec'ga yoziladi):
1. "Boshqa xodim o'zgartirgan" — **412 Precondition Failed** (409 emas). Sabab: UI 412 da sahifani o'zi yangilaydi, 409 da (band ID/email) esa xodim maydonni tuzatishi kerak — bitta status kod ikki xil xatti-harakatni ajrata olmasdi.
2. Vektor har tahrirda eskirgan deb belgilanadi (faqat "mazmunli maydon"da emas). Sabab: worker matn xeshini tekshiradi (`embedding_tasks._drain`) — matn o'zgarmagan bo'lsa AI chaqirilmaydi; maydonlar ro'yxatini qo'lda yuritish xatoga moyil.
3. Talaba ID o'zgarsa web login ham ergashadi (spec'da yo'q edi). Sabab: login = talaba ID (0017); busiz talaba eski (xato) ID bilan kirishda davom etardi.
4. Bandlikda xodim `employment_surveys.recorded_by` USTUNIGA yoziladi (spec: `answers.recorded_by`). Sabab: ustun allaqachon bor va `survey_service.record(recorded_by=…)` uni to'ldiradi; `answers` da faqat `{"via": "staff"}`.

## Global Constraints

- Kod izohlari, hujjatlar, commit va UI matni **o'zbekcha**; commit: `feat(tahrirlash): … (qaror LG)`.
- Talabaga ohang KS ("siz", "iltimos"); backend `app/locales/*.json` da 3+ katta lotin harfli so'z yo'q (`test_m41`; `GPA` ruxsat).
- Uch til kalitlari bir xil: backend `app/locales/{uz,ru,en}.json`, admin `src/locales/{uz,ru,en}.json`.
- `SUPER_ADMIN` biznes ruxsat olmaydi; yangi `Perm` `MATRIX` da ham (`test_m9`).
- Rozilik yozuvlari, arizalar, hujjatlar TAHRIRLANMAYDI.
- Xabarda maydon NOMLARI bor, QIYMATLAR yo'q.
- Yangi bog'liqlik va migratsiya yo'q.

## Ishga tushirish

```bash
cd backend
printf 'services:\n  redis:\n    ports: !reset []\n  api:\n    ports: !reset []\n' > /tmp/ttpu-override.yml
docker compose -f docker-compose.yml -f /tmp/ttpu-override.yml up -d db redis api
docker compose exec -T api python -m pytest -q tests/test_m59.py
docker compose exec -T api ruff check app tests scripts main.py
```

## Review Focus

1. **Xodim maydonni bo'shatadi** (telefonni o'chiradi) — `null` saqlanadi; majburiy maydon (ism, ID, yo'nalish) bo'shatilmaydi (422) → 2-vazifa testi.
2. **GPA kabi o'nlik son o'zgarmagan holda qayta saqlanadi** (3.40 → 3.4) — jurnalga "o'zgarish" yozilmaydi, xabar ketmaydi → 2-vazifa testi.
3. **Talaba ID boshqa yozilishda takrorlanadi** (`ba-16008` vs `BA16008`) — band deb topiladi (409) → 2-vazifa testi.
4. **Xabar allaqachon yuborilgan, xodim yana tahrirlaydi** — yangi xabar ochiladi, eskisiga qo'shilmaydi → 1-vazifa testi.
5. **Xodim talaba ID'sidagi xatoni tuzatadi** — web login (qaror 0017: login = talaba ID) yangi ID'ga ergashadi; yangi nom boshqa hisobda band bo'lsa eskisi qoladi → 2-vazifa testi (`test_identity_fix_keeps_verified_or_verifies`).

---

### Task 1: Xabar yig'ish — `render` ro'yxati va kechiktirilgan bitta xabar

**Files:**
- Modify: `backend/app/services/outbox_service.py:90-104` (`render`)
- Create: `backend/app/services/student_edit_service.py` (faqat xabar qismi)
- Modify: `backend/app/locales/{uz,ru,en}.json` (`notify.profile_edited`, `field.*`)
- Create: `backend/tests/test_m59.py`

**Interfaces:**
- Produces: `student_edit_service.DIGEST_DELAY: timedelta`;
  `async student_edit_service.notify_profile_edited(db, student: Student, fields: list[str]) -> None`
  (`student.user` yuklangan bo'lishi kerak); `render()` ro'yxat qiymatini tarjima qilib ", " bilan birlashtiradi.

- [ ] **Step 1: Test faylining boshi va testlar**

`backend/tests/test_m59.py`:

```python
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
```

- [ ] **Step 2: Yiqilishini ko'ring**

Run: `docker compose exec -T api python -m pytest -q tests/test_m59.py`
Expected: FAIL — `render` `None` qaytaradi (kalit yo'q), `ModuleNotFoundError: app.services.student_edit_service`.

- [ ] **Step 3: `render` — ro'yxat qiymati**

`backend/app/services/outbox_service.py` — `render` sikli boshida (`i18n_key = _key_of(value)` dan oldin):

```python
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
```

- [ ] **Step 4: Xabar funksiyasi**

`backend/app/services/student_edit_service.py`:

```python
"""Xodim talaba ma'lumotlarini tahrirlaydi (qaror LG).

Har o'zgarish: jurnal (eski → yangi), vektor eskiradi, shaxs maydonlarida
reestr qoidasi, talabaga BITTA umumiy kechiktirilgan xabar — joyida
tahrirlashda har maydon alohida so'rov, alohida xabar bo'lsa talaba
o'nlab xabar olardi.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.enums import NotificationChannel, OutboxStatus
from app.models.event import NotificationOutbox
from app.models.student import Student
from app.services import outbox_service

DIGEST_DELAY = timedelta(minutes=10)
_TEMPLATE = "notify.profile_edited"


async def notify_profile_edited(db: AsyncSession, student: Student, fields: list[str]) -> None:
    """Yuborilmagan xabar bo'lsa unga maydon qo'shadi va yuborishni suradi; bo'lmasa yangisi.

    Qiymatlar YOZILMAYDI — faqat maydon nomlari (talaba tilida, `field.*`).
    """
    user = student.user
    keys = [f"@field.{f}" for f in fields]
    when = datetime.now(UTC) + DIGEST_DELAY
    row = (await db.execute(
        select(NotificationOutbox).where(
            NotificationOutbox.recipient_user_id == user.id,
            NotificationOutbox.template_key == _TEMPLATE,
            NotificationOutbox.status == OutboxStatus.PENDING,
            NotificationOutbox.attempts == 0,
        ).with_for_update().limit(1)
    )).scalar_one_or_none()
    if row is not None:
        row.payload = {**row.payload,
                       "fields": list(dict.fromkeys([*row.payload.get("fields", []), *keys]))}
        row.next_attempt_at = when
        return
    dedup = f"profile_edit:{student.id}:{uuid.uuid4().hex}"
    await outbox_service.enqueue(
        db,
        channel=NotificationChannel.TELEGRAM if user.telegram_id else NotificationChannel.EMAIL,
        recipient_user_id=user.id, template_key=_TEMPLATE, dedup_key=dedup,
        payload={"fields": keys}, language=user.language,
    )
    await db.execute(update(NotificationOutbox)
                     .where(NotificationOutbox.dedup_key == dedup).values(next_attempt_at=when))
```

- [ ] **Step 5: Backend lokallari** (`notify.doc_rejected` qatoridan keyin; uchala faylga)

`uz.json`:
```json
  "notify.profile_edited": "ℹ️ Karyera markazi profilingizdagi ma'lumotlarni yangiladi: {fields}. Agar biror xato bo'lsa, iltimos, Karyera markaziga murojaat qiling.",
  "field.first_name": "ism",
  "field.last_name": "familiya",
  "field.student_id_number": "talaba ID",
  "field.birth_date": "tug'ilgan sana",
  "field.gender": "jins",
  "field.phone_number": "telefon",
  "field.email": "email",
  "field.program_id": "yo'nalish",
  "field.region_id": "hudud",
  "field.course": "kurs",
  "field.graduation_year": "bitiruv yili",
  "field.current_gpa": "GPA",
  "field.language_level": "til darajasi",
  "field.bio": "o'zingiz haqingizda",
  "field.work_mode": "ish turi",
  "field.available_from": "qachondan ishlay olishingiz",
  "field.portfolio_url": "portfolio",
  "field.share_with_employers": "ish beruvchiga ulashish",
  "field.skills": "ko'nikmalar",
  "field.languages": "tillar",
  "field.projects": "loyihalar",
  "field.employment": "bandlik holati",
```
`ru.json`:
```json
  "notify.profile_edited": "ℹ️ Карьерный центр обновил данные вашего профиля: {fields}. Если что-то указано неверно, пожалуйста, обратитесь в Карьерный центр.",
  "field.first_name": "имя",
  "field.last_name": "фамилия",
  "field.student_id_number": "ID студента",
  "field.birth_date": "дата рождения",
  "field.gender": "пол",
  "field.phone_number": "телефон",
  "field.email": "email",
  "field.program_id": "направление",
  "field.region_id": "регион",
  "field.course": "курс",
  "field.graduation_year": "год выпуска",
  "field.current_gpa": "GPA",
  "field.language_level": "уровень языка",
  "field.bio": "о себе",
  "field.work_mode": "формат работы",
  "field.available_from": "с какого числа готовы работать",
  "field.portfolio_url": "портфолио",
  "field.share_with_employers": "передача данных работодателю",
  "field.skills": "навыки",
  "field.languages": "языки",
  "field.projects": "проекты",
  "field.employment": "статус занятости",
```
`en.json`:
```json
  "notify.profile_edited": "ℹ️ The Career Centre has updated your profile: {fields}. If anything is wrong, please contact the Career Centre.",
  "field.first_name": "first name",
  "field.last_name": "last name",
  "field.student_id_number": "student ID",
  "field.birth_date": "date of birth",
  "field.gender": "gender",
  "field.phone_number": "phone",
  "field.email": "email",
  "field.program_id": "programme",
  "field.region_id": "region",
  "field.course": "year of study",
  "field.graduation_year": "graduation year",
  "field.current_gpa": "GPA",
  "field.language_level": "language level",
  "field.bio": "about you",
  "field.work_mode": "work mode",
  "field.available_from": "available from",
  "field.portfolio_url": "portfolio",
  "field.share_with_employers": "sharing with employers",
  "field.skills": "skills",
  "field.languages": "languages",
  "field.projects": "projects",
  "field.employment": "employment status",
```

- [ ] **Step 6: Testlar**

Run: `docker compose exec -T api python -m pytest -q tests/test_m59.py tests/test_m41.py tests/test_m43.py`
Expected: hammasi PASS (`test_m43` — outbox render testlari, `test_m41` — KS va paritet).

- [ ] **Step 7: Commit**

```bash
git add backend/app/services/outbox_service.py backend/app/services/student_edit_service.py backend/app/locales backend/tests/test_m59.py
git commit -m "feat(tahrirlash): talabaga bitta kechiktirilgan xabar — o'zgargan maydonlar ro'yxati (qaror LG)"
```

---

### Task 2: Ruxsat va asosiy maydonlar — `PATCH /admin/students/{id}`

**Files:**
- Modify: `backend/app/core/permissions.py` (`Perm`, `MATRIX`)
- Create: `backend/app/schemas/student_edit.py`
- Modify: `backend/app/services/student_edit_service.py` (`edit_fields` va yordamchilar)
- Create: `backend/app/api/v1/endpoints/student_edit.py`
- Modify: `backend/app/api/v1/api.py`
- Modify: `backend/app/locales/{uz,ru,en}.json` (`staff.*` xatolar)
- Test: `backend/tests/test_m59.py`

**Interfaces:**
- Consumes: `notify_profile_edited` (Task 1).
- Produces: `Perm.STUDENT_EDIT`; `schemas.student_edit.StaffStudentPatch`;
  `async student_edit_service.edit_fields(db, student_id, payload, actor) -> Student`;
  `async student_edit_service.load(db, student_id, lang) -> Student` (FOR UPDATE, `user`/`skills`/`languages`/`projects` yuklangan);
  `student_edit_service.jsonable(v)`; endpoint router `student_edit.router` (prefiks `/admin/students`), javob — `StaffStudentProfile`.

- [ ] **Step 1: Yiqiladigan testlar**

`backend/tests/test_m59.py` oxiriga:

```python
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
    return r.json()["updated_at"]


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
                "expected_updated_at": await _stamp(c, w),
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
            r = await c.patch(url, headers=w.headers, json={"expected_updated_at": stamp, "bio": "x"})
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
```

- [ ] **Step 2: Yiqilishini ko'ring**

Run: `docker compose exec -T api python -m pytest -q tests/test_m59.py -k "only_officer or saves or rejects or identity"`
Expected: FAIL — `PATCH` 405 (yo'l yo'q), `updated_at` profilda yo'q (`KeyError`).

- [ ] **Step 3: Ruxsat**

`backend/app/core/permissions.py` — `Perm` ichida `KNOWLEDGE_ASK` dan keyin:

```python
    STUDENT_EDIT = "STUDENT_EDIT"              # talaba ma'lumotlarini tahrirlash (qaror LG)
```

`MATRIX` oxiriga:

```python
    Perm.STUDENT_EDIT: frozenset({_OFFICER, _HEAD}),
```

- [ ] **Step 4: Sxema**

`backend/app/schemas/student_edit.py`:

```python
"""Xodim tahriri (qaror LG) — kiruvchi ma'lumotlar."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.enums import CEFRLevel, EmploymentStatus, Gender, WorkMode
from app.schemas.student import ProjectIn


class StaffStudentPatch(BaseModel):
    """Faqat yuborilgan maydonlar o'zgaradi; `null` — maydonni bo'shatish."""

    model_config = ConfigDict(extra="forbid")

    # Talaba qatorining oxirgi `updated_at` i — boshqa xodim o'zgartirgan bo'lsa 412.
    expected_updated_at: datetime | None = None
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    student_id_number: str | None = Field(default=None, max_length=50)
    birth_date: date | None = None
    gender: Gender | None = None
    phone_number: str | None = Field(default=None, max_length=20)
    email: EmailStr | None = None
    program_id: uuid.UUID | None = None
    region_id: uuid.UUID | None = None
    course: int | None = Field(default=None, ge=1, le=5)   # 5 = bitirgan
    graduation_year: int | None = Field(default=None, ge=2000, le=2100)
    current_gpa: float | None = Field(default=None, ge=0, le=5.0)
    language_level: CEFRLevel | None = None
    bio: str | None = Field(default=None, max_length=4000)
    work_mode: WorkMode | None = None
    available_from: date | None = None
    portfolio_url: str | None = Field(default=None, max_length=500)
    share_with_employers: bool | None = None

    @field_validator("student_id_number")
    @classmethod
    def _id_shape(cls, v: str | None) -> str | None:
        from app.services.registry_service import is_valid_student_id

        if v is not None and not is_valid_student_id(v.strip()):
            raise ValueError("Talaba ID noto'g'ri: bo'shliqsiz, harf va raqamlar (masalan BA16008)")
        return v.strip() if v is not None else v


class StaffSkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    verified: bool = False


class StaffSkillPatch(BaseModel):
    verified: bool


class StaffLanguageIn(BaseModel):
    code: str = Field(min_length=2, max_length=8)
    level: CEFRLevel
    verified: bool = False


class StaffLanguagePatch(BaseModel):
    level: CEFRLevel | None = None
    verified: bool | None = None


class StaffProjectPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    url: str | None = Field(default=None, max_length=500)
    skills: list[str] | None = Field(default=None, max_length=30)


class StaffEmploymentIn(BaseModel):
    status: EmploymentStatus
    company_name: str | None = Field(default=None, max_length=255)
    position: str | None = Field(default=None, max_length=255)


__all__ = [
    "StaffStudentPatch", "StaffSkillIn", "StaffSkillPatch", "StaffLanguageIn",
    "StaffLanguagePatch", "ProjectIn", "StaffProjectPatch", "StaffEmploymentIn",
]
```

- [ ] **Step 5: Xizmat — `edit_fields`**

`backend/app/services/student_edit_service.py` — importlarni kengaytiring:

```python
from decimal import Decimal
from enum import Enum

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import selectinload

from app.core import audit
from app.core.i18n import t
from app.models.catalog import CatalogItem
from app.models.enums import CatalogItemType
from app.models.user import User
from app.schemas.student_edit import StaffStudentPatch
from app.services import registry_service, student_service
```

(`datetime` importiga `date` qo'shing: `from datetime import UTC, date, datetime, timedelta`.)
Fayl oxiriga:

```python
# ── Asosiy maydonlar ────────────────────────────────────────────────────

IDENTITY = frozenset({"first_name", "last_name", "student_id_number", "birth_date"})
REQUIRED = frozenset({"first_name", "last_name", "student_id_number", "program_id"})


def jsonable(v):
    """Jurnal va solishtirish uchun: enum/sana/uuid/Decimal -> JSON qiymat."""
    if isinstance(v, Enum):
        return v.value
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, Decimal):
        return float(v)
    return v


def _err(status: int, key: str, lang: str) -> HTTPException:
    return HTTPException(status_code=status, detail=t(key, lang))


async def load(db: AsyncSession, student_id: uuid.UUID, lang: str) -> Student:
    """Qator BLOKLANADI (`FOR UPDATE`) — bir vaqtdagi ikki tahrir navbat bilan."""
    st = (await db.execute(
        select(Student)
        .options(selectinload(Student.user), selectinload(Student.skills),
                 selectinload(Student.languages), selectinload(Student.projects))
        .where(Student.id == student_id).with_for_update(of=Student)
    )).scalar_one_or_none()
    if st is None:
        raise _err(404, "student.not_found", lang)
    if st.archived_at is not None:
        raise _err(409, "staff.student_archived", lang)
    return st


async def _catalog_ok(db: AsyncSession, item_id: uuid.UUID, kind: CatalogItemType) -> bool:
    return (await db.execute(select(CatalogItem.id).where(
        CatalogItem.id == item_id, CatalogItem.type == kind, CatalogItem.is_active.is_(True)
    ))).scalar_one_or_none() is not None


async def _after_identity_change(db: AsyncSession, st: Student, actor: User) -> None:
    """Tasdiqlangan talaba tasdiqlangan qoladi — xodim kafolat beradi (imlo tuzatish
    bot menyusini yopmasin). Tasdiqlanmagan bo'lsa reestr bilan qayta solishtiriladi."""
    if st.registry_matched_at is not None:
        st.registry_verified_by = actor.id
        return
    match = await registry_service.lookup(
        db, st.student_id_number, first_name=st.first_name, last_name=st.last_name,
        birth_date=st.birth_date,
    )
    student_service.apply_registry_match(st, match)


async def changed(db: AsyncSession, st: Student, actor: User, fields: list[str],
                  action: str, meta: dict) -> None:
    """Har tahrirdan keyingi umumiy yon ta'sirlar: vektor, jurnal, xabar."""
    student_service.refresh_embedding(st)   # matn o'zgarmagan bo'lsa worker AI'ga chiqmaydi
    audit.record(db, action=action, actor=actor, target_type="student", target_id=st.id, meta=meta)
    await notify_profile_edited(db, st, fields)
    await db.flush()


async def edit_fields(db: AsyncSession, student_id: uuid.UUID, payload: StaffStudentPatch,
                      actor: User) -> Student:
    lang = actor.language.value
    data = payload.model_dump(exclude_unset=True)
    expected = data.pop("expected_updated_at", None)
    for k, v in list(data.items()):
        if type(v) is str:   # str-enum (Gender, WorkMode) emas — ular enum bo'lib qolsin
            data[k] = v.strip() or None
    if any(k in REQUIRED and data[k] is None for k in data):
        raise _err(422, "staff.field_required", lang)
    st = await load(db, student_id, lang)
    if expected is not None and st.updated_at != expected:
        raise _err(412, "staff.student_stale", lang)
    user = st.user
    changes: dict[str, list] = {}

    def note(field: str, old, new) -> None:
        if jsonable(old) != jsonable(new):
            changes[field] = [jsonable(old), jsonable(new)]

    if "student_id_number" in data:
        new = data.pop("student_id_number")
        if registry_service.normalize_id(new) != registry_service.normalize_id(st.student_id_number):
            taken = (await db.execute(select(Student.id).where(
                registry_service.same_id(Student.student_id_number, new), Student.id != st.id
            ))).first()
            if taken:
                raise _err(409, "staff.student_id_taken", lang)
        # Web login = talaba ID (0017): eski ID'dan olingan login yangisiga
        # ergashadi; yangi nom boshqa hisobda band bo'lsa eskisi qoladi.
        old_login = registry_service.normalize_id(st.student_id_number).lower()
        new_login = registry_service.normalize_id(new).lower()[:50]
        if user.username == old_login and new_login != old_login and not (await db.execute(
                select(User.id).where(User.username == new_login))).first():
            user.username = new_login
        note("student_id_number", st.student_id_number, new)
        st.student_id_number = new
    if "email" in data:
        new = (data.pop("email") or "").lower() or None
        if new and (await db.execute(select(User.id).where(
                func.lower(User.corporate_email) == new, User.id != user.id))).first():
            raise _err(409, "staff.email_taken", lang)
        if new != user.corporate_email:
            note("email", user.corporate_email, new)
            user.corporate_email, user.email_verified = new, False
    for key, kind in (("program_id", CatalogItemType.PROGRAM), ("region_id", CatalogItemType.REGION)):
        if data.get(key) is not None and not await _catalog_ok(db, data[key], kind):
            raise _err(422, "staff.catalog_invalid", lang)
    if "course" in data:
        new = data.pop("course")
        note("course", st.course_year, new)
        st.course_year = new
    for field, new in data.items():
        note(field, getattr(st, field), new)
        setattr(st, field, new)

    if not changes:
        return st
    if IDENTITY & changes.keys():
        await _after_identity_change(db, st, actor)
    await changed(db, st, actor, list(changes), "student.edit", {"changes": changes})
    return st
```

`student_service.refresh_embedding` — ochiq nom (`student_service.py:131`, `_refresh_embedding` ga
teng); `registry_service.normalize_id` va `same_id` mavjud.

- [ ] **Step 6: Endpoint**

`backend/app/api/v1/endpoints/student_edit.py`:

```python
"""Xodim talaba ma'lumotlarini tahrirlaydi (qaror LG) — `/admin/students/{id}`."""
from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.permissions import Perm, require_perm
from app.models.user import User
from app.schemas.student_admin import StaffStudentProfile
from app.schemas.student_edit import StaffStudentPatch
from app.services import student_edit_service, student_service

router = APIRouter()

DB = Annotated[AsyncSession, Depends(get_db)]
Editor = Annotated[User, Depends(require_perm(Perm.STUDENT_EDIT))]


@router.patch("/{student_id}", response_model=StaffStudentProfile)
async def edit_student(student_id: uuid.UUID, payload: StaffStudentPatch, user: Editor, db: DB) -> dict:
    await student_edit_service.edit_fields(db, student_id, payload, user)
    return await student_service.staff_profile(db, student_id)
```

`backend/app/api/v1/api.py` — importga `student_edit,` (alifbo: `staff` dan keyin) va `admin.router`
qatoridan OLDIN:

```python
api_router.include_router(student_edit.router, prefix="/admin/students", tags=["student-edit"])
```

`StaffStudentProfile` javobiga `updated_at` kerak (testlar `_stamp` bilan o'qiydi) — bu va boshqa profil
maydonlari 4-vazifada; hozir `backend/app/schemas/student_admin.py` dagi `StaffStudentProfile` ga
`updated_at: datetime`, `bio: str | None = None`, `work_mode: str | None = None`,
`available_from: date | None = None`, `portfolio_url: str | None = None` qo'shing va
`student_service.staff_profile` qaytaradigan dict'ga (`"created_at"` dan keyin):

```python
        "updated_at": student.updated_at,
        "bio": student.bio,
        "work_mode": student.work_mode.value if student.work_mode else None,
        "available_from": student.available_from,
        "portfolio_url": student.portfolio_url,
```

- [ ] **Step 7: Backend lokallari** (`staff.*`, uchala faylga; `field.employment` dan keyin)

`uz.json`:
```json
  "staff.student_stale": "Bu ma'lumotni boshqa xodim hozirgina o'zgartirdi. Sahifa yangilandi — iltimos, qayta ko'rib chiqing.",
  "staff.student_id_taken": "Bu talaba ID boshqa talabaga tegishli.",
  "staff.email_taken": "Bu email boshqa foydalanuvchiga tegishli.",
  "staff.student_archived": "Talaba arxivda — tahrirlashdan oldin uni arxivdan chiqaring.",
  "staff.catalog_invalid": "Tanlangan qiymat katalogda yo'q yoki faol emas.",
  "staff.field_required": "Bu maydonni bo'sh qoldirib bo'lmaydi.",
  "staff.skill_exists": "Bu ko'nikma profilda allaqachon bor.",
  "staff.language_exists": "Bu til profilda allaqachon bor.",
  "staff.item_not_found": "Element topilmadi — sahifani yangilang.",
```
`ru.json`:
```json
  "staff.student_stale": "Эти данные только что изменил другой сотрудник. Страница обновлена — пожалуйста, проверьте ещё раз.",
  "staff.student_id_taken": "Этот ID принадлежит другому студенту.",
  "staff.email_taken": "Этот email принадлежит другому пользователю.",
  "staff.student_archived": "Студент в архиве — перед изменением верните его из архива.",
  "staff.catalog_invalid": "Выбранного значения нет в каталоге или оно неактивно.",
  "staff.field_required": "Это поле нельзя оставить пустым.",
  "staff.skill_exists": "Этот навык уже есть в профиле.",
  "staff.language_exists": "Этот язык уже есть в профиле.",
  "staff.item_not_found": "Элемент не найден — обновите страницу.",
```
`en.json`:
```json
  "staff.student_stale": "Another staff member has just changed this data. The page has been refreshed — please check again.",
  "staff.student_id_taken": "This student ID belongs to another student.",
  "staff.email_taken": "This email belongs to another user.",
  "staff.student_archived": "The student is archived — restore them before editing.",
  "staff.catalog_invalid": "The selected value is not in the catalogue or is inactive.",
  "staff.field_required": "This field cannot be left empty.",
  "staff.skill_exists": "This skill is already in the profile.",
  "staff.language_exists": "This language is already in the profile.",
  "staff.item_not_found": "Item not found — please refresh the page.",
```

- [ ] **Step 8: Testlar**

Run: `docker compose exec -T api python -m pytest -q tests/test_m59.py tests/test_m9.py tests/test_m41.py`
Expected: hammasi PASS

- [ ] **Step 9: Commit**

```bash
git add backend/app/core/permissions.py backend/app/schemas/student_edit.py backend/app/schemas/student_admin.py \
  backend/app/services/student_edit_service.py backend/app/services/student_service.py \
  backend/app/api/v1/endpoints/student_edit.py backend/app/api/v1/api.py backend/app/locales backend/tests/test_m59.py
git commit -m "feat(tahrirlash): xodim talabaning asosiy maydonlarini tahrirlaydi — jurnal, reestr, 412 (qaror LG)"
```

---

### Task 3: Ro'yxatlar va bandlik holati

**Files:**
- Modify: `backend/app/services/student_edit_service.py` (ko'nikma, til, loyiha, bandlik)
- Modify: `backend/app/api/v1/endpoints/student_edit.py`
- Test: `backend/tests/test_m59.py`

**Interfaces:**
- Consumes: `load`, `changed`, `_err` (Task 2); `notify_profile_edited` (Task 1).
- Produces (har biri `Student` qaytaradi): `add_skill(db, sid, StaffSkillIn, actor)`,
  `set_skill(db, sid, item_id, StaffSkillPatch, actor)`, `remove_skill(db, sid, item_id, actor)`;
  `add_language`, `set_language`, `remove_language`; `add_project(db, sid, ProjectIn, actor)`,
  `set_project(db, sid, item_id, StaffProjectPatch, actor)`, `remove_project`;
  `record_employment(db, sid, StaffEmploymentIn, actor)`. Endpointlar:
  `POST/PATCH/DELETE /admin/students/{id}/skills[/{item_id}]`, `…/languages[/{item_id}]`,
  `…/projects[/{item_id}]`, `POST …/employment`.

- [ ] **Step 1: Yiqiladigan testlar**

`backend/tests/test_m59.py` oxiriga:

```python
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
```

- [ ] **Step 2: Yiqilishini ko'ring**

Run: `docker compose exec -T api python -m pytest -q tests/test_m59.py -k skills_languages`
Expected: FAIL — `POST …/skills` 404/405; profilda `projects` yo'q.

- [ ] **Step 3: Profil — id'lar va loyihalar**

`backend/app/services/student_service.py` — `staff_profile` so'rovida `selectinload(Student.languages),`
dan keyin `selectinload(Student.projects),`; `"skills"` va `"languages"` elementlariga `"id"`:

```python
        "skills": [
            {"id": s.id, "name": s.skill_name, "verified": s.is_verified, "source": s.source}
            for s in student.skills
        ],
        "languages": [
            {"id": x.id, "code": x.language_code, "level": x.level.value, "verified": x.is_verified}
            for x in student.languages
        ],
        "projects": [
            {"id": p.id, "title": p.title, "description": p.description, "url": p.url,
             "skills": list(p.skills)}
            for p in student.projects
        ],
```

`backend/app/schemas/student_admin.py` — `StaffStudentProfile` ga `projects: list[dict[str, Any]] = []`.

- [ ] **Step 4: Xizmat — ro'yxatlar va bandlik**

`backend/app/services/student_edit_service.py` importlariga:

```python
from app.models.enums import SkillSource, SurveySource
from app.models.student import StudentLanguage, StudentProject, StudentSkill
from app.schemas.student_edit import (
    ProjectIn,
    StaffEmploymentIn,
    StaffLanguageIn,
    StaffLanguagePatch,
    StaffProjectPatch,
    StaffSkillIn,
    StaffSkillPatch,
)
from app.schemas.survey import SurveyIn
from app.services import skill_catalog, survey_service
```

(`from app.schemas.student_edit import StaffStudentPatch` bilan birlashtiring.) Fayl oxiriga:

```python
# ── Ro'yxatlar ──────────────────────────────────────────────────────────

def _find(items, item_id, lang: str):
    found = next((x for x in items if x.id == item_id), None)
    if found is None:
        raise _err(404, "staff.item_not_found", lang)
    return found


async def add_skill(db, student_id, payload: StaffSkillIn, actor: User) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    name = skill_catalog.canonical(payload.name, await skill_catalog.alias_map(db))[:100]
    if any(skill_catalog.key(s.skill_name) == skill_catalog.key(name) for s in st.skills):
        raise _err(409, "staff.skill_exists", lang)
    st.skills.append(StudentSkill(skill_name=name, proficiency_level="—",
                                  is_verified=payload.verified, source=SkillSource.STAFF.value))
    await changed(db, st, actor, ["skills"], "student.skill_add",
                  {"name": name, "verified": payload.verified})
    return st


async def set_skill(db, student_id, item_id, payload: StaffSkillPatch, actor: User) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    skill = _find(st.skills, item_id, lang)
    skill.is_verified = payload.verified
    await changed(db, st, actor, ["skills"], "student.skill_verify",
                  {"name": skill.skill_name, "verified": payload.verified})
    return st


async def remove_skill(db, student_id, item_id, actor: User) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    skill = _find(st.skills, item_id, lang)
    st.skills.remove(skill)
    await changed(db, st, actor, ["skills"], "student.skill_remove", {"name": skill.skill_name})
    return st


async def add_language(db, student_id, payload: StaffLanguageIn, actor: User) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    code = payload.code.strip().lower()
    if any(x.language_code == code for x in st.languages):
        raise _err(409, "staff.language_exists", lang)
    st.languages.append(StudentLanguage(language_code=code, level=payload.level,
                                        is_verified=payload.verified))
    await changed(db, st, actor, ["languages"], "student.language_add",
                  {"code": code, "level": payload.level.value})
    return st


async def set_language(db, student_id, item_id, payload: StaffLanguagePatch, actor: User) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    row = _find(st.languages, item_id, lang)
    meta = {"code": row.language_code}
    if payload.level is not None:
        meta["level"] = [row.level.value, payload.level.value]
        row.level = payload.level
    if payload.verified is not None:
        meta["verified"] = payload.verified
        row.is_verified = payload.verified
    await changed(db, st, actor, ["languages"], "student.language_edit", meta)
    return st


async def remove_language(db, student_id, item_id, actor: User) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    row = _find(st.languages, item_id, lang)
    st.languages.remove(row)
    await changed(db, st, actor, ["languages"], "student.language_remove", {"code": row.language_code})
    return st


async def add_project(db, student_id, payload: ProjectIn, actor: User) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    data = payload.model_dump()
    data["skills"] = await skill_catalog.normalize(db, data["skills"])
    data["title"] = data["title"].strip()
    st.projects.append(StudentProject(**data))
    await changed(db, st, actor, ["projects"], "student.project_add", {"title": data["title"]})
    return st


async def set_project(db, student_id, item_id, payload: StaffProjectPatch, actor: User) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    project = _find(st.projects, item_id, lang)
    data = payload.model_dump(exclude_unset=True)
    if "skills" in data and data["skills"] is not None:
        data["skills"] = await skill_catalog.normalize(db, data["skills"])
    if data.get("title") is not None:
        data["title"] = data["title"].strip()
    for k, v in data.items():
        setattr(project, k, v)
    await changed(db, st, actor, ["projects"], "student.project_edit",
                  {"title": project.title, "fields": sorted(data)})
    return st


async def remove_project(db, student_id, item_id, actor: User) -> Student:
    lang = actor.language.value
    st = await load(db, student_id, lang)
    project = _find(st.projects, item_id, lang)
    st.projects.remove(project)
    await changed(db, st, actor, ["projects"], "student.project_remove", {"title": project.title})
    return st


# ── Bandlik holati ──────────────────────────────────────────────────────

async def record_employment(db, student_id, payload: StaffEmploymentIn, actor: User) -> Student:
    """Yangi holat — `SURVEY` manbasi, `recorded_by` xodim (hisobotlar o'zi bildirgandan
    ajratadi, qaror LA o'zgarmaydi). Eski holatlar tarix bo'lib qoladi."""
    st = await load(db, student_id, actor.language.value)
    await survey_service.record(
        db, st.id,
        SurveyIn(status=payload.status, company_name=payload.company_name,
                 position=payload.position, answers={"via": "staff"}),
        source=SurveySource.SURVEY, recorded_by=actor.id,
    )
    await changed(db, st, actor, ["employment"], "student.employment",
                  {"status": payload.status.value, "company_name": payload.company_name})
    return st
```

- [ ] **Step 5: Endpointlar**

`backend/app/api/v1/endpoints/student_edit.py` — importga sxemalar:

```python
from app.schemas.student_edit import (
    ProjectIn,
    StaffEmploymentIn,
    StaffLanguageIn,
    StaffLanguagePatch,
    StaffProjectPatch,
    StaffSkillIn,
    StaffSkillPatch,
    StaffStudentPatch,
)
```

va fayl oxiriga:

```python
async def _profile(db, student_id) -> dict:
    return await student_service.staff_profile(db, student_id)


@router.post("/{student_id}/skills", response_model=StaffStudentProfile)
async def add_skill(student_id: uuid.UUID, payload: StaffSkillIn, user: Editor, db: DB) -> dict:
    await student_edit_service.add_skill(db, student_id, payload, user)
    return await _profile(db, student_id)


@router.patch("/{student_id}/skills/{item_id}", response_model=StaffStudentProfile)
async def set_skill(student_id: uuid.UUID, item_id: uuid.UUID, payload: StaffSkillPatch,
                    user: Editor, db: DB) -> dict:
    await student_edit_service.set_skill(db, student_id, item_id, payload, user)
    return await _profile(db, student_id)


@router.delete("/{student_id}/skills/{item_id}", response_model=StaffStudentProfile)
async def remove_skill(student_id: uuid.UUID, item_id: uuid.UUID, user: Editor, db: DB) -> dict:
    await student_edit_service.remove_skill(db, student_id, item_id, user)
    return await _profile(db, student_id)


@router.post("/{student_id}/languages", response_model=StaffStudentProfile)
async def add_language(student_id: uuid.UUID, payload: StaffLanguageIn, user: Editor, db: DB) -> dict:
    await student_edit_service.add_language(db, student_id, payload, user)
    return await _profile(db, student_id)


@router.patch("/{student_id}/languages/{item_id}", response_model=StaffStudentProfile)
async def set_language(student_id: uuid.UUID, item_id: uuid.UUID, payload: StaffLanguagePatch,
                       user: Editor, db: DB) -> dict:
    await student_edit_service.set_language(db, student_id, item_id, payload, user)
    return await _profile(db, student_id)


@router.delete("/{student_id}/languages/{item_id}", response_model=StaffStudentProfile)
async def remove_language(student_id: uuid.UUID, item_id: uuid.UUID, user: Editor, db: DB) -> dict:
    await student_edit_service.remove_language(db, student_id, item_id, user)
    return await _profile(db, student_id)


@router.post("/{student_id}/projects", response_model=StaffStudentProfile)
async def add_project(student_id: uuid.UUID, payload: ProjectIn, user: Editor, db: DB) -> dict:
    await student_edit_service.add_project(db, student_id, payload, user)
    return await _profile(db, student_id)


@router.patch("/{student_id}/projects/{item_id}", response_model=StaffStudentProfile)
async def set_project(student_id: uuid.UUID, item_id: uuid.UUID, payload: StaffProjectPatch,
                      user: Editor, db: DB) -> dict:
    await student_edit_service.set_project(db, student_id, item_id, payload, user)
    return await _profile(db, student_id)


@router.delete("/{student_id}/projects/{item_id}", response_model=StaffStudentProfile)
async def remove_project(student_id: uuid.UUID, item_id: uuid.UUID, user: Editor, db: DB) -> dict:
    await student_edit_service.remove_project(db, student_id, item_id, user)
    return await _profile(db, student_id)


@router.post("/{student_id}/employment", response_model=StaffStudentProfile)
async def record_employment(student_id: uuid.UUID, payload: StaffEmploymentIn, user: Editor, db: DB) -> dict:
    await student_edit_service.record_employment(db, student_id, payload, user)
    return await _profile(db, student_id)
```

- [ ] **Step 6: Testlar**

Run: `docker compose exec -T api python -m pytest -q tests/test_m59.py tests/test_m58.py`
Expected: hammasi PASS (`test_m58` — `staff_profile` o'zgarishi xotira kartasini buzmasin).

- [ ] **Step 7: Commit**

```bash
git add backend/app/services/student_edit_service.py backend/app/services/student_service.py \
  backend/app/schemas/student_admin.py backend/app/api/v1/endpoints/student_edit.py backend/tests/test_m59.py
git commit -m "feat(tahrirlash): ko'nikmalar, tillar, loyihalar va bandlik holatini tahrirlash (qaror LG)"
```

---

### Task 4: Admin UI — joyida tahrirlash

**Files:**
- Create: `admin/src/components/InlineEdit.tsx`
- Create: `admin/src/lib/apiStudentEdit.ts`
- Modify: `admin/src/lib/api.ts` (`StaffStudentProfile` tipi)
- Modify: `admin/src/pages/StudentProfile.tsx`
- Modify: `admin/src/locales/{uz,ru,en}.json`

**Interfaces:**
- Consumes: Task 2–3 endpointlari; javob — `StaffStudentProfile` (yangi maydonlar: `updated_at`, `bio`,
  `work_mode`, `available_from`, `portfolio_url`, `skills[].id`, `languages[].id`, `projects`).

- [ ] **Step 1: Tip**

`admin/src/lib/api.ts` — `StaffStudentProfile` tipida `skills` va `languages` ni almashtiring va qo'shing:

```ts
  skills: { id: string; name: string; verified: boolean; source: string | null }[];
  languages: { id: string; code: string; level: string; verified: boolean }[];
  projects: { id: string; title: string; description: string | null; url: string | null; skills: string[] }[];
  updated_at: string;
  bio: string | null;
  work_mode: string | null;
  available_from: string | null;
  portfolio_url: string | null;
```

- [ ] **Step 2: API moduli**

`admin/src/lib/apiStudentEdit.ts`:

```ts
import { req, type StaffStudentProfile } from "./api";

/** Xodim talabani tahrirlaydi (qaror LG) — har javob yangilangan profil. */
const base = (id: string) => `/admin/students/${id}`;
const send = (method: string, body?: unknown) =>
  body === undefined ? { method } : { method, body: JSON.stringify(body) };
type P = Promise<StaffStudentProfile>;

export const studentEditApi = {
  patch: (id: string, fields: Record<string, unknown>, expected: string): P =>
    req(base(id), send("PATCH", { ...fields, expected_updated_at: expected })),
  addSkill: (id: string, name: string, verified: boolean): P =>
    req(`${base(id)}/skills`, send("POST", { name, verified })),
  setSkill: (id: string, skillId: string, verified: boolean): P =>
    req(`${base(id)}/skills/${skillId}`, send("PATCH", { verified })),
  removeSkill: (id: string, skillId: string): P => req(`${base(id)}/skills/${skillId}`, send("DELETE")),
  addLanguage: (id: string, code: string, level: string): P =>
    req(`${base(id)}/languages`, send("POST", { code, level })),
  setLanguage: (id: string, langId: string, body: { level?: string; verified?: boolean }): P =>
    req(`${base(id)}/languages/${langId}`, send("PATCH", body)),
  removeLanguage: (id: string, langId: string): P => req(`${base(id)}/languages/${langId}`, send("DELETE")),
  addProject: (id: string, title: string): P => req(`${base(id)}/projects`, send("POST", { title, skills: [] })),
  patchProject: (id: string, projectId: string, body: Record<string, unknown>): P =>
    req(`${base(id)}/projects/${projectId}`, send("PATCH", body)),
  removeProject: (id: string, projectId: string): P => req(`${base(id)}/projects/${projectId}`, send("DELETE")),
  employment: (id: string, status: string, company_name: string, position: string): P =>
    req(`${base(id)}/employment`, send("POST", {
      status, company_name: company_name || null, position: position || null,
    })),
};
```

- [ ] **Step 3: `InlineEdit` komponenti**

`admin/src/components/InlineEdit.tsx`:

```tsx
import { useState, type KeyboardEvent, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Check, Pencil, X } from "lucide-react";
import { errorText } from "@/lib/api";
import { Input, Select, Textarea } from "@/components/ui/input";

export type EditKind =
  | { type: "text" | "date" | "email" | "url" }
  | { type: "number"; step?: string; min?: number; max?: number }
  | { type: "textarea" }
  | { type: "select"; options: { value: string; label: string }[]; allowEmpty?: boolean };

/**
 * Joyida tahrirlash (qaror LG): qiymat + qalam; bosilganda o'sha joyda maydon.
 * Enter/✓ — saqlash, Esc/✕ — bekor. Xato maydon tagida qoladi (toast emas):
 * xodim nimani tuzatishni ko'rib turishi kerak.
 */
export function InlineEdit({
  display,
  value,
  kind,
  editable = true,
  label,
  hint,
  onSave,
}: {
  display: ReactNode;
  value: string;
  kind: EditKind;
  editable?: boolean;
  label: string;
  hint?: string;
  onSave: (v: string) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(value);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  if (!editable) return <>{display}</>;
  if (!editing)
    return (
      <span className="group inline-flex items-center gap-1.5">
        {display}
        <button
          type="button"
          aria-label={`${t("edit.edit")}: ${label}`}
          className="text-muted-foreground opacity-0 hover:text-foreground focus:opacity-100 group-hover:opacity-100"
          onClick={() => {
            setDraft(value);
            setErr("");
            setEditing(true);
          }}
        >
          <Pencil className="size-3.5" />
        </button>
      </span>
    );

  const save = async () => {
    setBusy(true);
    setErr("");
    try {
      await onSave(draft);
      setEditing(false);
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.key === "Escape") setEditing(false);
    if (e.key === "Enter" && kind.type !== "textarea") {
      e.preventDefault();
      void save();
    }
  };
  const common = { value: draft, autoFocus: true, disabled: busy, onKeyDown: onKey, "aria-label": label };
  const field =
    kind.type === "select" ? (
      <Select {...common} onChange={(e) => setDraft(e.target.value)}>
        {kind.allowEmpty && <option value="">—</option>}
        {kind.options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </Select>
    ) : kind.type === "textarea" ? (
      <Textarea {...common} rows={3} onChange={(e) => setDraft(e.target.value)} />
    ) : (
      <Input
        {...common}
        type={kind.type}
        step={kind.type === "number" ? kind.step : undefined}
        min={kind.type === "number" ? kind.min : undefined}
        max={kind.type === "number" ? kind.max : undefined}
        onChange={(e) => setDraft(e.target.value)}
      />
    );
  return (
    <span className="block space-y-1">
      <span className="flex items-center gap-1.5">
        {field}
        <button type="button" aria-label={t("edit.save")} disabled={busy} onClick={() => void save()}
          className="text-emerald-600 hover:text-emerald-700">
          <Check className="size-4" />
        </button>
        <button type="button" aria-label={t("edit.cancel")} disabled={busy} onClick={() => setEditing(false)}
          className="text-muted-foreground hover:text-foreground">
          <X className="size-4" />
        </button>
      </span>
      {hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
      {err && <span className="block text-xs text-destructive">{err}</span>}
    </span>
  );
}
```

- [ ] **Step 4: Profil sahifasi**

`admin/src/pages/StudentProfile.tsx`:

1. Importlar: `import { ApiError } from "@/lib/api";` (mavjud `api, catalogLabel, …` importiga qo'shing),
   `import { InlineEdit, type EditKind } from "@/components/InlineEdit";`, `import { studentEditApi } from "@/lib/apiStudentEdit";`,
   `lucide-react` importiga `Plus`.

2. `const canReview = …` dan keyin (hook — erta `return` lardan OLDIN bo'lishi shart):

```tsx
  const canEdit = perms.includes("STUDENT_EDIT");
  const { data: catalogs } = useApi(
    () => (canEdit ? Promise.all([api.programs(), api.regions(), api.skills()]) : Promise.resolve(null)),
    [canEdit],
  );
```

   Va `if (loading) {` → `if (loading && !p) {` — `reload()` eski ma'lumotni yangisi kelguncha
   saqlaydi (`useApi` izohi); busiz har joyida saqlash butun sahifani skeletonga almashtirardi.

3. `const run = …` dan keyin (sahifa holati javobdan emas, `reload()` dan — yagona manba):

```tsx
  /** Bitta yoki bir nechta maydon. 412 — boshqa xodim o'zgartirgan: sahifa yangilanadi. */
  const patch = async (fields: Record<string, unknown>) => {
    try {
      await studentEditApi.patch(p.id, fields, p.updated_at);
      toast.success(t("edit.saved"));
      reload();
    } catch (e) {
      if (e instanceof ApiError && e.status === 412) {
        toast.error(e.message);
        reload();
        return;
      }
      throw e;
    }
  };
  const act = async (fn: () => Promise<unknown>) => {
    await fn();
    toast.success(t("edit.saved"));
    reload();
  };
  /** `QA` ning `edit` i: STUDENT_EDIT bo'lmasa `undefined` — qator faqat o'qiladi. */
  const E = (value: string | number | null | undefined, kind: EditKind, save: (v: string) => Promise<void>, hint?: string) =>
    canEdit
      ? (shown: ReactNode, label: string) => (
          <InlineEdit display={shown} label={label} value={value == null ? "" : String(value)} kind={kind} hint={hint} onSave={save} />
        )
      : undefined;
  const num = (v: string) => (v.trim() === "" ? null : Number(v));
  const opt = (v: string) => (v === "" ? null : v);
  const idHint = t("edit.identityHint");
  const programs = (catalogs?.[0] ?? []).map((o) => ({ value: o.id, label: o.label }));
  const regions = (catalogs?.[1] ?? []).map((o) => ({ value: o.id, label: o.label }));
  const levels = ["A1", "A2", "B1", "B2", "C1", "C2"].map((l) => ({ value: l, label: l }));
  const genders = ["MALE", "FEMALE"].map((g) => ({ value: g, label: t(`regs.value.${g}`) }));
  const courses = [1, 2, 3, 4, 5].map((c) => ({ value: String(c), label: t(`students.course.${c === 5 ? "GRADUATED" : c}`) }));
  const modes = ["ONSITE", "REMOTE", "HYBRID", "ANY"].map((m) => ({ value: m, label: t(`requests.mode_${m}`) }));
  const yesNo = [{ value: "true", label: t("edit.yes") }, { value: "false", label: t("edit.no") }];
```

4. `QA` ga ixtiyoriy `edit`. `InlineEdit` ni `a=` ga qo'yib bo'lmaydi: `QA` uni hech qachon bo'sh deb
   bilmasdi va "javob berilmagan" izohi yo'qolardi. `function QA` ni almashtiring:

```tsx
function QA({
  q,
  a,
  none,
  edit,
}: {
  q: string;
  a: ReactNode;
  none: string;
  /** Tahrirlash (qaror LG): ko'rsatilgan qiymat (bo'sh bo'lsa izoh) qalam bilan o'raladi. */
  edit?: (shown: ReactNode, label: string) => ReactNode;
}) {
  const empty = a == null || a === "";
  const shown = empty ? <span className="italic text-muted-foreground">{none}</span> : a;
  return (
    <div className="grid grid-cols-1 gap-x-4 px-5 py-2.5 text-sm sm:grid-cols-[18rem_1fr]">
      <dt className="text-muted-foreground">{q}</dt>
      <dd>{edit ? edit(shown, q) : shown}</dd>
    </div>
  );
}
```

   `<dl className="divide-y">` dan keyin, birinchi qatorlar — shaxs maydonlari (kalitlar admin
   lokalida bor: bot qadamlari nomlari):

```tsx
              <QA q={t("students.q.first_name")} a={p.first_name} none="—"
                edit={E(p.first_name, { type: "text" }, (v) => patch({ first_name: v }), idHint)} />
              <QA q={t("students.q.last_name")} a={p.last_name} none="—"
                edit={E(p.last_name, { type: "text" }, (v) => patch({ last_name: v }), idHint)} />
              <QA q={t("students.q.student_id_number")} a={<span className="tabular-nums">{p.student_id_number}</span>} none="—"
                edit={E(p.student_id_number, { type: "text" }, (v) => patch({ student_id_number: v }), idHint)} />
              <QA q={t("students.q.program_id")} a={p.program ? catalogLabel(p.program, i18n.language) : null} none="—"
                edit={E(p.program?.id, { type: "select", options: programs }, (v) => patch({ program_id: v }))} />
```

   Mavjud qatorlarga faqat `edit=` qo'shiladi (`q`, `a`, `none` o'zgarmaydi):

   - `students.q.birth_date`: `edit={E(p.birth_date, { type: "date" }, (v) => patch({ birth_date: opt(v) }), idHint)}`
   - `students.q.gender`: `edit={E(p.gender, { type: "select", allowEmpty: true, options: genders }, (v) => patch({ gender: opt(v) }))}`
   - `students.q.phone`: `edit={E(p.phone_number, { type: "text" }, (v) => patch({ phone_number: opt(v) }))}`
   - `students.q.region_id`: `edit={E(p.region?.id, { type: "select", allowEmpty: true, options: regions }, (v) => patch({ region_id: opt(v) }))}`
   - `students.email`: `edit={E(p.email, { type: "email" }, (v) => patch({ email: opt(v) }))}`
   - `students.course`: `edit={E(p.course_year, { type: "select", options: courses }, (v) => patch({ course: Number(v) }))}`
   - `GPA`: `edit={E(p.current_gpa, { type: "number", step: "0.01", min: 0, max: 5 }, (v) => patch({ current_gpa: num(v) }))}`
   - `students.gradYear`: `edit={E(p.graduation_year, { type: "number", step: "1", min: 2000, max: 2100 }, (v) => patch({ graduation_year: num(v) }))}`
   - `students.languageLevel`: `edit={E(p.language_level, { type: "select", allowEmpty: true, options: levels }, (v) => patch({ language_level: opt(v) }))}`

   "Tillar" va "Ko'nikmalar" qatorlarida `a=` — `canEdit` bo'lsa tahrirlanadigan belgilar, aks holda
   mavjud ifoda o'zgarmaydi:

```tsx
              <QA
                q={t("students.languages")}
                a={
                  canEdit ? (
                    <ChipList
                      items={p.languages.map((l) => ({ id: l.id, label: `${l.code.toUpperCase()} ${l.level}`, verified: l.verified }))}
                      onToggle={(id, v) => act(() => studentEditApi.setLanguage(p.id, id, { verified: v }))}
                      onRemove={(id) => act(() => studentEditApi.removeLanguage(p.id, id))}
                      add={<AddLanguage levels={levels} onAdd={(code, level) => act(() => studentEditApi.addLanguage(p.id, code, level))} />}
                    />
                  ) : p.languages.length ? (
                    p.languages.map((l) => `${l.code.toUpperCase()} ${l.level}${l.verified ? " ✓" : ""}`).join(", ")
                  ) : null
                }
                none={t("students.languagesNone")}
              />
              <QA
                q={t("students.skills")}
                a={
                  canEdit ? (
                    <ChipList
                      items={p.skills.map((s) => ({ id: s.id, label: s.name, verified: s.verified }))}
                      onToggle={(id, v) => act(() => studentEditApi.setSkill(p.id, id, v))}
                      onRemove={(id) => act(() => studentEditApi.removeSkill(p.id, id))}
                      add={<AddSkill options={(catalogs?.[2] ?? []).map((o) => o.label)} onAdd={(name) => act(() => studentEditApi.addSkill(p.id, name, false))} />}
                    />
                  ) : p.skills.length ? (
                    <span className="flex flex-wrap gap-1">
                      {p.skills.map((s) => (
                        <Badge key={s.id} variant={s.verified ? "success" : "outline"}>
                          {s.name}
                        </Badge>
                      ))}
                    </span>
                  ) : null
                }
                none={t("students.skillsNone")}
              />
```

   `</dl>` dan OLDIN yangi qatorlar:

```tsx
              <QA q={t("students.q.bio")} a={p.bio && <span className="whitespace-pre-wrap">{p.bio}</span>} none="—"
                edit={E(p.bio, { type: "textarea" }, (v) => patch({ bio: opt(v) }))} />
              <QA q={t("students.q.work_mode")} a={p.work_mode ? t(`requests.mode_${p.work_mode}`) : null} none="—"
                edit={E(p.work_mode, { type: "select", allowEmpty: true, options: modes }, (v) => patch({ work_mode: opt(v) }))} />
              <QA q={t("students.q.available_from")} a={date(p.available_from)} none="—"
                edit={E(p.available_from, { type: "date" }, (v) => patch({ available_from: opt(v) }))} />
              <QA q={t("students.q.portfolio_url")} a={p.portfolio_url} none="—"
                edit={E(p.portfolio_url, { type: "url" }, (v) => patch({ portfolio_url: opt(v) }))} />
              <QA
                q={t("students.q.share_with_employers")}
                a={p.share_with_employers == null ? null : t(p.share_with_employers ? "edit.yes" : "edit.no")}
                none="—"
                edit={E(p.share_with_employers == null ? "" : String(p.share_with_employers),
                  { type: "select", allowEmpty: true, options: yesNo },
                  (v) => patch({ share_with_employers: v === "" ? null : v === "true" }))}
              />
```

5. "Umumiy" tabida status kartalari `</div>` dan keyin, `</TabsContent>` dan OLDIN — loyihalar:

```tsx
          <Section title={t("students.projects")} hint={t("students.projectsHint")} className="lg:col-span-2">
            {p.projects.length ? (
              <ul className="divide-y">
                {p.projects.map((pr) => (
                  <li key={pr.id} className="space-y-1 px-5 py-3 text-sm">
                    <div className="flex items-start gap-2">
                      <InlineEdit editable={canEdit} label={t("edit.projectTitle")} value={pr.title}
                        display={<b className="font-medium">{pr.title}</b>} kind={{ type: "text" }}
                        onSave={(v) => act(() => studentEditApi.patchProject(p.id, pr.id, { title: v }))} />
                      {canEdit && (
                        <button type="button" aria-label={t("edit.remove")} className="ml-auto text-muted-foreground hover:text-destructive"
                          onClick={() => void act(() => studentEditApi.removeProject(p.id, pr.id)).catch((e) => toast.error(errorText(e)))}>
                          <X className="size-4" />
                        </button>
                      )}
                    </div>
                    <InlineEdit editable={canEdit} label={t("edit.projectDescription")} value={pr.description ?? ""}
                      display={<span className="text-muted-foreground">{pr.description || "—"}</span>} kind={{ type: "textarea" }}
                      onSave={(v) => act(() => studentEditApi.patchProject(p.id, pr.id, { description: opt(v) }))} />
                    {pr.skills.length > 0 && <p className="text-xs text-muted-foreground">{pr.skills.join(", ")}</p>}
                  </li>
                ))}
              </ul>
            ) : (
              <Nothing text={t("students.projectsNone")} />
            )}
            {canEdit && <AddProject onAdd={(title) => act(() => studentEditApi.addProject(p.id, title))} />}
          </Section>
```

6. "Tarix" tabidagi so'rovnomalar bo'limi — `<Section title={t("students.surveys")} …>` ochilishidan keyin:

```tsx
            {canEdit && (
              <EmploymentForm onSave={(s, c, pos) => act(() => studentEditApi.employment(p.id, s, c, pos))} />
            )}
```

7. Fayl oxiriga yordamchi komponentlar:

```tsx
function ChipList({
  items,
  onToggle,
  onRemove,
  add,
}: {
  items: { id: string; label: string; verified: boolean }[];
  onToggle: (id: string, verified: boolean) => Promise<void>;
  onRemove: (id: string) => Promise<void>;
  add: ReactNode;
}) {
  const { t } = useTranslation();
  const safe = (fn: () => Promise<void>) => () => void fn().catch((e) => toast.error(errorText(e)));
  return (
    <span className="flex flex-wrap items-center gap-1">
      {items.map((it) => (
        <span key={it.id} className="inline-flex items-center gap-0.5">
          <button type="button" title={t("edit.verifyToggle")} onClick={safe(() => onToggle(it.id, !it.verified))}>
            <Badge variant={it.verified ? "success" : "outline"}>{it.label}</Badge>
          </button>
          <button type="button" aria-label={`${t("edit.remove")}: ${it.label}`} onClick={safe(() => onRemove(it.id))}
            className="text-muted-foreground hover:text-destructive">
            <X className="size-3" />
          </button>
        </span>
      ))}
      {add}
    </span>
  );
}

function AddSkill({ options, onAdd }: { options: string[]; onAdd: (name: string) => Promise<void> }) {
  const { t } = useTranslation();
  const [name, setName] = useState("");
  const submit = () => {
    if (!name.trim()) return;
    void onAdd(name.trim()).then(() => setName("")).catch((e) => toast.error(errorText(e)));
  };
  return (
    <span className="inline-flex items-center gap-1">
      <input list="skill-options" value={name} onChange={(e) => setName(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && submit()} placeholder={t("edit.newSkill")}
        aria-label={t("edit.newSkill")} className="h-7 w-32 rounded-md border px-2 text-xs" />
      <datalist id="skill-options">{options.map((o) => <option key={o} value={o} />)}</datalist>
      <button type="button" aria-label={t("edit.add")} onClick={submit} className="text-brand-700"><Plus className="size-4" /></button>
    </span>
  );
}

function AddLanguage({ levels, onAdd }: { levels: { value: string; label: string }[]; onAdd: (code: string, level: string) => Promise<void> }) {
  const { t } = useTranslation();
  const [code, setCode] = useState("");
  const [level, setLevel] = useState("B1");
  const submit = () => {
    if (code.trim().length < 2) return;
    void onAdd(code.trim(), level).then(() => setCode("")).catch((e) => toast.error(errorText(e)));
  };
  return (
    <span className="inline-flex items-center gap-1">
      <input value={code} onChange={(e) => setCode(e.target.value)} placeholder={t("edit.newLanguageCode")}
        aria-label={t("edit.newLanguageCode")} className="h-7 w-16 rounded-md border px-2 text-xs" maxLength={8} />
      <select value={level} onChange={(e) => setLevel(e.target.value)} aria-label={t("students.languageLevel")}
        className="h-7 rounded-md border px-1 text-xs">
        {levels.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
      </select>
      <button type="button" aria-label={t("edit.add")} onClick={submit} className="text-brand-700"><Plus className="size-4" /></button>
    </span>
  );
}

function AddProject({ onAdd }: { onAdd: (title: string) => Promise<void> }) {
  const { t } = useTranslation();
  const [title, setTitle] = useState("");
  const submit = () => {
    if (!title.trim()) return;
    void onAdd(title.trim()).then(() => setTitle("")).catch((e) => toast.error(errorText(e)));
  };
  return (
    <div className="flex items-center gap-2 border-t px-5 py-3">
      <input value={title} onChange={(e) => setTitle(e.target.value)} onKeyDown={(e) => e.key === "Enter" && submit()}
        placeholder={t("edit.projectTitle")} aria-label={t("edit.projectTitle")}
        className="h-8 flex-1 rounded-md border px-2 text-sm" maxLength={255} />
      <Button size="sm" variant="outline" onClick={submit}><Plus className="size-4" /> {t("edit.addProject")}</Button>
    </div>
  );
}

function EmploymentForm({ onSave }: { onSave: (status: string, company: string, position: string) => Promise<void> }) {
  const { t } = useTranslation();
  const [status, setStatus] = useState("");
  const [company, setCompany] = useState("");
  const [position, setPosition] = useState("");
  const statuses = ["EMPLOYED", "SELF_EMPLOYED", "STUDYING", "SEEKING", "NOT_SEEKING", "OTHER"];
  const submit = () => {
    if (!status) return;
    void onSave(status, company.trim(), position.trim())
      .then(() => { setStatus(""); setCompany(""); setPosition(""); })
      .catch((e) => toast.error(errorText(e)));
  };
  return (
    <div className="flex flex-wrap items-center gap-2 border-b px-5 py-3 text-sm">
      <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label={t("edit.employmentChange")}
        className="h-8 rounded-md border px-2">
        <option value="">{t("edit.employmentChange")}</option>
        {statuses.map((s) => <option key={s} value={s}>{t(`students.emp.${s}`, { defaultValue: s })}</option>)}
      </select>
      <input value={company} onChange={(e) => setCompany(e.target.value)} placeholder={t("edit.company")}
        aria-label={t("edit.company")} className="h-8 rounded-md border px-2" />
      <input value={position} onChange={(e) => setPosition(e.target.value)} placeholder={t("edit.position")}
        aria-label={t("edit.position")} className="h-8 rounded-md border px-2" />
      <Button size="sm" disabled={!status} onClick={submit}>{t("edit.save")}</Button>
    </div>
  );
}
```

- [ ] **Step 5: Admin lokallari** (uchala faylga; mavjud kalitlar bilan to'qnashmasin)

`uz.json`:
```json
  "edit.edit": "Tahrirlash",
  "edit.save": "Saqlash",
  "edit.cancel": "Bekor qilish",
  "edit.saved": "Saqlandi",
  "edit.add": "Qo'shish",
  "edit.remove": "O'chirish",
  "edit.yes": "Ha",
  "edit.no": "Yo'q",
  "edit.verifyToggle": "Bosing — tasdiqlangan belgisini almashtirish",
  "edit.identityHint": "Bu maydon reestr bilan solishtiriladi: talaba tasdiqlangan holatda qoladi va siz tasdiqlagan deb yoziladi.",
  "edit.newSkill": "Yangi ko'nikma",
  "edit.newLanguageCode": "Til (en)",
  "edit.projectTitle": "Loyiha nomi",
  "edit.projectDescription": "Loyiha tavsifi",
  "edit.addProject": "Loyiha qo'shish",
  "edit.employmentChange": "Holatni o'zgartirish",
  "edit.company": "Korxona",
  "edit.position": "Lavozim",
  "students.q.bio": "O'zi haqida",
  "students.q.work_mode": "Ish turi",
  "students.q.available_from": "Qachondan ishlay oladi",
  "students.q.portfolio_url": "Portfolio",
  "students.projects": "Loyihalar",
  "students.projectsHint": "Talabaning loyihalari — ko'nikmalar dalili (saralashda hisobga olinadi).",
  "students.projectsNone": "Loyiha kiritilmagan",
```
`ru.json`:
```json
  "edit.edit": "Изменить",
  "edit.save": "Сохранить",
  "edit.cancel": "Отмена",
  "edit.saved": "Сохранено",
  "edit.add": "Добавить",
  "edit.remove": "Удалить",
  "edit.yes": "Да",
  "edit.no": "Нет",
  "edit.verifyToggle": "Нажмите — переключить отметку «подтверждено»",
  "edit.identityHint": "Это поле сверяется с реестром: студент останется подтверждённым, подтверждение будет записано на вас.",
  "edit.newSkill": "Новый навык",
  "edit.newLanguageCode": "Язык (en)",
  "edit.projectTitle": "Название проекта",
  "edit.projectDescription": "Описание проекта",
  "edit.addProject": "Добавить проект",
  "edit.employmentChange": "Изменить статус",
  "edit.company": "Компания",
  "edit.position": "Должность",
  "students.q.bio": "О себе",
  "students.q.work_mode": "Формат работы",
  "students.q.available_from": "С какого числа может работать",
  "students.q.portfolio_url": "Портфолио",
  "students.projects": "Проекты",
  "students.projectsHint": "Проекты студента — подтверждение навыков (учитываются при отборе).",
  "students.projectsNone": "Проекты не указаны",
```
`en.json`:
```json
  "edit.edit": "Edit",
  "edit.save": "Save",
  "edit.cancel": "Cancel",
  "edit.saved": "Saved",
  "edit.add": "Add",
  "edit.remove": "Remove",
  "edit.yes": "Yes",
  "edit.no": "No",
  "edit.verifyToggle": "Click to toggle the verified mark",
  "edit.identityHint": "This field is checked against the registry: the student stays verified and the verification is recorded under your name.",
  "edit.newSkill": "New skill",
  "edit.newLanguageCode": "Language (en)",
  "edit.projectTitle": "Project title",
  "edit.projectDescription": "Project description",
  "edit.addProject": "Add project",
  "edit.employmentChange": "Change status",
  "edit.company": "Company",
  "edit.position": "Position",
  "students.q.bio": "About",
  "students.q.work_mode": "Work mode",
  "students.q.available_from": "Available from",
  "students.q.portfolio_url": "Portfolio",
  "students.projects": "Projects",
  "students.projectsHint": "The student's projects — evidence of skills (used in shortlisting).",
  "students.projectsNone": "No projects",
```

`students.q.first_name`, `last_name`, `student_id_number`, `program_id`, `share_with_employers` — admin lokalida allaqachon bor (bot qadamlari), qayta qo'shilmaydi.

- [ ] **Step 6: Build**

Run: `cd admin && npm run build`
Expected: paritet OK, qo'riqchilar OK, `tsc` xatosiz, vite build muvaffaqiyatli.

- [ ] **Step 7: Commit**

```bash
git add admin/src
git commit -m "feat(tahrirlash): admin talaba profilida joyida tahrirlash (qaror LG)"
```

---

### Task 5: Jonli tekshiruv, hujjatlar, CI, PR

**Files:**
- Modify: `docs/employment-crm-spec.md` (§4.23 jadvali, LF qatoridan keyin **LG**)
- Modify: `docs/superpowers/specs/2026-10-08-talaba-tahrirlash-design.md` (412; vektor har tahrirda)
- Modify: `docs/implementation-progress.md` (talaba xotirasi bo'limidan oldin yangi bo'lim)

- [ ] **Step 1: Jonli brauzer tekshiruvi (dev)**

Dev API'ni 18000 portda CORS bilan ko'taring (`ports: !override ["18000:8000"]`,
`BACKEND_CORS_ORIGINS: "http://localhost:5174"`), sinov koordinatori tokenini oling
(`create_access_token`), admin'ni `VITE_API_URL=http://localhost:18000/api/v1 npx vite --port 5174` bilan
oching, tokenni `localStorage["ttpu_admin_token"]` ga qo'yib `#/students/<id>` ni oching. Tekshiring:
telefonni o'zgartirish (Enter), GPA'ga 7 kiritish (maydon tagida xato), ko'nikma qo'shish/o'chirish,
loyiha qo'shish, bandlik holatini o'zgartirish; outbox'da BITTA `notify.profile_edited` qatori va
uning matnida qiymatlar yo'qligi. Sinov xodimini o'chiring.

- [ ] **Step 2: Hujjatlar**

`docs/employment-crm-spec.md` — LF qatoridan keyin:

```markdown
| **LG** | Xodim talabani tahrirlaydi: `STUDENT_EDIT` (koordinator, rahbar; texnik admin emas). `PATCH /admin/students/{id}` — shaxs, aloqa, o'quv va boshqa maydonlar (`null` — bo'shatish; ism, ID, yo'nalish majburiy), `expected_updated_at` mos kelmasa **412**; band ID (normallashtirilgan) yoki email — 409; arxivdagi talaba — 409. Ro'yxatlar (ko'nikma — katalog kanoni, `source=STAFF`; til; loyiha) va bandlik holati (`SURVEY` + `recorded_by`). Har o'zgarish: jurnal (eski → yangi), vektor eskiradi, talabaga BITTA kechiktirilgan (10 daq.) `notify.profile_edited` — faqat maydon nomlari. Shaxs maydonlari: tasdiqlangan talaba tasdiqlangan qoladi (`registry_verified_by = xodim`), tasdiqlanmagani reestr bilan qayta solishtiriladi. Rozilik, arizalar, hujjatlar tahrirlanmaydi. Admin profilida joyida tahrirlash | Egasi (2026-10-08): "tahrirlash barcha xodim toifalarida, talabalarning barcha ma'lumotlari" — joyida tahrirlash tanlandi. Xodim talabani faqat ko'rar va tasdiqlar edi; xato ma'lumotni talabaning o'zi (7 maydon) tuzatishini kutish kerak edi |
```

`docs/implementation-progress.md` — "## Talaba xotirasi — qaror LF" sarlavhasidan OLDIN yangi bo'lim:
nima qilingani (1–4-vazifalar), testlar (`test_m59`, soni), jonli tekshiruv natijasi.

Spec §3 dagi "409 `stale`" ni "412" ga, §4.2 ni "har tahrirda (matn o'zgarmagan bo'lsa worker AI'ga
chiqmaydi)" ga almashtiring.

- [ ] **Step 3: CI nusxasi va build'lar**

`env -i` + `ci.yml` o'zgaruvchilari, alohida `pgvector/pgvector:pg16` + `redis:7-alpine`: ruff,
compileall, alembic head + aylanma, seed ×2, `pytest -q`, prune; `npm run build` (admin, student).
Expected: hammasi yashil.

- [ ] **Step 4: Commit va PR**

```bash
git add docs
git commit -m "docs(tahrirlash): qaror LG va jonli tekshiruv natijasi"
git push -u origin feat/talaba-tahrirlash
gh pr create --base main --title "feat(tahrirlash): xodim talaba ma'lumotlarini joyida tahrirlaydi (qaror LG)" --body-file <scratchpad>/pr-body.md   # o'zbekcha: nima qilindi (1–4-vazifalar), qaror LG, testlar soni, jonli tekshiruv natijasi
gh pr merge --auto --squash
```

(`gh auth switch --user humoyun-dev` — shaxsiy repo; keyin `gh auth switch --user savdochi-staff`.)
