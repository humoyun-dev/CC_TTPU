"""1-oqim: hujjat verifikatsiyasi (MinIO -> PII mask -> AI -> confidence -> DB).

TODO (Path A): to'liq implementatsiya — keyingi bosqichda yoziladi.
Bu yerda faqat task imzosi va oqim skeleti bor.
"""
from __future__ import annotations

from app.workers.celery_app import celery_app


@celery_app.task(name="app.workers.verification_tasks.verify_document")
def verify_document(document_id: str) -> dict:
    """
    Bosqichlar:
      1. student_documents dan yozuvni o'qish (status=PENDING).
      2. MinIO'dan faylni olish (storage.get_document_bytes).
      3. (RESUME_CV bo'lsa) matn qatlamini scrub_text bilan tozalash.
      4. get_ai_provider().verify_document(...) chaqirish.
      5. Natijadagi extracted_name ni students.first_name/last_name bilan solishtirish
         (backend'da, modelga aytilmagan holda).
      6. confidence_score bo'yicha status:
           >= DOC_VERIFY_AUTO_THRESHOLD  -> AI_VERIFIED
           >= DOC_VERIFY_REVIEW_THRESHOLD -> NEEDS_REVIEW (admin paneliga)
           aks holda                      -> REJECTED (+ sabab)
      7. ai_extracted_data (JSONB), ai_confidence_score, ai_anomaly_detected ni yozish.
      8. Telegram bot orqali talabaga bildirishnoma (notification service).
    """
    raise NotImplementedError("Path A: verify_document hali yozilmagan")
