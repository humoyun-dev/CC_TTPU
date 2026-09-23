"""Izohli moslik — har talab uchun holat va DALIL (reja 3-bosqich).

Qabul mezoni: "har tavsiyada mos kelgan talab, yetishmayotgan ma'lumot va
dalil ko'rinadi; AI mustaqil yakuniy rad javobi bermaydi".

TOZA FUNKSIYALAR — DB, AI yo'q. Izoh har so'rovda profilning JORIY
holatidan hisoblanadi: talaba ertaga sertifikat tasdiqlatsa, xodim uni
darhol ko'radi (saqlangan nusxa eskirib qolardi). AI bahosi (ball va izoh)
esa saralash paytidagi — u alohida ko'rsatiladi.

Holatlar:
    MET      — talab bajarilgan va DALIL bor (tasdiqlangan sertifikat,
               xodim tasdiqlagan GPA).
    CLAIMED  — talaba aytgan (o'zi yozgan, CV'dan, loyihada), lekin
               tasdiqlanmagan.
    UNKNOWN  — ma'lumot YO'Q. Bu "mos emas" EMAS (reja: "ma'lumot yo'qligi
               talabga mos emaslik bilan tenglashtirilmaydi"). Ko'nikma uchun
               tizim hech qachon NOT_MET demaydi: "profilda yo'q" "bilmaydi"
               degani emas.
    NOT_MET  — ma'lum qiymat talabdan past (GPA 2.8 < 3.0) yoki xodim shunday
               deb belgilagan.

Ball DALIL bo'yicha: MET 1.0, CLAIMED 0.5, UNKNOWN/NOT_MET 0. Ma'lumoti
yo'q nomzod chiqarib TASHLANMAYDI va "mos emas" deb yozilmaydi, lekin
tasdiqlangan nomzoddan yuqori ham chiqmaydi — aks holda ma'lumot kiritmaslik
foydali bo'lib qolardi.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from app.models.enums import CEFR_RANK, DataSource, DocStatus, DocType, SkillSource
from app.services.skill_catalog import canonical, key, normalize_list

MET, CLAIMED, UNKNOWN, NOT_MET = "MET", "CLAIMED", "UNKNOWN", "NOT_MET"
STATUSES = frozenset({MET, CLAIMED, UNKNOWN, NOT_MET})
VERDICTS = frozenset({"SUITABLE", "NOT_SUITABLE", "NEEDS_INFO"})
VERDICT_KEY = "verdict"

_WEIGHT = {MET: 1.0, CLAIMED: 0.5, UNKNOWN: 0.0, NOT_MET: 0.0}
# Afzal ko'nikmalar ulushi skills hadida. Majburiylar asosiy.
_PREFERRED_SHARE = 0.2
_VERIFIED_SOURCES = {SkillSource.CERTIFICATE.value, SkillSource.STAFF.value}


def skill_key(name: str) -> str:
    return f"skill:{key(name)}"


def _item(key_: str, kind: str, label: str, status: str, **extra: Any) -> dict:
    return {
        "key": key_, "kind": kind, "label": label,
        "status": status, "system_status": status,
        "evidence": [], "override": None, **extra,
    }


def _doc_evidence(doc) -> dict:
    data = doc.ai_extracted_data or {}
    return {
        "type": "certificate",
        "id": str(doc.id),
        "label": data.get("certificate_type") or doc.doc_type.value,
        "checks": doc.checks,
    }


def _program_rule(job, student) -> dict:
    ok = student.program_id == job.target_program_id
    return _item("rule:program", "RULE", "program", MET if ok else NOT_MET)


def _gpa_rule(job, student) -> dict:
    required = float(job.min_gpa)
    if student.current_gpa is None:
        # 0022: GPA ixtiyoriy. Ma'lumot yo'q — "mos emas" EMAS.
        return _item("rule:gpa", "RULE", "gpa", UNKNOWN, required=required, actual=None)
    actual = float(student.current_gpa)
    verified = student.data_source == DataSource.STAFF_VERIFIED
    if actual < required:
        status = NOT_MET        # talabaning O'ZI aytgan qiymat ham pastda
    else:
        status = MET if verified else CLAIMED
    it = _item("rule:gpa", "RULE", "gpa", status, required=required, actual=actual)
    it["evidence"].append({"type": "record", "label": student.data_source.value})
    return it


def _language_rule(job, student, docs_by_id: dict) -> dict:
    """`language_level` ni FAQAT tasdiqlangan til sertifikati yozadi (talaba
    uni o'zi kiritmaydi), ya'ni ma'lum daraja — dalilli daraja."""
    level = student.language_level
    it = _item(
        "rule:language", "RULE", "language", UNKNOWN,
        required=job.min_language_level.value, actual=level.value if level else None,
    )
    if level is None:
        return it
    ok = CEFR_RANK[level] >= CEFR_RANK[job.min_language_level]
    it["status"] = it["system_status"] = MET if ok else NOT_MET
    for doc in docs_by_id.values():
        if doc.doc_type == DocType.LANGUAGE_CERTIFICATE and doc.status == DocStatus.AI_VERIFIED:
            it["evidence"].append(_doc_evidence(doc))
    return it


def _skill_items(job, student, amap: dict, docs_by_id: dict) -> list[dict]:
    have = {key(canonical(s.skill_name, amap)): s for s in student.skills}
    in_projects: dict[str, list] = {}
    for p in student.projects:
        for name in p.skills:
            in_projects.setdefault(key(canonical(name, amap)), []).append(p)

    required = normalize_list(list(job.required_skills), amap)
    req_keys = {key(n) for n in required}
    preferred = [
        n for n in normalize_list(list(job.preferred_skills), amap) if key(n) not in req_keys
    ]

    items = []
    for kind, names in (("REQUIRED", required), ("PREFERRED", preferred)):
        for name in names:
            k = key(name)
            skill, projects = have.get(k), in_projects.get(k, [])
            if skill is not None and (skill.is_verified or skill.source in _VERIFIED_SOURCES):
                status = MET
            elif skill is not None or projects:
                status = CLAIMED
            else:
                status = UNKNOWN
            it = _item(skill_key(name), kind, name, status)
            if skill is not None:
                doc = docs_by_id.get(skill.source_document_id)
                if doc is not None:
                    it["evidence"].append(_doc_evidence(doc))
                elif status == CLAIMED:
                    it["evidence"].append({"type": skill.source.lower()})
            for p in projects:
                it["evidence"].append(
                    {"type": "project", "id": str(p.id), "label": p.title, "url": p.url}
                )
            items.append(it)
    return items


def _override_out(o) -> dict:
    return {
        "status": o.status,
        "note": o.note,
        "author": (o.author.username or o.author.corporate_email) if o.author else None,
        "at": o.created_at.isoformat() if o.created_at else None,
    }


def explain(*, job, student, amap: dict, docs_by_id: dict | None = None,
            overrides: Iterable = ()) -> dict:
    """Nomzod <-> vakansiya izohi. `student` da `skills` va `projects`
    yuklangan bo'lishi kerak; `docs_by_id` — talabaning hujjatlari (dalil
    uchun); `overrides` — vaqt bo'yicha o'sib boruvchi tartibda (oxirgisi
    amalda)."""
    docs_by_id = docs_by_id or {}
    rules = [_program_rule(job, student)]
    if float(job.min_gpa) > 0:
        rules.append(_gpa_rule(job, student))
    if job.min_language_level is not None:
        rules.append(_language_rule(job, student, docs_by_id))
    skills = _skill_items(job, student, amap, docs_by_id)

    latest = {o.key: o for o in overrides}
    for it in (*rules, *skills):
        o = latest.get(it["key"])
        if o is not None:
            it["status"] = o.status
            it["override"] = _override_out(o)
    verdict = latest.get(VERDICT_KEY)

    return {
        "rules": rules,
        "skills": skills,
        # Yetishmayotgan ma'lumot — xodim talabadan SO'RASHI kerak bo'lganlar.
        "missing": [it["key"] for it in (*rules, *skills) if it["status"] == UNKNOWN],
        "verdict": _override_out(verdict) if verdict is not None else None,
    }


def skills_coverage(explanation: dict) -> float:
    """0..1 — skills hadi. Majburiy talab bo'lmasa u to'liq (1.0) hisoblanadi."""
    def cov(kind: str) -> float | None:
        ws = [_WEIGHT[it["status"]] for it in explanation["skills"] if it["kind"] == kind]
        return sum(ws) / len(ws) if ws else None

    req, pref = cov("REQUIRED"), cov("PREFERRED")
    req = 1.0 if req is None else req
    if pref is None:
        return req
    return (1 - _PREFERRED_SHARE) * req + _PREFERRED_SHARE * pref
