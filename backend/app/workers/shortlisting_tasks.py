"""2-oqim: vakansiya bo'yicha gibrid saralash (SQL filtr -> vektor -> LLM ball).

TODO (Path B): to'liq implementatsiya — keyingi bosqichda yoziladi.
"""
from __future__ import annotations

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.shortlisting_tasks.shortlist_job")
def shortlist_job(job_id: str, top_n: int = 10) -> dict:
    """
    Bosqichlar:
      1. jobs dan vakansiyani o'qish.
      2. Qat'iy SQL filtr: target_department, current_gpa >= min_gpa,
         students.language_level >= jobs.min_language_level (CEFR_RANK bo'yicha).
      3. pgvector: job_embedding <=> students.profile_embedding kosinus masofasi
         bo'yicha nomzodlarni qisqartirish.
      4. Har bir nomzod uchun get_ai_provider().score_candidate(anonim_profil, vakansiya).
      5. Yakuniy ball:
         w1*GPA_norm + w2*skills_match + w3*semantic_score + w4*language_match
      6. applications ga match_score, ai_reasoning, status=SHORTLISTED yozish.
    """
    raise NotImplementedError("Path B: shortlist_job hali yozilmagan")
