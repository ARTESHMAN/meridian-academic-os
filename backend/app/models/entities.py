from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Tehran")
    theme: Mapped[str] = mapped_column(String(16), default="dark")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    # Adaptive multiplier calibrated from actual/estimated completion ratios (0.7 to 1.8)
    velocity_factor: Mapped[float] = mapped_column(Float, default=1.0)
    study_streak_days: Mapped[int] = mapped_column(Integer, default=0)
    last_study_date: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    courses: Mapped[list["Course"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    assignments: Mapped[list["Assignment"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    lms_connections: Mapped[list["LMSConnection"]] = relationship(back_populates="user", cascade="all, delete-orphan")


class LMSConnection(Base):
    __tablename__ = "lms_connections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True, nullable=False)
    provider_id: Mapped[str] = mapped_column(String(64), nullable=False, default="aut_moodle")
    display_name: Mapped[str] = mapped_column(String(160), nullable=False, default="AUT LMS (courses.aut.ac.ir)")
    base_url: Mapped[str] = mapped_column(String(512), nullable=False, default="https://courses.aut.ac.ir")
    auth_method: Mapped[str] = mapped_column(String(32), default="auto")  # auto | moodle_token | moodle_form | cas_sso
    username_masked: Mapped[str] = mapped_column(String(120), default="")
    encrypted_credentials: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    encrypted_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    persist_password: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(32), default="disconnected")  # connected | disconnected | error | challenge_required | syncing
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    challenge_hint: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    auto_sync_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sync_interval_minutes: Mapped[int] = mapped_column(Integer, default=60)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    user: Mapped["User"] = relationship(back_populates="lms_connections")
    sync_logs: Mapped[list["SyncLog"]] = relationship(back_populates="connection", cascade="all, delete-orphan")


class SyncLog(Base):
    __tablename__ = "sync_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    connection_id: Mapped[str] = mapped_column(ForeignKey("lms_connections.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(32), default="success")  # success | partial | error | challenge_required
    courses_found: Mapped[int] = mapped_column(Integer, default=0)
    assignments_added: Mapped[int] = mapped_column(Integer, default=0)
    assignments_updated: Mapped[int] = mapped_column(Integer, default=0)
    deadlines_changed: Mapped[int] = mapped_column(Integer, default=0)
    diff_summary_json: Mapped[list] = mapped_column(JSON, default=list)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    connection: Mapped["LMSConnection"] = relationship(back_populates="sync_logs")


class Course(Base):
    __tablename__ = "courses"
    __table_args__ = (UniqueConstraint("user_id", "external_id", name="uq_course_user_ext"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    source_provider: Mapped[str] = mapped_column(String(64), default="manual")
    code: Mapped[str] = mapped_column(String(48), default="")
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    instructor: Mapped[str] = mapped_column(String(160), default="")
    term: Mapped[str] = mapped_column(String(64), default="Fall 2026")
    credits: Mapped[float] = mapped_column(Float, default=3.0)
    color: Mapped[str] = mapped_column(String(24), default="#6366f1")
    lms_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    user: Mapped["User"] = relationship(back_populates="courses")
    assignments: Mapped[list["Assignment"]] = relationship(back_populates="course", cascade="all, delete-orphan")


class Assignment(Base):
    __tablename__ = "assignments"
    __table_args__ = (UniqueConstraint("user_id", "external_id", name="uq_assignment_user_ext"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[Optional[str]] = mapped_column(ForeignKey("courses.id", ondelete="SET NULL"), index=True, nullable=True)
    external_id: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    source_provider: Mapped[str] = mapped_column(String(64), default="manual")
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    task_type: Mapped[str] = mapped_column(String(32), default="assignment")  # assignment | project | quiz | exam | lab | reading
    deadline_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), index=True, nullable=True)
    available_from: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    estimated_minutes: Mapped[int] = mapped_column(Integer, default=120)
    actual_minutes: Mapped[int] = mapped_column(Integer, default=0)
    difficulty: Mapped[int] = mapped_column(Integer, default=3)  # 1 (trivial) to 5 (very hard)
    priority: Mapped[str] = mapped_column(String(16), default="medium")  # critical | high | medium | low
    academic_weight: Mapped[float] = mapped_column(Float, default=1.0)  # relative course grade weight (e.g. % or factor)
    progress_pct: Mapped[int] = mapped_column(Integer, default=0)  # 0..100
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)  # pending | in_progress | submitted | overdue | graded | completed

    grade_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    grade_max: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    feedback: Mapped[str] = mapped_column(Text, default="")
    attachments_json: Mapped[list] = mapped_column(JSON, default=list)
    subtasks_json: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    tags_json: Mapped[list] = mapped_column(JSON, default=list)
    user_overrides_json: Mapped[dict] = mapped_column(JSON, default=dict)
    source_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    lms_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    risk_score: Mapped[float] = mapped_column(Float, default=0.0)  # 0..100 computed by risk engine
    risk_level: Mapped[str] = mapped_column(String(16), default="low")  # low | moderate | high | critical
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    user: Mapped["User"] = relationship(back_populates="assignments")
    course: Mapped[Optional["Course"]] = relationship(back_populates="assignments")
    sessions: Mapped[list["StudySession"]] = relationship(back_populates="assignment", cascade="all, delete-orphan")


class AssignmentDependency(Base):
    __tablename__ = "assignment_dependencies"
    __table_args__ = (UniqueConstraint("assignment_id", "depends_on_id", name="uq_dep_pair"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    assignment_id: Mapped[str] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True)
    depends_on_id: Mapped[str] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True)


class AvailabilityRule(Base):
    __tablename__ = "availability_rules"
    __table_args__ = (UniqueConstraint("user_id", "day_of_week", name="uq_avail_user_day"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)  # 0=Monday .. 6=Sunday
    available_minutes: Mapped[int] = mapped_column(Integer, default=240)
    preferred_start_hour: Mapped[int] = mapped_column(Integer, default=9)
    preferred_end_hour: Mapped[int] = mapped_column(Integer, default=22)
    # Optional multiple free windows per day: [{"start": "15:00", "end": "16:00"}, {"start": "20:00", "end": "21:00"}]
    windows_json: Mapped[list] = mapped_column(JSON, default=list)
    max_session_minutes: Mapped[int] = mapped_column(Integer, default=120)
    break_minutes: Mapped[int] = mapped_column(Integer, default=30)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class AvailabilityOverride(Base):
    __tablename__ = "availability_overrides"
    __table_args__ = (UniqueConstraint("user_id", "date_iso", name="uq_avail_override_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    date_iso: Mapped[str] = mapped_column(String(10), nullable=False)  # YYYY-MM-DD
    available_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    blocked_windows_json: Mapped[list] = mapped_column(JSON, default=list)  # [{"start_hour": 14, "end_hour": 16, "reason": "..."}]
    note: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class RecurringEvent(Base):
    __tablename__ = "recurring_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)  # 0=Mon .. 6=Sun
    start_minute: Mapped[int] = mapped_column(Integer, nullable=False)  # minutes from midnight
    end_minute: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), default="class")  # class | lab | personal | work | gym
    color: Mapped[str] = mapped_column(String(24), default="#64748b")


class StudySession(Base):
    __tablename__ = "study_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    assignment_id: Mapped[Optional[str]] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True, nullable=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="planned")  # planned | in_progress | completed | missed
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False)
    is_buffer: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(24), default="optimizer")  # optimizer | manual | ai | exam_mode
    rationale: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    assignment: Mapped[Optional["Assignment"]] = relationship(back_populates="sessions")


class CalendarEvent(Base):
    __tablename__ = "calendar_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    course_id: Mapped[Optional[str]] = mapped_column(ForeignKey("courses.id", ondelete="SET NULL"), nullable=True)
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    event_type: Mapped[str] = mapped_column(String(32), default="personal")  # personal | exam | milestone | meeting
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True, nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    all_day: Mapped[bool] = mapped_column(Boolean, default=False)
    color: Mapped[str] = mapped_column(String(24), default="#0ea5e9")
    notes: Mapped[str] = mapped_column(Text, default="")
    blocks_study: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(48), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="info")  # info | warning | critical | success
    title: Mapped[str] = mapped_column(String(240), nullable=False)
    message: Mapped[str] = mapped_column(Text, default="")
    assignment_id: Mapped[Optional[str]] = mapped_column(ForeignKey("assignments.id", ondelete="SET NULL"), nullable=True)
    dedup_key: Mapped[Optional[str]] = mapped_column(String(180), index=True, nullable=True)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class NotificationPreference(Base):
    __tablename__ = "notification_preferences"
    __table_args__ = (UniqueConstraint("user_id", name="uq_notif_pref_user"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    upcoming_deadline_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    upcoming_deadline_hours: Mapped[int] = mapped_column(Integer, default=48)
    overdue_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    new_lms_assignment_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    changed_deadline_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    daily_plan_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    missed_session_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    schedule_conflict_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    quiet_hours_start: Mapped[int] = mapped_column(Integer, default=23)
    quiet_hours_end: Mapped[int] = mapped_column(Integer, default=7)


class AssistantMessage(Base):
    __tablename__ = "assistant_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    actions_json: Mapped[list] = mapped_column(JSON, default=list)
    pending_confirmation_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    confirmation_status: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)  # pending | approved | rejected
    engine_used: Mapped[str] = mapped_column(String(48), default="meridian-hybrid")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class WeeklyReport(Base):
    __tablename__ = "weekly_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    week_start_iso: Mapped[str] = mapped_column(String(10), nullable=False)
    summary_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    metrics_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class AISettings(Base):
    __tablename__ = "ai_settings"
    __table_args__ = (UniqueConstraint("user_id", name="uq_ai_settings_user"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(32), default="hybrid")  # hybrid | gemini | openai | ollama
    model_name: Mapped[str] = mapped_column(String(120), default="")
    endpoint_url: Mapped[str] = mapped_column(String(512), default="")
    encrypted_api_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)
