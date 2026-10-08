"""Bilim bazasi: fayldan matn ajratish va bo'laklash (qaror LE).

AI YO'Q, baza YO'Q — toza funksiyalar. Xato SABAB KODI bilan ko'tariladi
(`unsupported`, `unreadable`, `too_large`), hujjat qatoriga shu kod yoziladi
va admin UI uni tarjima qiladi.
"""
from __future__ import annotations

import io
import re
import zipfile
from xml.etree import ElementTree

CHUNK_CHARS = 1200
CHUNK_OVERLAP = 200
# DOCX ichidagi document.xml ochilgandagi chegarasi (zip-bomba): siqilgan
# fayl MAX_UPLOAD_MB dan kichik bo'lsa ham ochilganda gigabayt bo'lishi mumkin.
_DOCX_XML_MAX = 20 * 1024 * 1024
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class ExtractError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def extract_text(data: bytes, filename: str) -> str:
    # NUL (UTF-16 matn, ba'zi PDF shriftlari) — Postgres TEXT uni rad etadi.
    return _extract(data, filename).replace("\x00", "")


def _extract(data: bytes, filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext == "pdf":
        return _pdf(data)
    if ext == "docx":
        return _docx(data)
    if ext in ("txt", "md"):
        return data.decode("utf-8", errors="replace")
    raise ExtractError("unsupported")


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception as exc:  # noqa: BLE001 — pypdf o'nlab xato turini ko'taradi
        raise ExtractError("unreadable") from exc


def _docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if z.getinfo("word/document.xml").file_size > _DOCX_XML_MAX:
                raise ExtractError("too_large")
            # Yuklovchi — xodim; expat >= 2.4 "milliard kulgi" hujumini cheklaydi.
            root = ElementTree.fromstring(z.read("word/document.xml"))
    except ExtractError:
        raise
    except Exception as exc:  # noqa: BLE001 — zlib.error, shifrlangan yozuv, buzuq XML...
        raise ExtractError("unreadable") from exc
    paras = ("".join(t.text or "" for t in p.iter(f"{_W}t")) for p in root.iter(f"{_W}p"))
    return "\n\n".join(p for p in paras if p.strip())


def chunk_text(text: str) -> list[str]:
    """~CHUNK_CHARS belgilik bo'laklar, CHUNK_OVERLAP ustma-ust.

    Avval paragraf chegarasida, sig'masa gap chegarasida, gapsiz uzun
    matnda (jadval, ro'yxat) qattiq kesiladi. Ustma-ustlik — chegarada
    qolgan fikr ikkala bo'lakda ham topilsin.
    """
    text = re.sub(r"[ \t]+", " ", text)
    pieces: list[str] = []
    for p in (p.strip() for p in re.split(r"\n\s*\n", text)):
        if p:
            pieces.extend([p] if len(p) <= CHUNK_CHARS else _split_long(p))
    chunks: list[str] = []
    cur = ""
    for piece in pieces:
        if cur and len(cur) + 2 + len(piece) > CHUNK_CHARS:
            chunks.append(cur)
            cur = _tail(cur) + piece
        else:
            cur = f"{cur}\n\n{piece}" if cur else piece
    if cur:
        chunks.append(cur)
    return chunks


def _split_long(p: str) -> list[str]:
    out: list[str] = []
    cur = ""
    for s in re.split(r"(?<=[.!?])\s+", p):
        if len(s) > CHUNK_CHARS:
            if cur:
                out.append(cur)
                cur = ""
            out.extend(s[i:i + CHUNK_CHARS] for i in range(0, len(s), CHUNK_CHARS))
            continue
        if cur and len(cur) + 1 + len(s) > CHUNK_CHARS:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}" if cur else s
    if cur:
        out.append(cur)
    return out


def _tail(chunk: str) -> str:
    """Bo'lak oxiridagi ~CHUNK_OVERLAP belgi, so'z boshidan."""
    t = chunk[-CHUNK_OVERLAP:]
    cut = t.find(" ")
    return (t[cut + 1:] if 0 <= cut < len(t) - 1 else t) + "\n\n"
