from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.entities import (
    Assignment,
    Notification,
    NotificationPreference,
    StudySession,
    User,
)


def get_or_create_prefs(db: Session, user_id: str) -> NotificationPreference:
    prefs = db.query(NotificationPreference).filter(NotificationPreference.user_id == user_id).first()
    if not prefs:
        prefs = NotificationPreference(user_id=user_id)
        db.add(prefs)
        db.commit()
        db.refresh(prefs)
    return prefs


def _add_dedup(db: Session, user_id: str, category: str, severity: str, title: str, message: str, dedup_key: str, assignment_id=None) -> bool:
    if db.query(Notification).filter(Notification.user_id == user_id, Notification.dedup_key == dedup_key).first():
        return False
    db.add(
        Notification(
            user_id=user_id,
            category=category,
            severity=severity,
            title=title,
            message=message,
            assignment_id=assignment_id,
            dedup_key=dedup_key,
        )
    )
    return True


def evaluate_smart_notifications(db: Session, user: User) -> int:
    """Scan upcoming deadlines, overdue tasks, and missed sessions respecting user preferences."""
    prefs = get_or_create_prefs(db, user.id)
    now = datetime.now(timezone.utc)
    today_iso = now.date().isoformat()
    created = 0

    assignments = (
        db.query(Assignment)
        .filter(
            Assignment.user_id == user.id,
            Assignment.is_archived == False,
            Assignment.status.in_(["pending", "in_progress", "overdue"]),
        )
        .all()
    )

    for a in assignments:
        if not a.deadline_at:
            continue
        dl = a.deadline_at if a.deadline_at.tzinfo else a.deadline_at.replace(tzinfo=timezone.utc)
        hours_left = (dl - now).total_seconds() / 3600.0
        if hours_left < 0 and prefs.overdue_enabled:
            if _add_dedup(
                db,
                user.id,
                "overdue",
                "critical",
                f"Overdue: {a.title[:70]}",
                f"Passed deadline by {abs(hours_left):.0f}h. Use Smart Reschedule to recover cleanly.",
                f"overdue_{a.id}_{today_iso}",
                a.id,
            ):
                created += 1
        elif 0 <= hours_left <= prefs.upcoming_deadline_hours and prefs.upcoming_deadline_enabled:
            bucket = "24h" if hours_left <= 24 else "48h"
            if _add_dedup(
                db,
                user.id,
                "upcoming_deadline",
                "warning" if hours_left <= 24 else "info",
                f"Due in {hours_left:.0f}h: {a.title[:65]}",
                f"Priority {a.priority.upper()} · {a.progress_pct}% complete.",
                f"due_{bucket}_{a.id}",
                a.id,
            ):
                created += 1

    if prefs.missed_session_enabled:
        missed = (
            db.query(StudySession)
            .filter(
                StudySession.user_id == user.id,
                StudySession.status == "planned",
                StudySession.end_at < now - timedelta(minutes=30),
            )
            .all()
        )
        if missed:
            if _add_dedup(
                db,
                user.id,
                "missed_session",
                "warning",
                f"{len(missed)} missed study session(s)",
                "You have past planned sessions still open. Ask the AI assistant to rearrange safely.",
                f"missed_{today_iso}_{len(missed)}",
            ):
                created += 1

    if created:
        db.commit()
    return created
