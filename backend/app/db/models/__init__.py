"""Import every model so Alembic autogenerate and relationship resolution see them."""

from app.db.models.ai_state import AiProviderHealth, AiProviderQuota
from app.db.models.analysis import AnalysisJob, AnalysisResult
from app.db.models.application import Application, ApplicationEvent
from app.db.models.auth import AuditLog, AuthSession, Owner
from app.db.models.company import Company
from app.db.models.files import FileObject
from app.db.models.job import JobDescription
from app.db.models.productivity import (
    FollowUp,
    ImprovementArea,
    Interview,
    InterviewChecklistItem,
    InterviewQuestion,
    Task,
    TimeEntry,
)
from app.db.models.resume import Resume, ResumeVersion

__all__ = [
    "AiProviderHealth",
    "AiProviderQuota",
    "AnalysisJob",
    "AnalysisResult",
    "Application",
    "ApplicationEvent",
    "AuditLog",
    "AuthSession",
    "Company",
    "FileObject",
    "FollowUp",
    "ImprovementArea",
    "Interview",
    "InterviewChecklistItem",
    "InterviewQuestion",
    "JobDescription",
    "Owner",
    "Resume",
    "ResumeVersion",
    "Task",
    "TimeEntry",
]
