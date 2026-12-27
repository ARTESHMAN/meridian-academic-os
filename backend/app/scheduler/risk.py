from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.models.entities import (
    Assignment,
    AssignmentDependency,
    AvailabilityOverride,
    AvailabilityRule,
    CalendarEvent,
    RecurringEvent,
    StudySession,
    User,
)

PRIORITY_WEIGHT = {
    "critical": 4.0,
    "high": 2.75,
    "medium": 1.6,
    "low": 1.0,
}

DIFFICULTY_BUFFER = {
    1: 0.05,
    2: 0.10,
    3: 0.18,
    4: 0.25,
    5: 0.35,
}


def _parse_hhmm(val: str) -> int:
    try:
        h, m = str(val).strip().split(":")
        return max(0, min(1440, int(h) * 60 + int(m)))
    except Exception:
        return 0


def compute_windows_minutes(windows: list[dict] | None) -> int:
    if not windows:
        return 0
    total = 0
    for w in windows:
        s = _parse_hhmm(w.get("start", "00:00"))
        e = _parse_hhmm(w.get("end", "00:00"))
        if e > s:
            total += e - s
    return total


def compute_remaining_minutes(a: Assignment, velocity_factor: float = 1.0, include_buffer: bool = True) -> int:
    if a.status in ("submitted", "graded", "completed") or a.progress_pct >= 100:
        return 0
    if not a.estimated_minutes or a.estimated_minutes <= 0:
        return 0
    raw_rem = max(0, int(round(a.estimated_minutes * (100 - max(0, min(100, a.progress_pct))) / 100.0)))
    if raw_rem == 0:
        return 0
    buf = DIFFICULTY_BUFFER.get(a.difficulty, 0.15) if include_buffer else 0.0
    vf = max(0.7, min(1.8, velocity_factor))
    effective = int(math.ceil(raw_rem * (1.0 + buf) * vf))
    return max(30, effective)


def compute_assignment_risk(
    a: Assignment,
    daily_capacity_map: dict[str, int],
    now: datetime,
    velocity_factor: float = 1.0,
    tz_name: str = "Asia/Tehran",
) -> dict:
    """Compute realistic 0-100 risk score, slack hours, and explanation."""
    if a.status in ("submitted", "graded", "completed") or a.progress_pct >= 100:
        return {"risk_score": 0.0, "risk_level": "low", "slack_hours": 999.0, "hours_until_due": None, "reason": "Completed"}

    rem_min = compute_remaining_minutes(a, velocity_factor)
    rem_hours = rem_min / 60.0

    if not a.deadline_at:
        score = min(40.0, 10.0 + rem_hours * 1.5 + a.difficulty * 3.0)
        level = "moderate" if score >= 30 else "low"
        return {
            "risk_score": round(score, 1),
            "risk_level": level,
            "slack_hours": 999.0,
            "hours_until_due": None,
            "reason": "No deadline set; risk based on workload and difficulty.",
        }

    dl = a.deadline_at if a.deadline_at.tzinfo else a.deadline_at.replace(tzinfo=timezone.utc)
    hours_left = (dl - now).total_seconds() / 3600.0

    if hours_left <= 0:
        return {
            "risk_score": 100.0,
            "risk_level": "critical",
            "slack_hours": round(-rem_hours, 1),
            "hours_until_due": round(hours_left, 1),
            "reason": f"Overdue by {abs(hours_left):.1f}h with {rem_hours:.1f}h remaining.",
        }

    # Sum available study capacity between now and deadline
    tz = ZoneInfo(tz_name)
    cur_date = now.astimezone(tz).date()
    dl_date = dl.astimezone(tz).date()
    avail_min = 0
    d = cur_date
    while d <= dl_date:
        day_cap = daily_capacity_map.get(d.isoformat(), 240)
        if d == cur_date:
            # Prorate remaining fraction of active day
            end_of_day = datetime(d.year, d.month, d.day, 23, 59, tzinfo=tz)
            frac = max(0.15, min(1.0, (end_of_day - now.astimezone(tz)).total_seconds() / (14 * 3600.0)))
            day_cap = int(day_cap * frac)
        if d == dl_date:
            start_of_day = datetime(d.year, d.month, d.day, 8, 0, tzinfo=tz)
            frac = max(0.1, min(1.0, (dl.astimezone(tz) - start_of_day).total_seconds() / (14 * 3600.0)))
            day_cap = int(day_cap * frac)
        avail_min += max(0, day_cap)
        d += timedelta(days=1)

    avail_hours = avail_min / 60.0
    slack_hours = avail_hours - rem_hours
    utilization = rem_hours / max(0.5, avail_hours)

    # Combine time pressure, utilization, priority, and difficulty
    urgency = 50.0 * math.exp(-max(0.0, hours_left) / 72.0)
    load_pressure = min(45.0, utilization * 38.0)
    p_bonus = {"critical": 16.0, "high": 10.0, "medium": 4.0, "low": 0.0}.get(a.priority, 4.0)
    d_bonus = (a.difficulty - 1) * 2.5

    score = max(0.0, min(100.0, urgency + load_pressure + p_bonus + d_bonus))
    if slack_hours < 0:
        score = max(score, 88.0)

    if score >= 75:
        level = "critical"
    elif score >= 52:
        level = "high"
    elif score >= 28:
        level = "moderate"
    else:
        level = "low"

    if slack_hours < 0:
        reason = f"Needs {rem_hours:.1f}h but only {avail_hours:.1f}h capacity before deadline ({abs(slack_hours):.1f}h deficit)."
    elif hours_left < 36:
        reason = f"Due in {hours_left:.0f}h with {rem_hours:.1f}h of work remaining."
    elif utilization > 0.65:
        reason = f"Consumes {utilization*100:.0f}% of available study capacity before deadline."
    else:
        reason = f"On track — {slack_hours:.1f}h of slack before deadline."

    return {
        "risk_score": round(score, 1),
        "risk_level": level,
        "slack_hours": round(slack_hours, 1),
        "hours_until_due": round(hours_left, 1),
        "remaining_hours": round(rem_hours, 1),
        "available_hours_until_due": round(avail_hours, 1),
        "reason": reason,
    }


def get_daily_capacity_map(db: Session, user: User, start_date, days: int = 21) -> dict[str, int]:
    rules = {r.day_of_week: r for r in db.query(AvailabilityRule).filter(AvailabilityRule.user_id == user.id).all()}
    overrides = {
        o.date_iso: o
        for o in db.query(AvailabilityOverride).filter(AvailabilityOverride.user_id == user.id).all()
    }
    recurring = db.query(RecurringEvent).filter(RecurringEvent.user_id == user.id).all()

    cap_map: dict[str, int] = {}
    for offset in range(days):
        d = start_date + timedelta(days=offset)
        iso = d.isoformat()
        dow = d.weekday()
        if iso in overrides:
            cap_map[iso] = max(0, int(overrides[iso].available_minutes))
            continue
        rule = rules.get(dow)
        if rule and not rule.is_enabled:
            cap_map[iso] = 0
            continue
        win_list = (rule.windows_json or []) if rule else []
        if win_list:
            cap_map[iso] = compute_windows_minutes(win_list)
            continue
        base = int(rule.available_minutes) if rule else 240
        window_min = ((rule.preferred_end_hour - rule.preferred_start_hour) * 60) if rule else 13 * 60
        blocked = sum(max(0, ev.end_minute - ev.start_minute) for ev in recurring if ev.day_of_week == dow)
        cap_map[iso] = max(0, min(base, max(0, window_min - min(blocked, window_min))))
    return cap_map


def refresh_user_risk_scores(db: Session, user_id: str) -> list[dict]:
    user = db.get(User, user_id)
    if not user:
        return []
    now = datetime.now(timezone.utc)
    tz = ZoneInfo(user.timezone or "Asia/Tehran")
    cap_map = get_daily_capacity_map(db, user, now.astimezone(tz).date(), days=30)
    assignments = db.query(Assignment).filter(Assignment.user_id == user_id, Assignment.is_archived == False).all()

    results = []
    for a in assignments:
        if a.deadline_at and a.status == "pending":
            dl = a.deadline_at if a.deadline_at.tzinfo else a.deadline_at.replace(tzinfo=timezone.utc)
            if dl < now:
                a.status = "overdue"
        info = compute_assignment_risk(a, cap_map, now, user.velocity_factor, user.timezone or "Asia/Tehran")
        a.risk_score = info["risk_score"]
        a.risk_level = info["risk_level"]
        results.append({"id": a.id, "title": a.title, **info})
    db.commit()
    return sorted(results, key=lambda x: x["risk_score"], reverse=True)


def recalculate_velocity_factor(db: Session, user: User) -> float:
    """Adaptively calibrate user's estimation multiplier from completed assignments with actual time."""
    done = (
        db.query(Assignment)
        .filter(
            Assignment.user_id == user.id,
            Assignment.status.in_(["submitted", "graded", "completed"]),
            Assignment.actual_minutes > 0,
            Assignment.estimated_minutes > 0,
        )
        .all()
    )
    if not done:
        return user.velocity_factor
    ratios = [max(0.5, min(2.2, a.actual_minutes / a.estimated_minutes)) for a in done[-15:]]
    avg_ratio = sum(ratios) / len(ratios)
    # Smoothly blend toward observed ratio (exponential damping)
    blended = round(max(0.75, min(1.75, 0.4 * user.velocity_factor + 0.6 * avg_ratio)), 2)
    user.velocity_factor = blended
    db.commit()
    return blended
