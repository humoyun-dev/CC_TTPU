"""Rasmiy "Nomzodlar Dosyesi" (PDF) generatsiyasi — reportlab + qrcode.

Bir vakansiya + tanlangan (saralangan) talabalar -> yagona TTPU shabloni:
sarlavha, vakansiya ma'lumoti, har nomzod uchun blok, verifikatsiya QR-kodi.

ponytail: universitet gerbi rasm sifatida qo'yilmagan (matn sarlavha) — brend
aktivi kelganда Image bilan almashtiriladi.
"""
from __future__ import annotations

import io
from xml.sax.saxutils import escape as _xml_escape

import qrcode
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    HRFlowable,
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.core.config import settings

_UNIVERSITY = "TURIN POLYTECHNIC UNIVERSITY IN TASHKENT"
_TITLE = "TALABALAR BANDLIGI VA KARYERA MARKAZI — NOMZODLAR DOSYESI"


def _e(value: object) -> str:
    """reportlab Paragraph ichkи-XML markup — kiritiladigan qiymatlar escape
    qilinadi (aks holda '&' -> ValueError, '<img src=...>' -> SSRF)."""
    return _xml_escape(str(value))


def _qr_image(data: str, size_mm: float = 28) -> Image:
    qr = qrcode.make(data)
    buf = io.BytesIO()
    qr.save(buf, format="PNG")
    buf.seek(0)
    return Image(buf, width=size_mm * mm, height=size_mm * mm)


def build_pdf(*, job: dict, candidates: list[dict]) -> bytes:
    """job: {id, title, company_name, target_department, min_gpa, min_language_level}
    candidates: [{name, student_id_number, department, current_gpa, graduation_year,
                  language_level, verified_skills, match_score, ai_reasoning}]
    """
    styles = getSampleStyleSheet()
    h_center = ParagraphStyle("hc", parent=styles["Title"], fontSize=13, alignment=1, spaceAfter=2)
    sub = ParagraphStyle("sub", parent=styles["Normal"], fontSize=9, alignment=1, textColor=colors.grey)
    name_style = ParagraphStyle("nm", parent=styles["Heading3"], spaceBefore=8, spaceAfter=2)
    body = styles["Normal"]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, topMargin=18 * mm, bottomMargin=18 * mm,
        leftMargin=18 * mm, rightMargin=18 * mm, title="TTPU Nomzodlar Dosyesi",
    )
    flow: list = [
        Paragraph(_UNIVERSITY, h_center),
        Paragraph(_TITLE, sub),
        Spacer(1, 8),
        HRFlowable(width="100%", color=colors.HexColor("#1f3b73")),
        Spacer(1, 8),
    ]

    lang = job.get("min_language_level") or "—"
    flow.append(
        Paragraph(
            f"<b>Vakansiya:</b> {_e(job['title'])} — {_e(job['company_name'])}<br/>"
            f"<b>Yo'nalish:</b> {_e(job['target_department'])} &nbsp;|&nbsp; "
            f"<b>Min GPA:</b> {_e(job['min_gpa'])} &nbsp;|&nbsp; <b>Min til:</b> {_e(lang)}<br/>"
            f"<b>Nomzodlar soni:</b> {len(candidates)}",
            body,
        )
    )
    flow.append(Spacer(1, 6))
    flow.append(_qr_image(f"{settings.DOSSIER_VERIFY_BASE_URL}/{job['id']}"))
    flow.append(Paragraph("Haqiqiyligini tekshirish uchun QR-kodni skanerlang.", sub))
    flow.append(Spacer(1, 10))

    for i, c in enumerate(candidates, start=1):
        skills = ", ".join(c.get("verified_skills") or []) or "—"
        score = c.get("match_score")
        flow.append(Paragraph(f"{i}. {_e(c['name'])}  ({_e(c['student_id_number'])})", name_style))
        meta = [
            ["Yo'nalish", str(c["department"])],
            ["GPA", str(c["current_gpa"])],
            ["Bitiruv yili", str(c["graduation_year"])],
            ["Til darajasi", str(c.get("language_level") or "—")],
            ["Tasdiqlangan ko'nikmalar", skills],
            ["Moslik balli", "—" if score is None else f"{score} / 100"],
        ]
        t = Table(meta, colWidths=[45 * mm, 120 * mm])
        t.setStyle(
            TableStyle(
                [
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TEXTCOLOR", (0, 0), (0, -1), colors.grey),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        flow.append(t)
        if c.get("ai_reasoning"):
            flow.append(Paragraph(f"<i>AI tahlili:</i> {_e(c['ai_reasoning'])}", body))
        flow.append(Spacer(1, 4))
        flow.append(HRFlowable(width="100%", color=colors.HexColor("#dddddd")))

    doc.build(flow)
    return buf.getvalue()
