from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.ai.assistant import execute_confirmed_action, handle_assistant_message
from app.ai.reports import generate_weekly_report
from app.database import get_db
from app.models.entities import (
    AISettings,
    Assignment,
    AssistantMessage,
    Course,
    Notification,
    StudySession,
    User,
    WeeklyReport,
)
from app.notifications.service import evaluate_smart_notifications, get_or_create_prefs
from app.scheduler.risk import compute_remaining_minutes, get_daily_capacity_map, refresh_user_risk_scores
from app.schemas.dto import (
    AISettingsUpdate,
    AssistantChatRequest,
    AssistantConfirmRequest,
    NotificationPrefsUpdate,
)
from app.security.auth import get_current_user
from app.security.crypto import encrypt_secret

router = APIRouter(tags=["intelligence"])


# --- AI Assistant ---
@router.get("/assistant/messages")
def list_messages(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    msgs = (
        db.query(AssistantMessage)
        .filter(AssistantMessage.user_id == user.id)
        .order_by(AssistantMessage.created_at.asc())
        .limit(80)
        .all()
    )
    return [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "actions": m.actions_json or [],
            "pending_confirmation": m.pending_confirmation_json,
            "confirmation_status": m.confirmation_status,
            "engine_used": m.engine_used,
            "created_at": m.created_at.isoformat(),
        }
        for m in msgs
    ]


@router.post("/assistant/chat")
async def chat_with_assistant(
    payload: AssistantChatRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    msg = await handle_assistant_message(db, user, payload.message.strip())
    return {
        "id": msg.id,
        "role": msg.role,
        "content": msg.content,
        "actions": msg.actions_json or [],
        "pending_confirmation": msg.pending_confirmation_json,
        "confirmation_status": msg.confirmation_status,
        "engine_used": msg.engine_used,
        "created_at": msg.created_at.isoformat(),
    }


@router.post("/assistant/messages/{message_id}/confirm")
def confirm_assistant_action(
    message_id: str,
    payload: AssistantConfirmRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        follow = execute_confirmed_action(db, user, message_id, payload.approved)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {
        "id": follow.id,
        "role": follow.role,
        "content": follow.content,
        "actions": follow.actions_json or [],
        "engine_used": follow.engine_used,
        "created_at": follow.created_at.isoformat(),
    }


@router.delete("/assistant/messages")
def clear_assistant_history(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(AssistantMessage).filter(AssistantMessage.user_id == user.id).delete()
    db.commit()
    return {"ok": True}


# --- Dashboard & Analytics ---
@router.get("/analytics/overview")
def analytics_overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tz = ZoneInfo(user.timezone or "Asia/Tehran")
    now = datetime.now(timezone.utc)
    today = now.astimezone(tz).date()

    risks = refresh_user_risk_scores(db, user.id)
    evaluate_smart_notifications(db, user)

    assignments = db.query(Assignment).filter(Assignment.user_id == user.id, Assignment.is_archived == False).all()
    courses = db.query(Course).filter(Course.user_id == user.id, Course.is_archived == False).all()
    sessions = db.query(StudySession).filter(StudySession.user_id == user.id).all()

    total_active = sum(1 for a in assignments if a.status in ("pending", "in_progress", "overdue"))
    completed_count = sum(1 for a in assignments if a.status in ("submitted", "graded", "completed"))
    pending_count = sum(1 for a in assignments if a.status in ("pending", "in_progress"))
    overdue_count = sum(1 for a in assignments if a.status == "overdue")

    total_est_min = sum(a.estimated_minutes for a in assignments)
    rem_min = sum(compute_remaining_minutes(a, user.velocity_factor) for a in assignments)

    # Upcoming 7-day daily study load vs capacity
    cap_map = get_daily_capacity_map(db, user, today, days=7)
    upcoming_load = []
    for i in range(7):
        d = today + timedelta(days=i)
        iso = d.isoformat()
        planned_min = sum(
            s.duration_minutes
            for s in sessions
            if s.start_at.astimezone(tz).date() == d and s.status in ("planned", "in_progress", "completed")
        )
        upcoming_load.append(
            {
                "date": iso,
                "label": d.strftime("%a %d"),
                "planned_hours": round(planned_min / 60.0, 1),
                "capacity_hours": round(cap_map.get(iso, 240) / 60.0, 1),
            }
        )

    # Past 7-day completed study trend
    study_trend = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        done_min = sum(
            s.duration_minutes
            for s in sessions
            if s.start_at.astimezone(tz).date() == d and s.status == "completed"
        )
        study_trend.append({"date": d.isoformat(), "label": d.strftime("%a"), "hours": round(done_min / 60.0, 1)})

    # Course workload distribution
    course_dist = []
    for c in courses:
        c_tasks = [a for a in assignments if a.course_id == c.id and a.status in ("pending", "in_progress", "overdue")]
        c_rem = sum(compute_remaining_minutes(a, user.velocity_factor) for a in c_tasks)
        course_dist.append(
            {
                "code": c.code or c.title[:10],
                "title": c.title,
                "color": c.color,
                "remaining_hours": round(c_rem / 60.0, 1),
                "active_tasks": len(c_tasks),
            }
        )

    # Priority breakdown
    prio_counts = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for a in assignments:
        if a.status in ("pending", "in_progress", "overdue"):
            prio_counts[a.priority] = prio_counts.get(a.priority, 0) + 1

    # Average grade %
    graded = [a for a in assignments if a.grade_score is not None and a.grade_max and a.grade_max > 0]
    avg_grade_pct = round(sum((a.grade_score / a.grade_max) * 100 for a in graded) / len(graded), 1) if graded else None

    return {
        "kpis": {
            "total_active": total_active,
            "completed": completed_count,
            "pending": pending_count,
            "overdue": overdue_count,
            "total_estimated_hours": round(total_est_min / 60.0, 1),
            "remaining_hours": round(rem_min / 60.0, 1),
            "study_streak_days": user.study_streak_days,
            "velocity_factor": user.velocity_factor,
            "avg_grade_pct": avg_grade_pct,
        },
        "upcoming_load": upcoming_load,
        "study_trend": study_trend,
        "course_distribution": course_dist,
        "priority_breakdown": prio_counts,
        "top_risks": [r for r in risks if r["risk_score"] > 0][:6],
    }


@router.get("/reports/weekly")
def list_weekly_reports(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = (
        db.query(WeeklyReport)
        .filter(WeeklyReport.user_id == user.id)
        .order_by(WeeklyReport.created_at.desc())
        .limit(12)
        .all()
    )
    return [
        {
            "id": r.id,
            "week_start_iso": r.week_start_iso,
            "summary_markdown": r.summary_markdown,
            "metrics": r.metrics_json,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/reports/weekly/generate")
def create_weekly_report(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = generate_weekly_report(db, user)
    return {
        "id": r.id,
        "week_start_iso": r.week_start_iso,
        "summary_markdown": r.summary_markdown,
        "metrics": r.metrics_json,
        "created_at": r.created_at.isoformat(),
    }


# --- Notifications ---
@router.get("/notifications")
def list_notifications(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    items = (
        db.query(Notification)
        .filter(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc())
        .limit(50)
        .all()
    )
    return {
        "unread_count": sum(1 for n in items if not n.is_read),
        "items": [
            {
                "id": n.id,
                "category": n.category,
                "severity": n.severity,
                "title": n.title,
                "message": n.message,
                "assignment_id": n.assignment_id,
                "is_read": n.is_read,
                "created_at": n.created_at.isoformat(),
            }
            for n in items
        ],
    }


@router.post("/notifications/{notif_id}/read")
def mark_read(notif_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.query(Notification).filter(Notification.id == notif_id, Notification.user_id == user.id).first()
    if n:
        n.is_read = True
        db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
def mark_all_read(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(Notification).filter(Notification.user_id == user.id, Notification.is_read == False).update({"is_read": True})
    db.commit()
    return {"ok": True}


@router.get("/notifications/preferences")
def get_notif_prefs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = get_or_create_prefs(db, user.id)
    return {
        "upcoming_deadline_enabled": p.upcoming_deadline_enabled,
        "upcoming_deadline_hours": p.upcoming_deadline_hours,
        "overdue_enabled": p.overdue_enabled,
        "new_lms_assignment_enabled": p.new_lms_assignment_enabled,
        "changed_deadline_enabled": p.changed_deadline_enabled,
        "daily_plan_enabled": p.daily_plan_enabled,
        "missed_session_enabled": p.missed_session_enabled,
        "schedule_conflict_enabled": p.schedule_conflict_enabled,
        "quiet_hours_start": p.quiet_hours_start,
        "quiet_hours_end": p.quiet_hours_end,
    }


@router.put("/notifications/preferences")
def update_notif_prefs(
    payload: NotificationPrefsUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    p = get_or_create_prefs(db, user.id)
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    db.commit()
    return {"ok": True}


# --- AI Provider Settings ---
@router.get("/settings/ai")
def get_ai_settings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cfg = db.query(AISettings).filter(AISettings.user_id == user.id).first()
    if not cfg:
        return {"provider": "hybrid", "model_name": "", "endpoint_url": "", "has_api_key": False}
    return {
        "provider": cfg.provider,
        "model_name": cfg.model_name,
        "endpoint_url": cfg.endpoint_url,
        "has_api_key": bool(cfg.encrypted_api_key),
    }


@router.put("/settings/ai")
def update_ai_settings(
    payload: AISettingsUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cfg = db.query(AISettings).filter(AISettings.user_id == user.id).first()
    if not cfg:
        cfg = AISettings(user_id=user.id)
        db.add(cfg)
    cfg.provider = payload.provider
    cfg.model_name = payload.model_name.strip()
    cfg.endpoint_url = payload.endpoint_url.strip()
    if payload.api_key is not None:
        cfg.encrypted_api_key = encrypt_secret(payload.api_key.strip()) if payload.api_key.strip() else None
    db.commit()
    return {"ok": True, "has_api_key": bool(cfg.encrypted_api_key)}
