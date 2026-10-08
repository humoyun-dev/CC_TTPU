"""PII Masking Layer — talabaning shaxsiy identifikatorlarini tashqi modelga
chiqarmaslik uchun.

Uch yo'nalish:
  1. mask_student_profile / build_anon_token — semantik saralash (score_candidate)
     uchun anonim profil quradi: F.I.Sh., telefon, passport, student_id
     UZATILMAYDI, faqat anonim token + muhandislik konteksti.
  2. scrub_text — ERKIN MATNDAN aniq PII naqshlarini olib tashlaydi. Hozirgi
     yagona chaqiruvchi — `mask_student_profile` (talabaning `bio` si
     saralash promptiga tushishdan oldin).

     DIQQAT: ilgari bu yerda "CV matni Gemini'ga yuborilishidan oldin
     redaktsiya qiladi" deb yozilgan edi — bu SOXTA DA'VO edi.
     `parse_resume` CV'ni FAYL sifatida modelga beradi va boshqacha bo'lishi
     ham mumkin emas: parsing vazifasining O'ZI hujjatni o'qish, va
     `emails`/`phones` ATAYLAB chiqariladi (ular keyin saqlanmaydi —
     `verification_tasks` tozalaydi).

     Hujjat/sertifikat uchun siyosat boshqacha va u pastda yozilgan.
  3. mask_job_context — VAKANSIYA tomoni (reja §9 siyosati). Ilgari faqat talaba
     niqoblanardi: vakansiyaning korxona nomi va to'liq tavsifi uchala tashqi AI
     yo'lidan ham o'z holicha ketardi. Siyosat ikki tomonda BIR XIL bo'lishi
     kerak: tashqi modelga MAZMUN ketadi, ATRIBUTSIYA ketmaydi.

HUJJAT/SERTIFIKAT SIYOSATI (reja §13: "CV parsing va hujjat tekshirishdagi
tashqi AI'ga yuborish siyosatini aniq qil; faqat minimal zarur ma'lumotni
yubor"):

  - Fayl modelga O'Z HOLICHA yuboriladi — unda yozilgan ismni, seriyani va
    balni O'QISH vazifaning o'zi. Boshqa yo'l yo'q.
  - Tizim modelga "bu talabaning ismi X" deb AYTMAYDI: ism mosligi
    `app/services` qatlamida bazadagi haqiqiy qiymat bilan solishtiriladi.
    Ya'ni model qaror qabul qilmaydi, faqat o'qiydi.
  - Talabaning BOSHQA ma'lumotlari (GPA, yo'nalish, telefon, boshqa
    hujjatlar) hujjat tekshiruvi promptiga UMUMAN kirmaydi.
  - Model chiqargan aloqa ma'lumotlari SAQLANMAYDI
    (`verification_tasks` `emails`/`phones` ni tozalaydi).
"""
from __future__ import annotations

import hashlib
import re
import uuid


_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")
_PHONE_RE = re.compile(r"(\+?998[\s\-]?\d{2}[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2})|(\+?\d[\d\s\-()]{8,}\d)")
_PASSPORT_RE = re.compile(r"\b[A-Z]{2}[\s\-]?\d{7}\b")
_LONG_DIGITS_RE = re.compile(r"\b\d{9,}\b")

_TOKEN_SALT = "ttpu-anon-v1::"


def build_anon_token(student_id: uuid.UUID | str) -> str:
    """Talaba uchun barqaror (deterministik) anonim token.

    Masalan: ``TTPU_CANDIDATE_#A1B2C3D4E5``
    """
    digest = hashlib.sha256(f"{_TOKEN_SALT}{student_id}".encode()).hexdigest()[:10].upper()
    return f"TTPU_CANDIDATE_#{digest}"


def scrub_text(text: str) -> str:
    """Erkin matndan aniq PII naqshlarini olib tashlaydi."""
    text = _EMAIL_RE.sub("[EMAIL_REDACTED]", text)
    text = _PHONE_RE.sub("[PHONE_REDACTED]", text)
    text = _PASSPORT_RE.sub("[PASSPORT_REDACTED]", text)
    text = _LONG_DIGITS_RE.sub("[ID_REDACTED]", text)
    return text


def strip_names(text: str, names) -> str:
    """Ism va familiyani (butun so'z, katta-kichik harfga qaramay) olib tashlaydi.

    AI yozgan matnlar (CV xulosasi) va talaba o'zi yozgan bio ism-familiyani
    o'z ichiga oladi — `scrub_text` faqat telefon/email/pasportni ushlaydi.
    """
    words = {w for n in names if n for w in str(n).split() if len(w) >= 2}
    for w in sorted(words, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(w)}(?!\w)", "[NAME_REDACTED]", text, flags=re.IGNORECASE)
    return text


def mask_student_profile(student: dict, *, anon_token: str) -> dict:
    """Bazadagi talaba yozuvidan Gemini'ga xavfsiz uzatiladigan anonim profil.

    `student` — kalitlari: program, current_gpa, graduation_year, bio,
    skills (list[str]); ixtiyoriy claimed_skills (list[str]) va projects
    (list[{"title", "skills"}]) — 3-bosqich.

    Tasdiqlangan va tasdiqlanmagan ko'nikma ALOHIDA kalitlarda: model
    "sertifikat bor" va "talaba o'zi aytgan"ni farqlashi kerak. Loyihadan
    faqat sarlavha (tozalangan) va ko'nikmalar ketadi — tavsif va havola
    KETMAYDI (reja §9: minimal ma'lumot).

    `program` — yo'nalishning INSON TILIDAGI nomi (katalogdan), enum kodi emas:
    bu qiymat to'g'ridan-to'g'ri baholash promptiga (prompts/shortlisting.py:21)
    tushadi va model uni matn sifatida o'qiydi.
    """
    return {
        "candidate_token": anon_token,
        # `.get()` ATAYLAB emas — kalit yo'q bo'lsa KeyError bo'lib darhol
        # ko'rinsin. Ilgari `None` jimgina `"department": null` bo'lib modelga
        # ketib, nomzod yo'nalish kontekstisiz baholanardi.
        "program": student["program"],
        "current_gpa": float(student["current_gpa"]) if student["current_gpa"] is not None else None,
        "graduation_year": student["graduation_year"],
        "verified_skills": list(student.get("skills", [])),
        "claimed_skills": list(student.get("claimed_skills", [])),
        "projects": [
            {"title": scrub_text(p["title"]), "skills": list(p["skills"])}
            for p in student.get("projects", [])
        ],
        "projects_summary": scrub_text(student.get("bio") or ""),
    }


# ── Vakansiya tomoni (reja §9) ─────────────────────────────────────────────

# Korxona nomi o'rniga qo'yiladigan neytral belgi. Promptlar `company` kalitini
# kutadi, shuning uchun kalit OLIB TASHLANMAYDI — qiymati almashtiriladi.
COMPANY_PLACEHOLDER = "Ish beruvchi korxona"


def mask_company(text: str, company_name: str | None) -> str:
    """Erkin matn ichidan korxona nomini olib tashlaydi (best-effort).

    Nega FAQAT to'liq nom va nega bo'laklab emas: "Data Group" korxonasining
    vakansiyasida `data` so'zini ham qirqsak, embedding matni aynan eng muhim
    kasbiy atamasini yo'qotardi — moslashtirish sifati jimgina pasayardi. Shu
    sababli bo'lakli evristika ATAYLAB yo'q; qolgan xavf hujjatda ochiq yozilgan.

    Bo'shliq naqshi `\\s+` bilan — "EPAM  Systems" va "EPAM Systems" bitta nom
    (0005 backfill'ida aynan shu narsa ikkita korxona yaratib yuborgan edi).
    """
    if not text or not company_name:
        return text
    name = company_name.strip()
    if len(name) < 3:
        # "Uz", "IT" kabi qisqa nom matnda tasodifan uchraydi — tegmaymiz.
        return text
    pattern = r"\s+".join(re.escape(part) for part in name.split())
    return re.sub(pattern, COMPANY_PLACEHOLDER, text, flags=re.IGNORECASE)


def mask_job_context(job: dict) -> dict:
    """Vakansiya kontekstidan ATRIBUTSIYA olib tashlanadi, MAZMUN qoladi.

    Ketadi: lavozim, yo'nalish, talab qilinadigan ko'nikmalar, min GPA/til,
    tavsif — bularsiz semantik moslashtirish ishlamaydi, mahsulotning o'zi shu.

    Ketmaydi: korxona kimligi (`company` maydoni va matn ichidagi nom), hamda
    tavsifdagi aloqa ma'lumotlari (`scrub_text` — korxona rekruteri telefoni
    yoki pochtasi tavsifda uchraydi).

    Ko'rinish (`PUBLIC`/`PRIVATE`) bo'yicha FARQ QILMAYDI va bu ataylab: ikki
    xil matn retsepti bitta pgvector indeksida taqqoslanmaydigan ikki vektor
    to'plamini berardi — ball xatosiz, logsiz siljirdi.
    """
    out = dict(job)
    company = out.get("company")
    out["company"] = COMPANY_PLACEHOLDER
    for field in ("title", "description"):
        if out.get(field):
            out[field] = scrub_text(mask_company(out[field], company))
    return out
