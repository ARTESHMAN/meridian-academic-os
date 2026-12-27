from __future__ import annotations

from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, Field


# --- Auth ---
class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=160)
    password: str = Field(..., min_length=6, max_length=128)
    timezone: str = "Asia/Tehran"


class LoginRequest(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: str
    email: str
    full_name: str
    timezone: str
    theme: str
    is_demo: bool
    velocity_factor: float
    study_streak_days: int


class UserUpdateRequest(BaseModel):
    full_name: Optional[str] = None
    timezone: Optional[str] = None
    theme: Optional[str] = None


# --- LMS ---
class LMSConnectRequest(BaseModel):
    provider_id: str = "aut_moodle"
    base_url: str = "https://courses.aut.ac.ir"
    auth_method: str = "auto"  # auto | moodle_token | manual_token | moodle_form | cas_sso | sandbox
    username: str = ""
    password: str = ""
    token: str = ""
    persist_password: bool = False
    auto_sync_enabled: bool = True
    sync_interval_minutes: int = Field(default=60, ge=15, le=1440)


class LMSSyncTriggerRequest(BaseModel):
    username: str = ""
    password: str = ""
    token: str = ""


# --- Courses & Assignments ---
class CourseCreateRequest(BaseModel):
    code: str = ""
    title: str = Field(..., min_length=2, max_length=255)
    instructor: str = ""
    term: str = "Fall 2026"
    credits: float = 3.0
    color: str = "#6366f1"


class AssignmentCreateRequest(BaseModel):
    course_id: Optional[str] = None
    title: str = Field(..., min_length=2, max_length=300)
    description: str = ""
    task_type: str = "assignment"
    deadline_at: Optional[datetime] = None
    estimated_minutes: int = Field(default=0, ge=0, le=6000)
    difficulty: Optional[int] = Field(default=None, ge=1, le=5)
    priority: Optional[str] = None
    academic_weight: float = 5.0
    notes: str = ""


class AssignmentUpdateRequest(BaseModel):
    course_id: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    task_type: Optional[str] = None
    deadline_at: Optional[datetime] = None
    estimated_minutes: Optional[int] = Field(default=None, ge=0, le=6000)
    actual_minutes: Optional[int] = Field(default=None, ge=0, le=10000)
    difficulty: Optional[int] = Field(default=None, ge=1, le=5)
    priority: Optional[str] = None
    academic_weight: Optional[float] = None
    progress_pct: Optional[int] = Field(default=None, ge=0, le=100)
    status: Optional[str] = None
    notes: Optional[str] = None
    subtasks_json: Optional[list[dict[str, Any]]] = None
    tags_json: Optional[list[str]] = None


class DependencyRequest(BaseModel):
    depends_on_id: str


# --- Availability & Planning ---
class AvailabilityRuleItem(BaseModel):
    day_of_week: int = Field(..., ge=0, le=6)
    available_minutes: int = Field(..., ge=0, le=960)
    preferred_start_hour: int = Field(default=9, ge=0, le=23)
    preferred_end_hour: int = Field(default=22, ge=1, le=24)
    windows_json: list[dict[str, str]] = Field(default_factory=list)
    max_session_minutes: int = Field(default=120, ge=30, le=300)
    break_minutes: int = Field(default=30, ge=10, le=120)
    is_enabled: bool = True


class AvailabilityOverrideRequest(BaseModel):
    date_iso: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    available_minutes: int = Field(..., ge=0, le=960)
    blocked_windows_json: list[dict[str, Any]] = Field(default_factory=list)
    note: str = ""


class NaturalLanguageAvailabilityRequest(BaseModel):
    text: str = Field(..., min_length=3, max_length=1000)
    reoptimize: bool = True


class RecurringEventRequest(BaseModel):
    title: str
    day_of_week: int = Field(..., ge=0, le=6)
    start_minute: int = Field(..., ge=0, le=1439)
    end_minute: int = Field(..., ge=1, le=1440)
    event_type: str = "class"
    color: str = "#64748b"


class ScheduleGenerateRequest(BaseModel):
    horizon_days: int = Field(default=14, ge=1, le=30)
    preserve_locked: bool = True
    persist: bool = True
    override_daily_minutes: Optional[dict[str, int]] = None
    extra_assignments: Optional[list[dict[str, Any]]] = None
    focus_assignment_id: Optional[str] = None


class ExamPlanRequest(BaseModel):
    subject: str
    exam_date: datetime
    total_hours: float = Field(default=12.0, ge=1.0, le=100.0)


class StudySessionCreateRequest(BaseModel):
    assignment_id: Optional[str] = None
    title: str
    start_at: datetime
    end_at: datetime
    is_locked: bool = True
    rationale: str = "Manually scheduled"


class StudySessionUpdateRequest(BaseModel):
    title: Optional[str] = None
    start_at: Optional[datetime] = None
    end_at: Optional[datetime] = None
    status: Optional[str] = None
    is_locked: Optional[bool] = None


class CalendarEventCreateRequest(BaseModel):
    title: str
    event_type: str = "personal"
    course_id: Optional[str] = None
    start_at: datetime
    end_at: datetime
    all_day: bool = False
    color: str = "#0ea5e9"
    notes: str = ""
    blocks_study: bool = True


# --- Assistant & Settings ---
class AssistantChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2500)


class AssistantConfirmRequest(BaseModel):
    approved: bool


class NotificationPrefsUpdate(BaseModel):
    upcoming_deadline_enabled: Optional[bool] = None
    upcoming_deadline_hours: Optional[int] = Field(default=None, ge=6, le=168)
    overdue_enabled: Optional[bool] = None
    new_lms_assignment_enabled: Optional[bool] = None
    changed_deadline_enabled: Optional[bool] = None
    daily_plan_enabled: Optional[bool] = None
    missed_session_enabled: Optional[bool] = None
    schedule_conflict_enabled: Optional[bool] = None
    quiet_hours_start: Optional[int] = Field(default=None, ge=0, le=23)
    quiet_hours_end: Optional[int] = Field(default=None, ge=0, le=23)


class AISettingsUpdate(BaseModel):
    provider: str = "hybrid"  # hybrid | gemini | openai | ollama
    model_name: str = ""
    endpoint_url: str = ""
    api_key: Optional[str] = None  # leave None to keep existing; "" to clear
