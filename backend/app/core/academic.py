"""O'quv yili va kurs — BITTA joyda (migratsiya 0023, egasi qarori 2026-09-25).

Kurs SAQLANMAYDI, HISOBLANADI. Saqlanadi — talaba 1-kursni boshlagan o'quv yili
(`students.cohort_year`). O'quv yili 1-sentabrda boshlanadi (Asia/Tashkent):

    2025-yil bahorida "1-kurs" dedi   -> 2024/25 o'quv yili -> cohort 2024
    2026-yil bahorida (2025/26)       -> 2025 - 2024 + 1 = 2-kurs
    4-kursdan keyin                   -> GRADUATED (5) — "bitirgan"

Nega hisoblanadi: qotirilgan son har sentabrda eskirardi va uni yangilaydigan
yillik vazifa unutilsa butun baza jimgina noto'g'ri bo'lib qolardi.
"""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Tashkent")
YEAR_START_MONTH = 9      # o'quv yili 1-sentabrda boshlanadi
PROGRAM_YEARS = 4         # bakalavriat
GRADUATED = 5             # `course_year` qiymati: bitirgan
DEGREE_LEVELS = ("BACHELOR", "MASTER", "PHD", "DSC")   # bitirganning ta'lim darajasi (0031)
FIRST_GRADUATION_YEAR = 2009   # bitirganlardan so'raladigan o'quv yillari 2009 - 2010 dan boshlanadi


def _day(at: date | datetime | None) -> date:
    if at is None:
        return datetime.now(TZ).date()
    if isinstance(at, datetime):
        return (at.astimezone(TZ) if at.tzinfo else at).date()
    return at


def academic_year(at: date | datetime | None = None) -> int:
    """O'quv yili boshlangan kalendar yili: 2025-03-01 -> 2024, 2025-09-01 -> 2025."""
    d = _day(at)
    return d.year if d.month >= YEAR_START_MONTH else d.year - 1


def cohort_from_course(course: int, at: date | datetime | None = None) -> int:
    """`at` paytida `course`-kursda (5 = bitirgan) bo'lgan talabaning cohort yili."""
    return academic_year(at) - course + 1


def course_of(cohort: int | None, at: date | datetime | None = None) -> int | None:
    """Joriy kurs: 1..4 yoki 5 (bitirgan). Kelajakdagi cohort (xato kiritma) — 1."""
    if cohort is None:
        return None
    return max(1, min(academic_year(at) - cohort + 1, GRADUATED))


def graduation_year(cohort: int) -> int:
    """Bitiruv yili (iyun): cohort 2024 -> 2028."""
    return cohort + PROGRAM_YEARS


def year_label(start: int) -> str:
    """O'quv yili yorlig'i: 2009 -> "2009 - 2010"."""
    return f"{start} - {start + 1}"


def graduation_years(at: date | datetime | None = None) -> list[int]:
    """Bitirish mumkin bo'lgan o'quv yillari (boshlanish yili), YANGISI birinchi: 2025, 2024, ... 2009.

    Joriy o'quv yili ro'yxatda YO'Q: u hali tugamagan, shu yilda "bitirgan" talabaning kursi tizimda 4
    bo'lib qolardi (kurs cohort'dan hisoblanadi) va ro'yxat bilan kurs bir-biriga zid chiqardi.
    """
    return list(range(academic_year(at) - 1, FIRST_GRADUATION_YEAR - 1, -1))


if __name__ == "__main__":  # ponytail: freymvorksiz self-check (egasining misoli)
    assert academic_year(date(2025, 3, 15)) == 2024
    assert academic_year(date(2025, 9, 1)) == 2025
    c = cohort_from_course(1, date(2025, 4, 1))
    assert c == 2024 and course_of(c, date(2026, 4, 1)) == 2
    assert course_of(c, date(2029, 10, 1)) == GRADUATED and graduation_year(c) == 2028
    assert year_label(2009) == "2009 - 2010"
    assert graduation_years(date(2026, 11, 19))[0] == 2025 and graduation_years(date(2026, 11, 19))[-1] == 2009
    assert graduation_years(date(2027, 5, 1))[0] == 2025   # 2026/27 hali tugamagan
    print("ok")
