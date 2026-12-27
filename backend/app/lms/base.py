from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


class LMSError(Exception):
    """Base error for LMS integrations."""


class LMSAuthError(LMSError):
    """Invalid credentials or expired session."""


class LMSChallengeRequired(LMSError):
    """Raised when the LMS requests CAPTCHA, MFA/OTP, or interactive SSO verification.

    Meridian never bypasses security challenges.
    """

    def __init__(self, message: str, challenge_type: str = "mfa_or_captcha"):
        super().__init__(message)
        self.challenge_type = challenge_type


@dataclass
class LMSCredentials:
    username: str = ""
    password: str = ""
    token: str = ""
    auth_method: str = "auto"  # auto | moodle_token | moodle_form | cas_sso | manual_token
    base_url: str = "https://courses.aut.ac.ir"
    extra: dict = field(default_factory=dict)


@dataclass
class NormalizedCourse:
    external_id: str
    code: str
    title: str
    instructor: str = ""
    term: str = "Fall 2026"
    credits: float = 3.0
    color: str = "#6366f1"
    lms_url: str = ""


@dataclass
class NormalizedAttachment:
    name: str
    url: str
    size_bytes: int = 0
    mime_type: str = ""


@dataclass
class NormalizedAssignment:
    external_id: str
    course_external_id: str
    title: str
    description: str = ""
    task_type: str = "assignment"  # assignment | project | quiz | exam | lab | reading
    deadline_at: Optional[datetime] = None
    available_from: Optional[datetime] = None
    status: str = "pending"  # pending | in_progress | submitted | overdue | graded
    grade_score: Optional[float] = None
    grade_max: Optional[float] = None
    feedback: str = ""
    attachments: list[NormalizedAttachment] = field(default_factory=list)
    lms_url: str = ""
    academic_weight: float = 1.0


@dataclass
class LMSSyncPayload:
    courses: list[NormalizedCourse]
    assignments: list[NormalizedAssignment]
    user_display_name: str = ""
    auth_method_used: str = ""
    token: Optional[str] = None
    warnings: list[str] = field(default_factory=list)


class LMSProvider(ABC):
    """Abstract base class for university LMS adapters.

    Implementing this interface allows plugging in Moodle, Canvas, Blackboard,
    Google Classroom, Sharif CW, or any future university LMS cleanly.
    """

    provider_id: str
    display_name: str
    default_base_url: str
    description: str
    supported_auth_methods: list[str]

    @abstractmethod
    async def authenticate_and_fetch(self, credentials: LMSCredentials) -> LMSSyncPayload:
        """Authenticate against the LMS (read-only) and return normalized courses + tasks."""

    async def probe_capabilities(self, base_url: str) -> dict:
        """Optionally inspect public endpoints without credentials."""
        return {"base_url": base_url, "reachable": True}
