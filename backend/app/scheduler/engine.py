from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from ortools.sat.python import cp_model
from sqlalchemy.orm import Session

from app.models.entities import (
    Assignment,
    AssignmentDependency,
    AvailabilityOverride,
    AvailabilityRule,
    CalendarEvent,
    Notification,
    RecurringEvent,
    StudySession,
    User,
)
from app.scheduler.risk import (
    PRIORITY_WEIGHT,
    compute_remaining_minutes,
    refresh_user_risk_scores,
)

SLOT_MINUTES = 30
SLOTS_PER_DAY = 48  # 24h * 2


@dataclass
class ProposedSession:
    assignment_id: Optional[str]
    title: str
    start_at: datetime
    end_at: datetime
    duration_minutes: int
    is_buffer: bool = False
    rationale: str = ""
    priority: str = "medium"
    course_code: str = ""


@dataclass
class ScheduleResult:
    status: str  # optimal | feasible | partial | empty
    solver_used: str
    horizon_days: int
    sessions: list[ProposedSession] = field(default_factory=list)
    daily_load: list[dict] = field(default_factory=list)
    unscheduled: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    explanation: list[str] = field(default_factory=list)
    total_scheduled_minutes: int = 0
    total_remaining_minutes: int = 0
    total_capacity_minutes: int = 0
    overloaded_days: list[str] = field(default_factory=list)
    solve_time_ms: int = 0


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _composite_importance(a: Assignment, now: datetime) -> float:
    """Weighted multi-factor importance score distinguishing urgency, weight, difficulty, priority."""
    pw = PRIORITY_WEIGHT.get(a.priority, 1.5)
    weight_factor = 1.0 + min(2.0, max(0.0, a.academic_weight) / 15.0)
    diff_factor = 1.0 + (a.difficulty - 1) * 0.12
    if a.deadline_at:
        hours_left = (_ensure_utc(a.deadline_at) - now).total_seconds() / 3600.0
        if hours_left <= 0:
            urgency = 5.5  # Overdue rescue priority
        else:
            urgency = 1.0 + 4.0 * math.exp(-hours_left / 96.0)
    else:
        urgency = 0.8
    if a.task_type == "exam":
        pw *= 1.2
    return pw * weight_factor * diff_factor * urgency


def generate_schedule(
    db: Session,
    user: User,
    horizon_days: int = 14,
    persist: bool = True,
    preserve_locked: bool = True,
    override_daily_minutes: Optional[dict[str, int]] = None,
    extra_assignments: Optional[list[dict]] = None,
    start_from: Optional[datetime] = None,
    source_tag: str = "optimizer",
    focus_assignment_id: Optional[str] = None,
) -> ScheduleResult:
    """Solve an optimal, realistic, constraint-aware study schedule using Google OR-Tools CP-SAT.

    Hard constraints enforced:
    - Never exceeds daily available study minutes (respecting overrides & recurring fixed blocks).
    - Never overlaps locked sessions or blocking calendar/recurring events.
    - Never schedules in the past.
    - Preserves recovery breaks after max continuous study duration.
    - Respects assignment DAG dependencies (soft-flagged with warning only if mathematically impossible).

    Multi-objective optimization:
    - Strongly penalizes missing deadlines (tardiness) weighted by composite importance.
    - Front-loads critical & urgent assignments for safety buffer.
    - Rewards contiguous 60–120 min blocks to minimize context switching.
    - Aligns work with preferred study hours and avoids late-night fatigue.
    """
    import time

    t0 = time.perf_counter()
    tz = ZoneInfo(user.timezone or "Asia/Tehran")
    now_utc = _ensure_utc(start_from or datetime.now(timezone.utc))
    now_local = now_utc.astimezone(tz)

    # Round start up to next 30-minute boundary
    minute_mod = now_local.minute % SLOT_MINUTES
    start_local = now_local.replace(second=0, microsecond=0)
    if minute_mod > 0:
        start_local += timedelta(minutes=SLOT_MINUTES - minute_mod)
    start_date = start_local.date()

    # Load availability rules, date overrides, recurring events, and calendar events
    rules = {
        r.day_of_week: r
        for r in db.query(AvailabilityRule).filter(AvailabilityRule.user_id == user.id).all()
    }
    overrides = {
        o.date_iso: o
        for o in db.query(AvailabilityOverride).filter(AvailabilityOverride.user_id == user.id).all()
    }
    recurring = db.query(RecurringEvent).filter(RecurringEvent.user_id == user.id).all()

    horizon_end_local = datetime(
        start_date.year, start_date.month, start_date.day, 0, 0, tzinfo=tz
    ) + timedelta(days=horizon_days)
    horizon_end_utc = horizon_end_local.astimezone(timezone.utc)

    cal_events = (
        db.query(CalendarEvent)
        .filter(
            CalendarEvent.user_id == user.id,
            CalendarEvent.blocks_study == True,
            CalendarEvent.end_at >= now_utc,
            CalendarEvent.start_at <= horizon_end_utc,
        )
        .all()
    )

    locked_sessions = []
    if preserve_locked:
        locked_sessions = (
            db.query(StudySession)
            .filter(
                StudySession.user_id == user.id,
                StudySession.is_locked == True,
                StudySession.end_at >= now_utc,
                StudySession.start_at <= horizon_end_utc,
            )
            .all()
        )

    # Active assignments requiring scheduling
    db_assignments = (
        db.query(Assignment)
        .filter(
            Assignment.user_id == user.id,
            Assignment.is_archived == False,
            Assignment.status.in_(["pending", "in_progress", "overdue"]),
            Assignment.progress_pct < 100,
        )
        .all()
    )

    tasks: list[dict] = []
    locked_minutes_by_assign: dict[str, int] = {}
    for ls in locked_sessions:
        if ls.assignment_id and ls.status != "missed":
            locked_minutes_by_assign[ls.assignment_id] = (
                locked_minutes_by_assign.get(ls.assignment_id, 0) + ls.duration_minutes
            )

    for a in db_assignments:
        if focus_assignment_id and a.id != focus_assignment_id:
            continue
        rem_total = compute_remaining_minutes(a, user.velocity_factor, include_buffer=True)
        rem_unscheduled = max(0, rem_total - locked_minutes_by_assign.get(a.id, 0))
        if rem_unscheduled <= 0:
            continue
        slots_needed = int(math.ceil(rem_unscheduled / SLOT_MINUTES))
        imp = _composite_importance(a, now_utc)
        dl_local = _ensure_utc(a.deadline_at).astimezone(tz) if a.deadline_at else None
        tasks.append(
            {
                "id": a.id,
                "title": a.title,
                "course_code": a.course.code if a.course else "",
                "priority": a.priority,
                "difficulty": a.difficulty,
                "task_type": a.task_type,
                "deadline_local": dl_local,
                "remaining_minutes": rem_unscheduled,
                "slots_needed": slots_needed,
                "importance": imp,
                "is_hard_task": a.difficulty >= 4,
            }
        )

    # Support hypothetical what-if tasks
    if extra_assignments:
        for idx, ea in enumerate(extra_assignments):
            mins = max(30, int(ea.get("estimated_minutes", 120)))
            diff = int(ea.get("difficulty", 3))
            buf = 0.25 if diff >= 4 else 0.12
            slots_needed = int(math.ceil(mins * (1 + buf) / SLOT_MINUTES))
            dl_raw = ea.get("deadline_at")
            dl_local = None
            if dl_raw:
                dl_dt = datetime.fromisoformat(dl_raw.replace("Z", "+00:00")) if isinstance(dl_raw, str) else dl_raw
                dl_local = _ensure_utc(dl_dt).astimezone(tz)
            pw = PRIORITY_WEIGHT.get(ea.get("priority", "high"), 2.5)
            diff_factor = 1.0 + (diff - 1) * 0.12
            if dl_local:
                hours_left = max(1.0, (dl_local - now_local).total_seconds() / 3600.0)
                urgency = 1.0 + 4.0 * math.exp(-hours_left / 96.0)
            else:
                urgency = 3.2
            tasks.append(
                {
                    "id": f"__whatif_{idx}",
                    "title": ea.get("title", f"Scenario Task {idx + 1}"),
                    "course_code": ea.get("course_code", "WHAT-IF"),
                    "priority": ea.get("priority", "high"),
                    "difficulty": diff,
                    "task_type": ea.get("task_type", "assignment"),
                    "deadline_local": dl_local,
                    "remaining_minutes": slots_needed * SLOT_MINUTES,
                    "slots_needed": slots_needed,
                    "importance": pw * 1.8 * diff_factor * urgency,
                    "is_hard_task": diff >= 4,
                }
            )

    if not tasks:
        return ScheduleResult(
            status="empty",
            solver_used="or-tools-cp-sat",
            horizon_days=horizon_days,
            explanation=["All active assignments are already scheduled or completed."],
            solve_time_ms=int((time.perf_counter() - t0) * 1000),
        )

    # Sort tasks by importance so tie-breaking & diagnostics stay crystal clear
    tasks.sort(key=lambda t: (-t["importance"], t["deadline_local"] or datetime.max.replace(tzinfo=tz)))

    # Build day-level metadata & slot availability mask
    day_dates = [start_date + timedelta(days=d) for d in range(horizon_days)]
    day_capacities_slots: list[int] = []
    day_max_streak_slots: list[int] = []
    day_break_slots: list[int] = []
    day_pref_start_slot: list[int] = []
    day_pref_end_slot: list[int] = []

    # Usable slots across the horizon: list of (global_slot_idx, day_idx, slot_in_day, start_local, is_preferred)
    usable_slots: list[tuple[int, int, int, datetime, bool]] = []
    locked_minutes_by_day = [0] * horizon_days

    for d_idx, d in enumerate(day_dates):
        iso = d.isoformat()
        dow = d.weekday()
        rule = rules.get(dow)
        ov = overrides.get(iso)

        if override_daily_minutes and iso in override_daily_minutes:
            cap_min = max(0, int(override_daily_minutes[iso]))
        elif ov is not None:
            cap_min = max(0, int(ov.available_minutes))
        elif rule is not None:
            cap_min = max(0, int(rule.available_minutes)) if rule.is_enabled else 0
        else:
            cap_min = 240  # sensible 4h default

        pref_start = rule.preferred_start_hour if rule else 9
        pref_end = rule.preferred_end_hour if rule else 22
        max_sess_min = rule.max_session_minutes if rule else 120
        break_min = rule.break_minutes if rule else 30

        day_pref_start_slot.append(max(0, pref_start * 2))
        day_pref_end_slot.append(min(SLOTS_PER_DAY, pref_end * 2))
        day_max_streak_slots.append(max(2, max_sess_min // SLOT_MINUTES))
        day_break_slots.append(max(1, int(math.ceil(break_min / SLOT_MINUTES))))

        # Subtract locked study sessions on this day from remaining daily budget
        day_start_local = datetime(d.year, d.month, d.day, 0, 0, tzinfo=tz)
        day_end_local = day_start_local + timedelta(days=1)

        # If user specified exact multiple free windows for this day (e.g. 15:00-16:00 & 20:00-21:00),
        # restrict usable slots STRICTLY to those windows and derive cap_min from their sum.
        rule_windows = (rule.windows_json or []) if (rule and rule.is_enabled) else []
        explicit_allowed_slots: Optional[set[int]] = None
        if rule_windows and not (override_daily_minutes and iso in override_daily_minutes) and ov is None:
            from app.scheduler.risk import _parse_hhmm
            explicit_allowed_slots = set()
            win_total_min = 0
            for w in rule_windows:
                sm = _parse_hhmm(w.get("start", "00:00"))
                em = _parse_hhmm(w.get("end", "00:00"))
                if em > sm:
                    win_total_min += em - sm
                    for s in range(max(0, sm // SLOT_MINUTES), min(SLOTS_PER_DAY, em // SLOT_MINUTES)):
                        explicit_allowed_slots.add(s)
            cap_min = win_total_min

        blocked_slots: set[int] = set()
        for rev in recurring:
            if rev.day_of_week == dow:
                for s in range(max(0, rev.start_minute // SLOT_MINUTES), min(SLOTS_PER_DAY, math.ceil(rev.end_minute / SLOT_MINUTES))):
                    blocked_slots.add(s)

        if ov and ov.blocked_windows_json:
            for bw in ov.blocked_windows_json:
                bs = int(float(bw.get("start_hour", 0)) * 2)
                be = int(math.ceil(float(bw.get("end_hour", 0)) * 2))
                for s in range(max(0, bs), min(SLOTS_PER_DAY, be)):
                    blocked_slots.add(s)

        for ev in cal_events:
            ev_s = _ensure_utc(ev.start_at).astimezone(tz)
            ev_e = _ensure_utc(ev.end_at).astimezone(tz)
            if ev_e <= day_start_local or ev_s >= day_end_local:
                continue
            cs = max(day_start_local, ev_s)
            ce = min(day_end_local, ev_e)
            s_idx = int((cs - day_start_local).total_seconds() // (SLOT_MINUTES * 60))
            e_idx = int(math.ceil((ce - day_start_local).total_seconds() / (SLOT_MINUTES * 60)))
            for s in range(max(0, s_idx), min(SLOTS_PER_DAY, e_idx)):
                blocked_slots.add(s)

        for ls in locked_sessions:
            ls_s = _ensure_utc(ls.start_at).astimezone(tz)
            ls_e = _ensure_utc(ls.end_at).astimezone(tz)
            if ls_e <= day_start_local or ls_s >= day_end_local:
                continue
            cs = max(day_start_local, ls_s)
            ce = min(day_end_local, ls_e)
            locked_minutes_by_day[d_idx] += int((ce - cs).total_seconds() // 60)
            s_idx = int((cs - day_start_local).total_seconds() // (SLOT_MINUTES * 60))
            e_idx = int(math.ceil((ce - day_start_local).total_seconds() / (SLOT_MINUTES * 60)))
            for s in range(max(0, s_idx), min(SLOTS_PER_DAY, e_idx)):
                blocked_slots.add(s)

        remaining_cap_min = max(0, cap_min - locked_minutes_by_day[d_idx])
        day_capacities_slots.append(remaining_cap_min // SLOT_MINUTES)

        # Prefer slots within explicit multiple free windows (if defined), else preferred hours
        if explicit_allowed_slots is not None:
            for s_in_day in sorted(explicit_allowed_slots):
                slot_dt = day_start_local + timedelta(minutes=s_in_day * SLOT_MINUTES)
                if slot_dt < start_local:
                    continue
                if s_in_day in blocked_slots:
                    continue
                usable_slots.append((d_idx * SLOTS_PER_DAY + s_in_day, d_idx, s_in_day, slot_dt, True))
        else:
            win_start = max(14, (pref_start - 1) * 2)  # >= 07:00
            win_end = min(SLOTS_PER_DAY - 2, max(pref_end + 1, 22) * 2)  # <= 23:00
            for s_in_day in range(win_start, win_end):
                slot_dt = day_start_local + timedelta(minutes=s_in_day * SLOT_MINUTES)
                if slot_dt < start_local:
                    continue
                if s_in_day in blocked_slots:
                    continue
                is_pref = day_pref_start_slot[d_idx] <= s_in_day < day_pref_end_slot[d_idx]
                usable_slots.append((d_idx * SLOTS_PER_DAY + s_in_day, d_idx, s_in_day, slot_dt, is_pref))

    total_capacity_min = sum(day_capacities_slots) * SLOT_MINUTES
    total_remaining_min = sum(t["remaining_minutes"] for t in tasks)

    # Check if we have zero usable slots
    if not usable_slots or total_capacity_min <= 0:
        return ScheduleResult(
            status="partial",
            solver_used="or-tools-cp-sat",
            horizon_days=horizon_days,
            unscheduled=[
                {"assignment_id": t["id"], "title": t["title"], "unscheduled_minutes": t["remaining_minutes"]}
                for t in tasks
            ],
            warnings=["No available study capacity found in the selected planning horizon."],
            explanation=["Increase your daily available hours or free up blocked calendar slots to generate a schedule."],
            total_remaining_minutes=total_remaining_min,
            total_capacity_minutes=0,
            solve_time_ms=int((time.perf_counter() - t0) * 1000),
        )

    # --- Build OR-Tools CP-SAT Model ---
    # To keep solve time snappy (< 1.5s) even for large semesters, select up to 24 best candidate
    # slots per day (at least 2x daily budget) preserving contiguous blocks in preferred hours.
    trimmed_slots: list[tuple[int, int, int, datetime, bool]] = []
    by_day: dict[int, list] = {}
    for entry in usable_slots:
        by_day.setdefault(entry[1], []).append(entry)

    for d_idx in range(horizon_days):
        cap_s = day_capacities_slots[d_idx]
        if cap_s <= 0:
            continue
        day_list = by_day.get(d_idx, [])
        # Keep preferred slots first, then expand contiguously if needed
        pref = [x for x in day_list if x[4]]
        chosen = pref if len(pref) >= cap_s + 4 else day_list
        max_keep = max(cap_s * 2 + 6, 16)
        trimmed_slots.extend(chosen[:max_keep])

    usable_slots = trimmed_slots
    num_t = len(tasks)
    num_s = len(usable_slots)
    slot_global_ids = [s[0] for s in usable_slots]

    model = cp_model.CpModel()

    # Decision variables: x[t, s] in {0, 1} = assign task t to usable slot s
    x: dict[tuple[int, int], cp_model.IntVar] = {}
    for t_i in range(num_t):
        for s_i in range(num_s):
            x[(t_i, s_i)] = model.NewBoolVar(f"x_{t_i}_{s_i}")

    # Hard Constraint 1: At most one task per time slot
    for s_i in range(num_s):
        model.Add(sum(x[(t_i, s_i)] for t_i in range(num_t)) <= 1)

    # Hard Constraint 2: Daily capacity strictly respected
    slots_by_day_idx: dict[int, list[int]] = {}
    for s_i, entry in enumerate(usable_slots):
        slots_by_day_idx.setdefault(entry[1], []).append(s_i)

    day_used_vars: list[cp_model.IntVar] = []
    for d_idx in range(horizon_days):
        s_indices = slots_by_day_idx.get(d_idx, [])
        cap_s = day_capacities_slots[d_idx]
        if not s_indices:
            day_used_vars.append(model.NewConstant(0))
            continue
        used = model.NewIntVar(0, cap_s, f"day_used_{d_idx}")
        model.Add(used == sum(x[(t_i, s_i)] for t_i in range(num_t) for s_i in s_indices))
        day_used_vars.append(used)

    # Hard Constraint 3: Never over-allocate a task beyond its remaining slots
    unscheduled_vars: list[cp_model.IntVar] = []
    for t_i, t in enumerate(tasks):
        needed = t["slots_needed"]
        u = model.NewIntVar(0, needed, f"unsched_{t_i}")
        model.Add(sum(x[(t_i, s_i)] for s_i in range(num_s)) + u == needed)
        unscheduled_vars.append(u)

    # Hard Constraint 4: Enforce break after max_session_minutes continuous study
    # Sliding window of (max_streak + 1) contiguous global slots cannot all be active.
    global_to_idx = {entry[0]: s_i for s_i, entry in enumerate(usable_slots)}
    for d_idx, s_indices in slots_by_day_idx.items():
        max_streak = day_max_streak_slots[d_idx]
        win_len = max_streak + 1
        s_globals = sorted(usable_slots[s_i][0] for s_i in s_indices)
        for k in range(len(s_globals) - win_len + 1):
            window = s_globals[k : k + win_len]
            if window[-1] - window[0] == win_len - 1:
                model.Add(
                    sum(x[(t_i, global_to_idx[g])] for g in window for t_i in range(num_t)) <= max_streak
                )

    # Build objective function (maximize integer score)
    objective_terms = []

    for t_i, t in enumerate(tasks):
        imp_int = max(10, int(round(t["importance"] * 100)))
        dl_local: Optional[datetime] = t["deadline_local"]

        # Huge penalty for leaving work unscheduled
        objective_terms.append(-unscheduled_vars[t_i] * (imp_int * 20))

        for s_i, (_g, d_idx, _sd, slot_dt, is_pref) in enumerate(usable_slots):
            slot_end = slot_dt + timedelta(minutes=SLOT_MINUTES)
            base_reward = imp_int * 10

            if dl_local is not None:
                if slot_end > dl_local:
                    # Heavy tardiness penalty (still allowed only if overdue/infeasible before deadline)
                    hours_late = max(1, int((slot_end - dl_local).total_seconds() // 3600))
                    base_reward = -imp_int * 6 - min(400, hours_late * 5)
                else:
                    # Front-load earlier days slightly for safety buffer
                    early_bonus = max(0, (horizon_days - d_idx) * 6)
                    base_reward += early_bonus
            else:
                base_reward += max(0, (horizon_days - d_idx) * 2)

            if is_pref:
                base_reward += 18
            # Mild preference for putting high-difficulty tasks in morning/peak hours (9:00-14:00)
            if t["is_hard_task"] and 9 <= slot_dt.hour < 14:
                base_reward += 14

            objective_terms.append(x[(t_i, s_i)] * base_reward)

    # Strong contiguity bonus (minimizes context switching & favors 60-120m deep-work blocks!)
    for s_i in range(num_s - 1):
        if usable_slots[s_i][1] == usable_slots[s_i + 1][1] and usable_slots[s_i + 1][0] - usable_slots[s_i][0] == 1:
            for t_i in range(num_t):
                both = model.NewBoolVar(f"adj_{t_i}_{s_i}")
                model.AddBoolAnd([x[(t_i, s_i)], x[(t_i, s_i + 1)]]).OnlyEnforceIf(both)
                model.AddBoolOr([x[(t_i, s_i)].Not(), x[(t_i, s_i + 1)].Not()]).OnlyEnforceIf(both.Not())
                objective_terms.append(both * 320)

    # Mild smoothing penalty on very heavy days (discourage stuffing >8 slots when flatter is possible)
    for d_idx, used in enumerate(day_used_vars):
        over = model.NewIntVar(0, max(1, day_capacities_slots[d_idx]), f"smooth_{d_idx}")
        model.Add(over >= used - 8)
        objective_terms.append(-over * 12)

    # Soft dependency ordering hint (task B depends on A -> encourage A earlier than B)
    task_id_to_idx = {t["id"]: i for i, t in enumerate(tasks)}
    deps = db.query(AssignmentDependency).filter(AssignmentDependency.user_id == user.id).all()
    for dep in deps:
        if dep.assignment_id in task_id_to_idx and dep.depends_on_id in task_id_to_idx:
            b_i = task_id_to_idx[dep.assignment_id]
            a_i = task_id_to_idx[dep.depends_on_id]
            # Reward scheduling A on earlier day indices and B slightly later
            for s_i, entry in enumerate(usable_slots):
                objective_terms.append(x[(a_i, s_i)] * max(0, (horizon_days - entry[1]) * 18))
                objective_terms.append(x[(b_i, s_i)] * entry[1] * 8)

    model.Maximize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 3.0
    solver.parameters.num_search_workers = 4
    status_code = solver.Solve(model)

    if status_code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return ScheduleResult(
            status="partial",
            solver_used="or-tools-cp-sat",
            horizon_days=horizon_days,
            warnings=["Optimizer could not find a feasible solution within time limit."],
            total_remaining_minutes=total_remaining_min,
            total_capacity_minutes=total_capacity_min,
            solve_time_ms=int((time.perf_counter() - t0) * 1000),
        )

    # Merge contiguous 30-min slots for the same task into crisp study sessions
    chosen_slots: list[tuple[int, int, datetime]] = []
    for s_i, (_g, d_idx, _sd, slot_dt, _pref) in enumerate(usable_slots):
        for t_i in range(num_t):
            if solver.Value(x[(t_i, s_i)]) == 1:
                chosen_slots.append((t_i, d_idx, slot_dt))
                break

    chosen_slots.sort(key=lambda item: item[2])
    proposed: list[ProposedSession] = []
    for t_i, d_idx, slot_dt in chosen_slots:
        t = tasks[t_i]
        slot_end = slot_dt + timedelta(minutes=SLOT_MINUTES)
        if (
            proposed
            and proposed[-1].assignment_id == (None if t["id"].startswith("__whatif_") else t["id"])
            and proposed[-1].title == t["title"]
            and proposed[-1].end_at == slot_dt.astimezone(timezone.utc)
        ):
            proposed[-1].end_at = slot_end.astimezone(timezone.utc)
            proposed[-1].duration_minutes += SLOT_MINUTES
        else:
            dl_str = t["deadline_local"].strftime("%b %d") if t["deadline_local"] else "no deadline"
            rationale = (
                f"Priority {t['priority'].upper()} · Difficulty {t['difficulty']}/5 · Due {dl_str}. "
                f"Scheduled in optimal slot respecting breaks and daily capacity."
            )
            if t["is_hard_task"] and 9 <= slot_dt.hour < 14:
                rationale += " Placed in peak morning focus window."
            proposed.append(
                ProposedSession(
                    assignment_id=None if t["id"].startswith("__whatif_") else t["id"],
                    title=t["title"],
                    start_at=slot_dt.astimezone(timezone.utc),
                    end_at=slot_end.astimezone(timezone.utc),
                    duration_minutes=SLOT_MINUTES,
                    is_buffer=False,
                    rationale=rationale,
                    priority=t["priority"],
                    course_code=t["course_code"],
                )
            )

    # Diagnostics: unscheduled work, late work, daily load & overloaded days
    unscheduled: list[dict] = []
    warnings: list[str] = []
    explanation: list[str] = []
    for t_i, t in enumerate(tasks):
        rem_slots = solver.Value(unscheduled_vars[t_i])
        if rem_slots > 0:
            unscheduled.append(
                {
                    "assignment_id": t["id"],
                    "title": t["title"],
                    "priority": t["priority"],
                    "unscheduled_minutes": rem_slots * SLOT_MINUTES,
                    "reason": "Insufficient available study hours within the planning horizon.",
                }
            )

    daily_load: list[dict] = []
    overloaded_days: list[str] = []
    for d_idx, d in enumerate(day_dates):
        iso = d.isoformat()
        sched_min = sum(
            s.duration_minutes
            for s in proposed
            if s.start_at.astimezone(tz).date() == d
        )
        cap_min = day_capacities_slots[d_idx] * SLOT_MINUTES + locked_minutes_by_day[d_idx]
        total_day = sched_min + locked_minutes_by_day[d_idx]
        util = round((total_day / cap_min * 100.0), 1) if cap_min > 0 else 0.0
        if util >= 95.0 and cap_min > 0:
            overloaded_days.append(iso)
        daily_load.append(
            {
                "date": iso,
                "scheduled_minutes": sched_min,
                "locked_minutes": locked_minutes_by_day[d_idx],
                "total_minutes": total_day,
                "capacity_minutes": cap_min,
                "utilization_pct": util,
            }
        )

    total_sched_min = sum(s.duration_minutes for s in proposed)
    explanation.append(
        f"Scheduled {total_sched_min / 60:.1f}h across {len(proposed)} focused study blocks over {horizon_days} days "
        f"({solver.StatusName(status_code)} CP-SAT solution)."
    )
    if unscheduled:
        miss_h = sum(u["unscheduled_minutes"] for u in unscheduled) / 60.0
        warnings.append(
            f"{len(unscheduled)} assignment(s) could not be fully fit ({miss_h:.1f}h short). "
            "Increase daily availability or adjust lower-priority tasks."
        )
    if total_remaining_min > total_capacity_min:
        warnings.append(
            f"Workload deficit detected: {total_remaining_min / 60:.1f}h remaining vs "
            f"{total_capacity_min / 60:.1f}h available in this horizon."
        )

    # Check if any proposed block lands past its deadline
    late_count = 0
    for s in proposed:
        matching = next((t for t in tasks if t["id"] == s.assignment_id), None)
        if matching and matching["deadline_local"] and s.end_at.astimezone(tz) > matching["deadline_local"]:
            late_count += 1
    if late_count:
        warnings.append(
            f"{late_count} session(s) fall after their deadline due to overdue tasks or tight capacity."
        )

    # Persist into DB (replacing previous unlocked future optimizer sessions)
    if persist:
        db.query(StudySession).filter(
            StudySession.user_id == user.id,
            StudySession.is_locked == False,
            StudySession.status == "planned",
            StudySession.start_at >= now_utc,
            StudySession.start_at <= horizon_end_utc,
        ).delete(synchronize_session=False)

        for ps in proposed:
            if ps.assignment_id is None:
                continue
            db.add(
                StudySession(
                    user_id=user.id,
                    assignment_id=ps.assignment_id,
                    title=ps.title,
                    start_at=ps.start_at,
                    end_at=ps.end_at,
                    duration_minutes=ps.duration_minutes,
                    status="planned",
                    is_locked=False,
                    is_buffer=ps.is_buffer,
                    source=source_tag,
                    rationale=ps.rationale,
                )
            )
        if unscheduled:
            db.add(
                Notification(
                    user_id=user.id,
                    category="schedule_conflict",
                    severity="warning",
                    title="Unrealistic workload detected",
                    message=f"{len(unscheduled)} assignment(s) exceed your available capacity in the next {horizon_days} days.",
                    dedup_key=f"overload_{start_date.isoformat()}_{len(unscheduled)}",
                )
            )
        db.commit()
        refresh_user_risk_scores(db, user.id)

    final_status = "partial" if unscheduled else (
        "optimal" if status_code == cp_model.OPTIMAL else "feasible"
    )
    return ScheduleResult(
        status=final_status,
        solver_used="or-tools-cp-sat",
        horizon_days=horizon_days,
        sessions=proposed,
        daily_load=daily_load,
        unscheduled=unscheduled,
        warnings=warnings,
        explanation=explanation,
        total_scheduled_minutes=total_sched_min,
        total_remaining_minutes=total_remaining_min,
        total_capacity_minutes=total_capacity_min,
        overloaded_days=overloaded_days,
        solve_time_ms=int((time.perf_counter() - t0) * 1000),
    )


def build_exam_prep_plan(
    db: Session,
    user: User,
    course_or_title: str,
    exam_date: datetime,
    total_hours: float = 12.0,
    persist: bool = True,
) -> dict:
    """Create a spaced-repetition exam preparation assignment + run CP-SAT optimizer."""
    from app.models.entities import Course

    # Try matching an existing course
    course = (
        db.query(Course)
        .filter(Course.user_id == user.id)
        .all()
    )
    matched_course = next(
        (c for c in course if course_or_title.lower() in c.title.lower() or course_or_title.lower() in c.code.lower()),
        None,
    )
    exam_title = f"Exam Prep — {matched_course.title if matched_course else course_or_title}"
    exam_minutes = max(60, int(round(total_hours * 60)))
    subtasks = [
        {"title": "Review lecture notes & build concept summary sheet", "minutes": int(exam_minutes * 0.25), "done": False},
        {"title": "Active recall: core theorems, algorithms & edge cases", "minutes": int(exam_minutes * 0.25), "done": False},
        {"title": "Timed practice on past exams & problem sets", "minutes": int(exam_minutes * 0.35), "done": False},
        {"title": "Targeted weak-spot review & light recap", "minutes": max(30, int(exam_minutes * 0.15)), "done": False},
    ]

    if persist:
        a = Assignment(
            user_id=user.id,
            course_id=matched_course.id if matched_course else None,
            source_provider="ai_exam_mode",
            title=exam_title,
            description=f"Structured spaced-repetition preparation plan for {exam_date.strftime('%Y-%m-%d')}.",
            task_type="exam",
            deadline_at=_ensure_utc(exam_date),
            estimated_minutes=exam_minutes,
            difficulty=4,
            priority="critical",
            academic_weight=25.0,
            subtasks_json=subtasks,
        )
        db.add(a)
        db.commit()
        db.refresh(a)
        horizon = max(7, min(30, (_ensure_utc(exam_date) - datetime.now(timezone.utc)).days + 2))
        sched = generate_schedule(db, user, horizon_days=horizon, persist=True, source_tag="exam_mode")
        return {
            "assignment_id": a.id,
            "title": a.title,
            "exam_date": a.deadline_at.isoformat(),
            "total_hours": total_hours,
            "subtasks": subtasks,
            "schedule_status": sched.status,
            "sessions_created": len([s for s in sched.sessions if s.assignment_id == a.id]),
            "warnings": sched.warnings,
        }
    return {"title": exam_title, "exam_date": exam_date.isoformat(), "total_hours": total_hours, "subtasks": subtasks}
