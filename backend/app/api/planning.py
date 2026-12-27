from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.ai.nl_parser import parse_availability_constraints
from app.database import get_db
from app.models.entities import (
    Assignment,
    AvailabilityOverride,
    AvailabilityRule,
    CalendarEvent,
    RecurringEvent,
    StudySession,
    User,
)
from app.scheduler.engine import build_exam_prep_plan, generate_schedule
from app.scheduler.risk import get_daily_capacity_map, refresh_user_risk_scores
from app.schemas.dto import (
    AvailabilityOverrideRequest,
    AvailabilityRuleItem,
    CalendarEventCreateRequest,
    ExamPlanRequest,
    NaturalLanguageAvailabilityRequest,
    RecurringEventRequest,
    ScheduleGenerateRequest,
    StudySessionCreateRequest,
    StudySessionUpdateRequest,
)
from app.security.auth import get_current_user

router = APIRouter(tags=["planning"])


def _serialize_session(s: StudySession) -> dict:
    a = s.assignment
    return {
        "id": s.id,
        "assignment_id": s.assignment_id,
        "course_code": a.course.code if (a and a.course) else "",
        "course_title": a.course.title if (a and a.course) else "General",
        "course_instructor": a.course.instructor if (a and a.course) else "",
        "course_color": a.course.color if (a and a.course) else "#6366f1",
        "priority": a.priority if a else "medium",
        "difficulty": a.difficulty if a else 3,
        "status_assignment": a.status if a else "pending",
        "deadline_at": a.deadline_at.isoformat() if (a and a.deadline_at) else None,
        "estimated_minutes": a.estimated_minutes if a else 0,
        "progress_pct": a.progress_pct if a else 0,
        "description": a.description if a else "",
        "lms_url": a.lms_url if a else None,
        "title": s.title,
        "start_at": s.start_at.isoformat(),
        "end_at": s.end_at.isoformat(),
        "duration_minutes": s.duration_minutes,
        "status": s.status,
        "is_locked": s.is_locked,
        "is_buffer": s.is_buffer,
        "source": s.source,
        "rationale": s.rationale,
    }


def _serialize_result(res) -> dict:
    return {
        "status": res.status,
        "solver_used": res.solver_used,
        "horizon_days": res.horizon_days,
        "sessions": [
            {
                "assignment_id": s.assignment_id,
                "title": s.title,
                "start_at": s.start_at.isoformat(),
                "end_at": s.end_at.isoformat(),
                "duration_minutes": s.duration_minutes,
                "priority": s.priority,
                "course_code": s.course_code,
                "rationale": s.rationale,
            }
            for s in res.sessions
        ],
        "daily_load": res.daily_load,
        "unscheduled": res.unscheduled,
        "warnings": res.warnings,
        "explanation": res.explanation,
        "total_scheduled_minutes": res.total_scheduled_minutes,
        "total_remaining_minutes": res.total_remaining_minutes,
        "total_capacity_minutes": res.total_capacity_minutes,
        "overloaded_days": res.overloaded_days,
        "solve_time_ms": res.solve_time_ms,
    }


# --- Availability ---
@router.get("/availability")
def get_availability(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rules = (
        db.query(AvailabilityRule)
        .filter(AvailabilityRule.user_id == user.id)
        .order_by(AvailabilityRule.day_of_week)
        .all()
    )
    overrides = (
        db.query(AvailabilityOverride)
        .filter(AvailabilityOverride.user_id == user.id)
        .order_by(AvailabilityOverride.date_iso)
        .all()
    )
    recurring = db.query(RecurringEvent).filter(RecurringEvent.user_id == user.id).all()
    return {
        "rules": [
            {
                "day_of_week": r.day_of_week,
                "available_minutes": r.available_minutes,
                "preferred_start_hour": r.preferred_start_hour,
                "preferred_end_hour": r.preferred_end_hour,
                "windows_json": r.windows_json or [],
                "max_session_minutes": r.max_session_minutes,
                "break_minutes": r.break_minutes,
                "is_enabled": r.is_enabled,
            }
            for r in rules
        ],
        "overrides": [
            {
                "id": o.id,
                "date_iso": o.date_iso,
                "available_minutes": o.available_minutes,
                "blocked_windows": o.blocked_windows_json or [],
                "note": o.note,
            }
            for o in overrides
        ],
        "recurring_events": [
            {
                "id": e.id,
                "title": e.title,
                "day_of_week": e.day_of_week,
                "start_minute": e.start_minute,
                "end_minute": e.end_minute,
                "event_type": e.event_type,
                "color": e.color,
            }
            for e in recurring
        ],
    }


@router.put("/availability/rules")
def update_availability_rules(
    rules: list[AvailabilityRuleItem],
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.scheduler.risk import compute_windows_minutes

    for item in rules:
        data = item.model_dump()
        if data.get("windows_json"):
            data["available_minutes"] = compute_windows_minutes(data["windows_json"])
        existing = (
            db.query(AvailabilityRule)
            .filter(AvailabilityRule.user_id == user.id, AvailabilityRule.day_of_week == item.day_of_week)
            .first()
        )
        if existing:
            for k, v in data.items():
                setattr(existing, k, v)
        else:
            db.add(AvailabilityRule(user_id=user.id, **data))
    db.commit()
    refresh_user_risk_scores(db, user.id)
    return {"ok": True}


@router.post("/availability/overrides")
def upsert_override(
    payload: AvailabilityOverrideRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    existing = (
        db.query(AvailabilityOverride)
        .filter(AvailabilityOverride.user_id == user.id, AvailabilityOverride.date_iso == payload.date_iso)
        .first()
    )
    if existing:
        existing.available_minutes = payload.available_minutes
        existing.blocked_windows_json = payload.blocked_windows_json
        existing.note = payload.note
    else:
        db.add(
            AvailabilityOverride(
                user_id=user.id,
                date_iso=payload.date_iso,
                available_minutes=payload.available_minutes,
                blocked_windows_json=payload.blocked_windows_json,
                note=payload.note,
            )
        )
    db.commit()
    return {"ok": True}


@router.delete("/availability/overrides/{override_id}")
def delete_override(override_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(AvailabilityOverride).filter(
        AvailabilityOverride.id == override_id, AvailabilityOverride.user_id == user.id
    ).delete()
    db.commit()
    return {"ok": True}


@router.post("/availability/natural-language")
def apply_nl_availability(
    payload: NaturalLanguageAvailabilityRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tz = ZoneInfo(user.timezone or "Asia/Tehran")
    today = datetime.now(timezone.utc).astimezone(tz).date()
    parsed = parse_availability_constraints(payload.text, today)
    if not parsed:
        raise HTTPException(
            status_code=422,
            detail="Could not extract day/hour constraints. Try: 'I have 5 hours today, 3 hours tomorrow, and 6 hours on Thursday.'",
        )
    for item in parsed:
        ov = (
            db.query(AvailabilityOverride)
            .filter(AvailabilityOverride.user_id == user.id, AvailabilityOverride.date_iso == item["date_iso"])
            .first()
        )
        if ov:
            ov.available_minutes = item["available_minutes"]
            ov.note = f"NL: {item['hours']:.1f}h"
        else:
            db.add(
                AvailabilityOverride(
                    user_id=user.id,
                    date_iso=item["date_iso"],
                    available_minutes=item["available_minutes"],
                    note=f"NL: {item['hours']:.1f}h",
                )
            )
    db.commit()
    schedule_result = None
    if payload.reoptimize:
        schedule_result = _serialize_result(generate_schedule(db, user, horizon_days=14, persist=True, source_tag="optimizer"))
    return {"parsed": parsed, "schedule": schedule_result}


@router.post("/availability/recurring", status_code=201)
def create_recurring(payload: RecurringEventRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ev = RecurringEvent(user_id=user.id, **payload.model_dump())
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return {"id": ev.id, **payload.model_dump()}


@router.delete("/availability/recurring/{event_id}")
def delete_recurring(event_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(RecurringEvent).filter(RecurringEvent.id == event_id, RecurringEvent.user_id == user.id).delete()
    db.commit()
    return {"ok": True}


# --- Optimization Engine ---
@router.post("/schedule/generate")
def run_optimizer(
    payload: ScheduleGenerateRequest = ScheduleGenerateRequest(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    res = generate_schedule(
        db,
        user,
        horizon_days=payload.horizon_days,
        persist=payload.persist,
        preserve_locked=payload.preserve_locked,
        override_daily_minutes=payload.override_daily_minutes,
        extra_assignments=payload.extra_assignments,
        focus_assignment_id=payload.focus_assignment_id,
    )
    return _serialize_result(res)


@router.post("/schedule/what-if")
def run_what_if(
    payload: ScheduleGenerateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Non-destructive scenario simulation (never mutates DB)."""
    res = generate_schedule(
        db,
        user,
        horizon_days=payload.horizon_days,
        persist=False,
        preserve_locked=payload.preserve_locked,
        override_daily_minutes=payload.override_daily_minutes,
        extra_assignments=payload.extra_assignments,
    )
    return _serialize_result(res)


@router.post("/schedule/exam-prep")
def create_exam_prep(
    payload: ExamPlanRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return build_exam_prep_plan(db, user, payload.subject, payload.exam_date, payload.total_hours, persist=True)


# --- Calendar & Interactive Sessions ---
@router.get("/calendar")
def get_calendar_view(
    start: str = Query(..., description="ISO date YYYY-MM-DD"),
    end: str = Query(..., description="ISO date YYYY-MM-DD"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tz = ZoneInfo(user.timezone or "Asia/Tehran")
    start_dt = datetime.fromisoformat(f"{start}T00:00:00").replace(tzinfo=tz).astimezone(timezone.utc)
    end_dt = datetime.fromisoformat(f"{end}T23:59:59").replace(tzinfo=tz).astimezone(timezone.utc)

    sessions = (
        db.query(StudySession)
        .filter(StudySession.user_id == user.id, StudySession.end_at >= start_dt, StudySession.start_at <= end_dt)
        .order_by(StudySession.start_at.asc())
        .all()
    )
    events = (
        db.query(CalendarEvent)
        .filter(CalendarEvent.user_id == user.id, CalendarEvent.end_at >= start_dt, CalendarEvent.start_at <= end_dt)
        .order_by(CalendarEvent.start_at.asc())
        .all()
    )
    deadlines = (
        db.query(Assignment)
        .filter(
            Assignment.user_id == user.id,
            Assignment.is_archived == False,
            Assignment.deadline_at >= start_dt,
            Assignment.deadline_at <= end_dt,
        )
        .order_by(Assignment.deadline_at.asc())
        .all()
    )
    recurring = db.query(RecurringEvent).filter(RecurringEvent.user_id == user.id).all()
    start_date = datetime.fromisoformat(start).date()
    end_date = datetime.fromisoformat(end).date()
    days_span = max(1, min(62, (end_date - start_date).days + 1))
    cap_map = get_daily_capacity_map(db, user, start_date, days=days_span)

    return {
        "sessions": [_serialize_session(s) for s in sessions],
        "events": [
            {
                "id": e.id,
                "title": e.title,
                "event_type": e.event_type,
                "start_at": e.start_at.isoformat(),
                "end_at": e.end_at.isoformat(),
                "all_day": e.all_day,
                "color": e.color,
                "notes": e.notes,
                "blocks_study": e.blocks_study,
            }
            for e in events
        ],
        "deadlines": [
            {
                "id": a.id,
                "title": a.title,
                "course_code": a.course.code if a.course else "",
                "course_color": a.course.color if a.course else "#64748b",
                "task_type": a.task_type,
                "priority": a.priority,
                "status": a.status,
                "progress_pct": a.progress_pct,
                "deadline_at": a.deadline_at.isoformat(),
                "risk_score": a.risk_score,
            }
            for a in deadlines
        ],
        "recurring_events": [
            {
                "id": r.id,
                "title": r.title,
                "day_of_week": r.day_of_week,
                "start_minute": r.start_minute,
                "end_minute": r.end_minute,
                "event_type": r.event_type,
                "color": r.color,
            }
            for r in recurring
        ],
        "daily_capacity": cap_map,
    }


@router.post("/sessions", status_code=201)
def create_session(
    payload: StudySessionCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    dur = int((payload.end_at - payload.start_at).total_seconds() // 60)
    if dur < 15:
        raise HTTPException(status_code=400, detail="Session duration must be at least 15 minutes.")
    s = StudySession(
        user_id=user.id,
        assignment_id=payload.assignment_id,
        title=payload.title,
        start_at=payload.start_at,
        end_at=payload.end_at,
        duration_minutes=dur,
        is_locked=payload.is_locked,
        source="manual",
        rationale=payload.rationale,
    )
    db.add(s)
    db.commit()
    db.refresh(s)
    return _serialize_session(s)


@router.patch("/sessions/{session_id}")
def update_session(
    session_id: str,
    payload: StudySessionUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    s = db.query(StudySession).filter(StudySession.id == session_id, StudySession.user_id == user.id).first()
    if not s:
        raise HTTPException(status_code=404, detail="Study session not found.")

    was_completed = s.status == "completed"
    if payload.title is not None:
        s.title = payload.title
    if payload.start_at is not None:
        s.start_at = payload.start_at
        s.is_locked = True  # Preserve user drag-and-drop moves on future optimizations
    if payload.end_at is not None:
        s.end_at = payload.end_at
        s.is_locked = True
    if payload.start_at is not None or payload.end_at is not None:
        dur = int((s.end_at - s.start_at).total_seconds() // 60)
        if dur < 15:
            raise HTTPException(status_code=400, detail="Session duration must be at least 15 minutes.")
        s.duration_minutes = dur
    if payload.is_locked is not None:
        s.is_locked = payload.is_locked
    if payload.status is not None:
        s.status = payload.status

    # Credit actual minutes & streak when marking a study session complete
    if s.status == "completed" and not was_completed:
        if s.assignment_id:
            a = db.get(Assignment, s.assignment_id)
            if a:
                a.actual_minutes += s.duration_minutes
                if a.estimated_minutes > 0:
                    gain = int(round((s.duration_minutes / a.estimated_minutes) * 100))
                    a.progress_pct = min(100, a.progress_pct + max(5, gain))
                    if a.progress_pct == 100 and a.status in ("pending", "in_progress", "overdue"):
                        a.status = "completed"
                    elif a.status == "pending":
                        a.status = "in_progress"
        today_iso = datetime.now(timezone.utc).date().isoformat()
        if user.last_study_date != today_iso:
            yesterday_iso = (datetime.now(timezone.utc).date() - timedelta(days=1)).isoformat()
            user.study_streak_days = (user.study_streak_days + 1) if user.last_study_date == yesterday_iso else max(1, user.study_streak_days)
            user.last_study_date = today_iso

    db.commit()
    db.refresh(s)
    refresh_user_risk_scores(db, user.id)
    return _serialize_session(s)


@router.delete("/sessions/{session_id}")
def delete_session(session_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(StudySession).filter(StudySession.id == session_id, StudySession.user_id == user.id).delete()
    db.commit()
    return {"ok": True}


@router.post("/calendar/events", status_code=201)
def create_calendar_event(
    payload: CalendarEventCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = CalendarEvent(user_id=user.id, **payload.model_dump())
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return {"id": ev.id, **payload.model_dump()}


@router.delete("/calendar/events/{event_id}")
def delete_calendar_event(event_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(CalendarEvent).filter(CalendarEvent.id == event_id, CalendarEvent.user_id == user.id).delete()
    db.commit()
    return {"ok": True}
