"""Izohli moslik — toza mantiq (reja 3-bosqich).

    docker compose run --rm api pytest -q tests/test_m35.py

DB va AI yo'q: `match_explain` va `skill_catalog` toza funksiyalar.
"""
from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.models.enums import CEFRLevel, DataSource, DocStatus, DocType  # noqa: E402
from app.services import match_explain as mx  # noqa: E402
from app.services.skill_catalog import normalize_list  # noqa: E402

AMAP = {"python": "Python", "python3": "Python", "py": "Python", "autocad": "AutoCAD",
        "acad": "AutoCAD", "solidworks": "SolidWorks"}
PROGRAM = uuid.uuid4()


def _job(**kw):
    base = dict(target_program_id=PROGRAM, min_gpa=3.0, min_language_level=CEFRLevel.B2,
                required_skills=["python", "AutoCAD"], preferred_skills=["SolidWorks", "Python"])
    base.update(kw)
    return NS(**base)


def _doc(cert: str = "AutoCAD", doc_type=DocType.ENGINEERING_CERTIFICATE):
    return NS(id=uuid.uuid4(), doc_type=doc_type, status=DocStatus.AI_VERIFIED,
              ai_extracted_data={"certificate_type": cert},
              checks={"read": True, "suspicious": False, "staff_reviewed": True,
                      "source_verified": False})


def _student(**kw):
    base = dict(program_id=PROGRAM, current_gpa=3.4, data_source=DataSource.SELF_REPORTED,
                language_level=None, skills=[], projects=[])
    base.update(kw)
    return NS(**base)


def _skill(name, source="SELF", verified=False, doc=None):
    return NS(skill_name=name, source=source, is_verified=verified,
              source_document_id=doc.id if doc else None)


def _by_key(expl):
    return {it["key"]: it for it in (*expl["rules"], *expl["skills"])}


def test_catalog_normalization_merges_aliases_and_keeps_unknown_names() -> None:
    assert normalize_list(["python3", " PY ", "Python", "Rust  lang", "acad"], AMAP) == [
        "Python", "Rust lang", "AutoCAD",
    ]


def test_missing_data_is_unknown_not_a_failure() -> None:
    """Til darajasi va ko'nikmalar kiritilmagan — hech biri NOT_MET emas."""
    e = mx.explain(job=_job(), student=_student(), amap=AMAP)
    items = _by_key(e)
    assert items["rule:language"]["status"] == mx.UNKNOWN
    assert items["skill:python"]["status"] == mx.UNKNOWN
    assert items["skill:autocad"]["status"] == mx.UNKNOWN
    assert not any(it["status"] == mx.NOT_MET for it in items.values())
    assert set(e["missing"]) == {"rule:language", "skill:python", "skill:autocad",
                                 "skill:solidworks"}


def test_evidence_levels_certificate_cv_project() -> None:
    """Sertifikat -> MET (dalil bilan), CV/loyiha -> CLAIMED (dalil bilan)."""
    cert = _doc("AutoCAD")
    project = NS(id=uuid.uuid4(), title="Robot qo'l", url="https://git.example/robot",
                 skills=["solidworks"])
    st = _student(
        skills=[_skill("AutoCAD", "CERTIFICATE", True, cert), _skill("python3", "CV")],
        projects=[project],
    )
    items = _by_key(mx.explain(job=_job(), student=st, amap=AMAP, docs_by_id={cert.id: cert}))

    autocad = items["skill:autocad"]
    assert autocad["status"] == mx.MET
    assert autocad["evidence"][0]["type"] == "certificate"
    assert autocad["evidence"][0]["checks"]["staff_reviewed"] is True

    python = items["skill:python"]          # "python3" CV'dan -> katalog orqali Python
    assert python["status"] == mx.CLAIMED
    assert python["evidence"] == [{"type": "cv"}]

    solid = items["skill:solidworks"]       # afzal, faqat loyihada
    assert solid["kind"] == "PREFERRED" and solid["status"] == mx.CLAIMED
    assert solid["evidence"][0]["type"] == "project"
    # Majburiy ro'yxatdagi Python afzallarda TAKRORLANMAYDI.
    assert [it["key"] for it in _by_key(mx.explain(job=_job(), student=st, amap=AMAP)).values()
            if it["key"] == "skill:python"] == ["skill:python"]


def test_rules_known_values_and_verified_language() -> None:
    lang_doc = _doc("IELTS", DocType.LANGUAGE_CERTIFICATE)
    st = _student(current_gpa=2.8, language_level=CEFRLevel.C1)
    items = _by_key(mx.explain(job=_job(), student=st, amap=AMAP,
                               docs_by_id={lang_doc.id: lang_doc}))
    assert items["rule:gpa"]["status"] == mx.NOT_MET          # 2.8 < 3.0 — ma'lum qiymat
    assert items["rule:language"]["status"] == mx.MET
    assert items["rule:language"]["evidence"][0]["label"] == "IELTS"
    low = _by_key(mx.explain(job=_job(), student=_student(language_level=CEFRLevel.B1),
                             amap=AMAP))
    assert low["rule:language"]["status"] == mx.NOT_MET      # ma'lum va past
    # O'zi aytgan GPA talabdan yuqori — lekin tasdiqlanmagan.
    ok = _by_key(mx.explain(job=_job(), student=_student(current_gpa=3.5), amap=AMAP))
    assert ok["rule:gpa"]["status"] == mx.CLAIMED
    verified = _by_key(mx.explain(
        job=_job(), student=_student(data_source=DataSource.STAFF_VERIFIED), amap=AMAP))
    assert verified["rule:gpa"]["status"] == mx.MET


def test_latest_override_wins_and_verdict_is_reported() -> None:
    author = NS(username="koordinator", corporate_email=None)
    t = datetime.now(UTC)
    overrides = [
        NS(key="skill:python", status=mx.MET, note="suhbatda tekshirildi", author=author,
           created_at=t),
        NS(key="skill:python", status=mx.NOT_MET, note="qayta tekshirildi", author=author,
           created_at=t),
        NS(key="verdict", status="NEEDS_INFO", note="portfolio so'raldi", author=author,
           created_at=t),
    ]
    e = mx.explain(job=_job(), student=_student(), amap=AMAP, overrides=overrides)
    python = _by_key(e)["skill:python"]
    assert python["status"] == mx.NOT_MET and python["system_status"] == mx.UNKNOWN
    assert python["override"]["note"] == "qayta tekshirildi"
    assert "skill:python" not in e["missing"]
    assert e["verdict"]["status"] == "NEEDS_INFO"


def test_skills_coverage_weights_evidence() -> None:
    cert = _doc("AutoCAD")
    st = _student(skills=[_skill("AutoCAD", "CERTIFICATE", True, cert), _skill("Python", "SELF")])
    e = mx.explain(job=_job(preferred_skills=[]), student=st, amap=AMAP)
    assert mx.skills_coverage(e) == (1.0 + 0.5) / 2
    # Majburiy talab yo'q -> skills hadi to'liq; afzal esa 20% ulush.
    e2 = mx.explain(job=_job(required_skills=[], preferred_skills=["SolidWorks"]),
                    student=_student(), amap=AMAP)
    assert mx.skills_coverage(e2) == 0.8


def test_student_id_shape_rejects_names_and_accepts_real_ids() -> None:
    """Botda talaba ID o'rniga ism yozilsa u login bo'lib qolardi ("Test TugmaLINKTEST01")."""
    import pytest
    from pydantic import ValidationError

    from app.schemas.student import StudentOnboarding
    from app.services.registry_service import is_valid_student_id

    for ok in ("BA16008", "U13045", "aut2100101", "SE-21-0001", " BMN18003 "):
        assert is_valid_student_id(ok), ok
    for bad in ("Ali Valiyev", "Test TugmaLINKTEST01", "ABCDEF", "12", "BA_16008", ""):
        assert not is_valid_student_id(bad), bad

    base = dict(first_name="A", last_name="B", program_id=uuid.uuid4(), current_gpa=3.0,
                graduation_year=2027, employment_status="SEEKING")
    assert StudentOnboarding(student_id_number=" BA16008 ", **base).student_id_number == "BA16008"
    with pytest.raises(ValidationError):
        StudentOnboarding(student_id_number="Ali Valiyev", **base)
