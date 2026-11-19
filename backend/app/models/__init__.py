"""Barcha ORM modellari — Base.metadata to'liq bo'lishi uchun shu yerdan import qilinadi."""
from app.models.ai_cache import AIScoreCache
from app.models.approval import Approval
from app.models.application import (
    Application,
    AssessmentOverride,
    EmployerFeedback,
    Interview,
)
from app.models.audit import AuditLog
from app.models.base import Base
from app.models.catalog import CatalogItem
from app.models.company import (
    Company,
    CompanyContact,
    CompanyInteraction,
    EmployerAccessLink,
    EmployerAccessLog,
)
from app.models.document import StudentDocument
from app.models.event import NotificationOutbox, StatusEvent
from app.models.job import Job
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from app.models.memory import StudentMemory
from app.models.report import ReportSnapshot
from app.models.practice import (
    PracticeCompany,
    PracticeLookupLog,
    PracticePing,
    PracticeRequirement,
    PracticeSession,
    StudentPractice,
)
from app.models.placement import (
    CandidateList,
    CandidateListMember,
    ConsentRecord,
    EmploymentRequest,
    EmploymentSurvey,
    FollowUpTask,
)
from app.models.registration import RegistrationDraft
from app.models.registry import StudentRegistryEntry
from app.models.student import AlumniProfile, Student, StudentLanguage, StudentProject, StudentSkill
from app.models.user import User

__all__ = [
    "Base",
    "AIScoreCache",
    "Approval",
    "User",
    "AlumniProfile",
    "Student",
    "StudentRegistryEntry",
    "RegistrationDraft",
    "StudentSkill",
    "StudentProject",
    "StudentLanguage",
    "StudentDocument",
    "Job",
    "KnowledgeDocument",
    "KnowledgeChunk",
    "StudentMemory",
    "ReportSnapshot",
    "Application",
    "AssessmentOverride",
    "EmployerFeedback",
    "Interview",
    "AuditLog",
    # 0005 — bandlik CRM
    "CatalogItem",
    "Company",
    "CompanyContact",
    "CompanyInteraction",
    "EmployerAccessLink",
    "EmployerAccessLog",
    "EmploymentSurvey",
    "EmploymentRequest",
    "CandidateList",
    "CandidateListMember",
    "ConsentRecord",
    "FollowUpTask",
    "StatusEvent",
    "NotificationOutbox",
    # 0029 — majburiy amaliyot (qaror LO)
    "PracticeCompany",
    "PracticeLookupLog",
    "PracticeRequirement",
    "StudentPractice",
    "PracticeSession",
    "PracticePing",
]
