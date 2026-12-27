from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models.entities import Assignment, StudySession, User, WeeklyReport
from app.scheduler.risk import compute_remaining_minutes, refresh_user_risk_scores


def generate_weekly_report(db: Session, user: User) -> WeeklyReport:
    now = datetime.now(timezone.utc)
    week_start = (now - timedelta(days=now.weekday())).date()
    assignments = db.query(Assignment).filter(Assignment.user_id == user.id, Assignment.is_archived == False).all()
    sessions = (
        db.query(StudySession)
        .filter(StudySession.user_id == user.id, StudySession.start_at >= now - timedelta(days=7))
        .all()
    )
    risks = refresh_user_risk_scores(db, user.id)

    completed = [a for a in assignments if a.status in ("submitted", "graded", "completed")]
    overdue = [a for a in assignments if a.status == "overdue"]
    active = [a for a in assignments if a.status in ("pending", "in_progress", "overdue")]
    rem_hours = sum(compute_remaining_minutes(a, user.velocity_factor) for a in active) / 60.0
    study_hours = sum(s.duration_minutes for s in sessions if s.status == "completed") / 60.0
    planned_hours = sum(s.duration_minutes for s in sessions) / 60.0
    high_risk = [r for r in risks if r["risk_level"] in ("high", "critical")]

    lines = [
        f"## Weekly Academic Review — Week of {week_start.isoformat()}",
        "",
        f"- **Active Workload**: {len(active)} tasks (**{rem_hours:.1f}h** buffered remaining)",
        f"- **Completed Total**: {len(completed)} tasks | **Overdue**: {len(overdue)}",
        f"- **Study Execution**: **{study_hours:.1f}h** completed of **{planned_hours:.1f}h** planned",
        f"- **Velocity Calibration**: `{user.velocity_factor:.2f}x` | **Study Streak**: {user.study_streak_days} day(s)",
        "",
        "### Priority Focus Next 7 Days",
    ]
    if high_risk:
        for r in high_risk[:4]:
            lines.append(f"- **{r['title']}** — Risk {r['risk_score']:.0f}/100: {r['reason']}")
    else:
        lines.append("- Your deadline buffer looks healthy across all active courses.")

    if overdue:
        lines.extend(["", "### Recommended Recovery Action", f"- Rescue **{len(overdue)} overdue item(s)** first using Planner → Optimize Schedule."])

    metrics = {
        "active_count": len(active),
        "completed_count": len(completed),
        "overdue_count": len(overdue),
        "remaining_hours": round(rem_hours, 1),
        "study_hours_completed": round(study_hours, 1),
        "study_hours_planned": round(planned_hours, 1),
        "high_risk_count": len(high_risk),
    }

    report = WeeklyReport(
        user_id=user.id,
        week_start_iso=week_start.isoformat(),
        summary_markdown="\n".join(lines),
        metrics_json=metrics,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report
