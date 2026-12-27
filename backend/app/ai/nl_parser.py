from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from typing import Optional

WEEKDAYS = {
    "monday": 0, "mon": 0,
    "tuesday": 1, "tue": 1, "tues": 1,
    "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "thurs": 3,
    "friday": 4, "fri": 4,
    "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}


def _next_weekday(ref: date, target_dow: int, force_next: bool = False) -> date:
    diff = (target_dow - ref.weekday()) % 7
    if diff == 0 and force_next:
        diff = 7
    return ref + timedelta(days=diff)


def parse_availability_constraints(text: str, today: date) -> list[dict]:
    """Parse natural-language daily availability statements.

    Examples:
    - "I have 5 hours available today, 3 hours tomorrow, and 6 hours on Thursday."
    - "Monday 4.5h, Tuesday 3h, Wed 6 hours"
    - "2h today"
    """
    results: dict[str, dict] = {}
    lower = text.lower()

    # Match "<hours> hour(s)/h ... (today|tomorrow|next <weekday>|on <weekday>|<weekday>)"
    pat_hours_then_day = re.compile(
        r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)\b[^.,;\n]{0,28}?\b(today|tomorrow|(?:next\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|tues|wed|thu|thurs|fri|sat|sun))\b"
    )
    # Match "(today|tomorrow|<weekday>)[:\s]+<hours> hour(s)/h"
    pat_day_then_hours = re.compile(
        r"\b(today|tomorrow|(?:next\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|mon|tue|tues|wed|thu|thurs|fri|sat|sun))\b[:\s]+(?:is|have|about|around)?\s*(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)\b"
    )

    def _resolve_date(token: str) -> Optional[date]:
        t = token.strip()
        is_next = t.startswith("next ")
        if is_next:
            t = t[5:].strip()
        if t == "today":
            return today
        if t == "tomorrow":
            return today + timedelta(days=1)
        if t in WEEKDAYS:
            return _next_weekday(today, WEEKDAYS[t], force_next=is_next)
        return None

    for m in pat_hours_then_day.finditer(lower):
        hours = float(m.group(1))
        d = _resolve_date(m.group(2))
        if d and 0 <= hours <= 16:
            results[d.isoformat()] = {"date_iso": d.isoformat(), "available_minutes": int(round(hours * 60)), "hours": hours}

    for m in pat_day_then_hours.finditer(lower):
        d = _resolve_date(m.group(1))
        hours = float(m.group(2))
        if d and 0 <= hours <= 16:
            results[d.isoformat()] = {"date_iso": d.isoformat(), "available_minutes": int(round(hours * 60)), "hours": hours}

    return sorted(results.values(), key=lambda x: x["date_iso"])


def parse_priority_command(text: str) -> Optional[dict]:
    lower = text.lower()
    if any(k in lower for k in ["priority", "prioritize", "most important", "highest"]):
        level = "high"
        if any(k in lower for k in ["critical", "highest", "urgent", "top"]):
            level = "critical"
        elif "low" in lower or "deprioritize" in lower:
            level = "low"
        elif "medium" in lower or "normal" in lower:
            level = "medium"
        return {"priority": level, "query": text}
    return None


def parse_duration_update(text: str) -> Optional[float]:
    lower = text.lower()
    if any(k in lower for k in ["will take", "takes", "requires", "estimate", "estimated", "need", "needs"]):
        if any(k in lower for k in ["available", "free today", "free tomorrow"]):
            return None
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)\b", lower)
        if m:
            return float(m.group(1))
        m_min = re.search(r"(\d+)\s*(?:minutes?|mins?)\b", lower)
        if m_min:
            return float(m_min.group(1)) / 60.0
    return None


def parse_exam_request(text: str, today: date) -> Optional[dict]:
    lower = text.lower()
    if not any(k in lower for k in ["exam", "midterm", "final", "امتحان"]):
        return None
    if not any(k in lower for k in ["prepare", "prep", "study plan", "plan", "have an exam"]):
        return None

    target_date = today + timedelta(days=7)
    m_next = re.search(
        r"\b(?:next\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", lower
    )
    if m_next:
        target_date = _next_weekday(today, WEEKDAYS[m_next.group(1)], force_next="next " in m_next.group(0))
    m_days = re.search(r"in\s+(\d+)\s+days?", lower)
    if m_days:
        target_date = today + timedelta(days=int(m_days.group(1)))

    m_hours = re.search(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?|h)\b", lower)
    hours = float(m_hours.group(1)) if m_hours else 12.0

    # Extract optional subject
    subj = "Upcoming Exam"
    m_subj = re.search(r"(?:for|in|my)\s+([a-z0-9\s\-]{3,32}?)\s+(?:exam|midterm|final)", lower)
    if m_subj:
        subj = m_subj.group(1).strip().title()

    return {"subject": subj, "exam_date": target_date.isoformat(), "total_hours": hours}
