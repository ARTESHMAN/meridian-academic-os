from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.ai.nl_parser import (
    parse_availability_constraints,
    parse_duration_update,
    parse_exam_request,
    parse_priority_command,
)
from app.ai.provider import generate_llm_response
from app.models.entities import (
    Assignment,
    AssistantMessage,
    AvailabilityOverride,
    StudySession,
    User,
)
from app.scheduler.engine import build_exam_prep_plan, generate_schedule
from app.scheduler.risk import compute_remaining_minutes, refresh_user_risk_scores


def _match_assignment(db: Session, user_id: str, text: str) -> Optional[Assignment]:
    """Match the most relevant active assignment mentioned in natural language."""
    lower = text.lower()
    active = (
        db.query(Assignment)
        .filter(Assignment.user_id == user_id, Assignment.is_archived == False)
        .all()
    )
    if not active:
        return None
    best: Optional[tuple[int, Assignment]] = None
    for a in active:
        score = 0
        title_words = [w for w in a.title.lower().split() if len(w) >= 3]
        for w in title_words:
            if w in lower:
                score += 3
        if a.course:
            for w in a.course.title.lower().split():
                if len(w) >= 3 and w in lower:
                    score += 4
            if a.course.code.lower() in lower:
                score += 6
        if a.task_type in lower:
            score += 2
        if score > 0 and (best is None or score > best[0]):
            best = (score, a)
    return best[1] if best else None


def _build_context_snapshot(db: Session, user: User) -> str:
    risks = refresh_user_risk_scores(db, user.id)
    top = risks[:8]
    lines = ["Current active academic tasks (sorted by deadline risk):"]
    for r in top:
        rem = r.get("remaining_hours", 0)
        hrs = r.get("hours_until_due")
        due_txt = f"due in {hrs:.0f}h" if hrs is not None else "no deadline"
        lines.append(f"- {r['title']} | risk={r['risk_score']} ({r['risk_level']}) | rem={rem}h | {due_txt}")
    return "\n".join(lines)


async def handle_assistant_message(db: Session, user: User, user_text: str) -> AssistantMessage:
    """Process a user prompt with context awareness, safe tool calls, and confirmation gates."""
    tz = ZoneInfo(user.timezone or "Asia/Tehran")
    now_utc = datetime.now(timezone.utc)
    today = now_utc.astimezone(tz).date()

    # Persist user turn
    db.add(AssistantMessage(user_id=user.id, role="user", content=user_text))
    db.commit()

    lower = user_text.lower()
    actions_taken: list[dict] = []
    pending_confirmation: Optional[dict] = None
    reply_parts: list[str] = []
    engine_used = "meridian-hybrid"

    # 1. Natural language availability constraints ("I have 5 hours today, 3 hours tomorrow...")
    avail_updates = parse_availability_constraints(user_text, today)
    if avail_updates:
        for item in avail_updates:
            ov = (
                db.query(AvailabilityOverride)
                .filter(AvailabilityOverride.user_id == user.id, AvailabilityOverride.date_iso == item["date_iso"])
                .first()
            )
            if ov:
                ov.available_minutes = item["available_minutes"]
                ov.note = f"Updated via AI assistant: {item['hours']:.1f}h"
            else:
                db.add(
                    AvailabilityOverride(
                        user_id=user.id,
                        date_iso=item["date_iso"],
                        available_minutes=item["available_minutes"],
                        note=f"Set via AI assistant: {item['hours']:.1f}h",
                    )
                )
            actions_taken.append({"type": "availability_override", "date": item["date_iso"], "hours": item["hours"]})
        db.commit()

        sched = generate_schedule(db, user, horizon_days=14, persist=True, source_tag="ai")
        summary_str = ", ".join(f"**{x['date_iso']}**: {x['hours']:.1f}h" for x in avail_updates)
        reply_parts.append(
            f"Updated your study availability ({summary_str}) and recalculated your optimized CP-SAT schedule "
            f"({len(sched.sessions)} study blocks, {sched.total_scheduled_minutes / 60:.1f}h total)."
        )
        if sched.warnings:
            reply_parts.append("⚠️ " + " ".join(sched.warnings))

    # 2. Priority modification command
    prio_cmd = parse_priority_command(user_text)
    if prio_cmd and not avail_updates:
        target = _match_assignment(db, user.id, user_text)
        if target:
            old_p = target.priority
            target.priority = prio_cmd["priority"]
            ov = dict(target.user_overrides_json or {})
            ov["priority"] = True
            target.user_overrides_json = ov
            db.commit()
            sched = generate_schedule(db, user, horizon_days=14, persist=True, source_tag="ai")
            actions_taken.append(
                {"type": "priority_updated", "assignment_id": target.id, "from": old_p, "to": target.priority}
            )
            reply_parts.append(
                f"Updated **{target.title}** priority from `{old_p}` → `{target.priority}` "
                f"(locked against future LMS overwrites) and re-optimized your schedule ({len(sched.sessions)} blocks)."
            )
        else:
            reply_parts.append("I couldn't identify which assignment you meant. Mention part of the course name or assignment title.")

    # 3. Estimated workload update ("This assignment will take 10 hours")
    dur_hours = parse_duration_update(user_text)
    if dur_hours is not None and not prio_cmd:
        target = _match_assignment(db, user.id, user_text)
        if target:
            old_h = target.estimated_minutes / 60.0
            target.estimated_minutes = max(30, int(round(dur_hours * 60)))
            ov = dict(target.user_overrides_json or {})
            ov["estimated_minutes"] = True
            target.user_overrides_json = ov
            db.commit()
            sched = generate_schedule(db, user, horizon_days=14, persist=True, source_tag="ai")
            actions_taken.append(
                {"type": "workload_updated", "assignment_id": target.id, "hours": dur_hours}
            )
            reply_parts.append(
                f"Updated **{target.title}** workload from **{old_h:.1f}h** → **{dur_hours:.1f}h** "
                f"and re-balanced your plan ({sched.total_scheduled_minutes / 60:.1f}h scheduled)."
            )
        else:
            reply_parts.append("Which assignment should I update the workload estimate for?")

    # 4. Missed tasks / move unfinished tasks (confirmation-gated consequential action!)
    if any(k in lower for k in ["couldn't finish", "couldnt finish", "missed", "unfinished", "move today", "yesterday's task", "rearrange"]):
        days_match = 5 if "five" in lower or "5" in lower else 7
        pending_confirmation = {
            "action_type": "reschedule_horizon",
            "title": f"Re-optimize next {days_match} days & rescue unfinished sessions",
            "description": (
                f"Moves any missed/unfinished planned sessions into the next {days_match} days while preserving "
                "all locked manual blocks, calendar commitments, and deadline priorities."
            ),
            "params": {"horizon_days": days_match, "mark_missed_today": "today" in lower or "yesterday" in lower},
        }
        reply_parts.append(
            "Because rearranging multiple days affects your planned study blocks, please confirm the action card below. "
            "Your locked sessions and personal calendar events will **not** be overwritten."
        )

    # 5. Exam preparation mode
    exam_req = parse_exam_request(user_text, today)
    if exam_req:
        pending_confirmation = {
            "action_type": "create_exam_plan",
            "title": f"Create Exam Prep Plan: {exam_req['subject']}",
            "description": (
                f"Adds a critical {exam_req['total_hours']:.1f}h spaced-repetition exam study plan targeting "
                f"{exam_req['exam_date']} and runs the CP-SAT optimizer around your existing deadlines."
            ),
            "params": exam_req,
        }
        reply_parts.append(
            f"I prepared a **{exam_req['total_hours']:.1f}h** exam preparation plan for **{exam_req['subject']}** "
            f"(exam date: **{exam_req['exam_date']}**). Confirm below to add it to your schedule."
        )

    # 6. Analytical questions (dangerous tasks, weekly load, what to study today)
    if not reply_parts:
        risks = refresh_user_risk_scores(db, user.id)
        active = [a for a in db.query(Assignment).filter(Assignment.user_id == user.id, Assignment.is_archived == False).all() if a.status in ("pending", "in_progress", "overdue")]

        if any(k in lower for k in ["danger", "risk", "urgent", "critical", "most important", "worst"]):
            top_risks = [r for r in risks if r["risk_score"] > 0][:5]
            if not top_risks:
                reply_parts.append("Good news — no assignments are currently at risk!")
            else:
                lines = ["Here are your **highest-risk assignments** right now:"]
                for idx, r in enumerate(top_risks, 1):
                    lines.append(
                        f"{idx}. **{r['title']}** — Risk **{r['risk_score']:.0f}/100** (`{r['risk_level']}`)\n   - {r['reason']}"
                    )
                reply_parts.append("\n".join(lines))

        elif any(k in lower for k in ["how many hours", "workload", "this week", "total work"]):
            week_end = now_utc + timedelta(days=7)
            due_week = [a for a in active if a.deadline_at and a.deadline_at <= week_end]
            total_rem = sum(compute_remaining_minutes(a, user.velocity_factor) for a in active) / 60.0
            week_rem = sum(compute_remaining_minutes(a, user.velocity_factor) for a in due_week) / 60.0
            reply_parts.append(
                f"You currently have **{len(active)} active assignments** totaling **{total_rem:.1f}h** of buffered remaining work.\n"
                f"- Due within 7 days: **{len(due_week)} tasks** (**{week_rem:.1f}h** remaining).\n"
                f"- Current adaptive velocity multiplier: **{user.velocity_factor:.2f}x**."
            )

        elif any(k in lower for k in ["what should i study", "study today", "today's plan", "plan for today", "next session"]):
            end_today = datetime(today.year, today.month, today.day, 23, 59, tzinfo=tz).astimezone(timezone.utc)
            today_sessions = (
                db.query(StudySession)
                .filter(
                    StudySession.user_id == user.id,
                    StudySession.start_at >= now_utc - timedelta(hours=1),
                    StudySession.start_at <= end_today,
                )
                .order_by(StudySession.start_at.asc())
                .all()
            )
            if not today_sessions:
                sched = generate_schedule(db, user, horizon_days=14, persist=True, source_tag="ai")
                today_sessions = [s for s in sched.sessions if s.start_at.astimezone(tz).date() == today]
            if today_sessions:
                lines = ["Here is your recommended focus plan for **today**:"]
                for s in today_sessions:
                    st = s.start_at.astimezone(tz).strftime("%H:%M")
                    en = s.end_at.astimezone(tz).strftime("%H:%M")
                    lines.append(f"- **{st}–{en}** ({s.duration_minutes}m): **{s.title}**")
                reply_parts.append("\n".join(lines))
            else:
                reply_parts.append("Your schedule for today is clear! You can increase today's availability in Planner or ask me `I have 4 hours available today`.")

        else:
            # Try optional external LLM with full grounded context; otherwise give intelligent summary
            snapshot = _build_context_snapshot(db, user)
            llm_text, used = await generate_llm_response(
                db,
                user.id,
                system_prompt=(
                    "You are Meridian, a concise, practical AI academic planning assistant. "
                    "Base all numbers strictly on the user's academic snapshot. Never claim to submit LMS work."
                ),
                user_prompt=f"{snapshot}\n\nUser question: {user_text}",
            )
            if llm_text:
                engine_used = used
                reply_parts.append(llm_text)
            else:
                top = [r for r in risks if r["risk_score"] > 0][:3]
                top_line = ", ".join(f"**{r['title']}** ({r['risk_score']:.0f}/100)" for r in top) or "all clear"
                reply_parts.append(
                    f"I checked your live academic state: **{len(active)} active tasks**, top risks: {top_line}.\n\n"
                    "Try commands like:\n"
                    "- *\"I have 5 hours available today and 4 hours tomorrow.\"*\n"
                    "- *\"Increase the priority of my operating systems project.\"*\n"
                    "- *\"Which assignments are most dangerous right now?\"*\n"
                    "- *\"I have an exam next Wednesday. Prepare a study plan.\"*\n"
                    "- *\"Move today's unfinished tasks without disrupting my deadlines.\"*"
                )

    msg = AssistantMessage(
        user_id=user.id,
        role="assistant",
        content="\n\n".join(reply_parts),
        actions_json=actions_taken,
        pending_confirmation_json=pending_confirmation,
        confirmation_status="pending" if pending_confirmation else None,
        engine_used=engine_used,
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return msg


def execute_confirmed_action(db: Session, user: User, message_id: str, approved: bool) -> AssistantMessage:
    msg = (
        db.query(AssistantMessage)
        .filter(AssistantMessage.id == message_id, AssistantMessage.user_id == user.id)
        .first()
    )
    if not msg or not msg.pending_confirmation_json:
        raise ValueError("Pending confirmation not found.")
    if msg.confirmation_status != "pending":
        return msg

    if not approved:
        msg.confirmation_status = "rejected"
        db.commit()
        follow = AssistantMessage(
            user_id=user.id,
            role="assistant",
            content="Understood — I cancelled that action and kept your schedule unchanged.",
            engine_used="meridian-hybrid",
        )
        db.add(follow)
        db.commit()
        db.refresh(follow)
        return follow

    action = msg.pending_confirmation_json
    atype = action.get("action_type")
    params = action.get("params", {})

    if atype == "reschedule_horizon":
        if params.get("mark_missed_today"):
            now = datetime.now(timezone.utc)
            missed = (
                db.query(StudySession)
                .filter(
                    StudySession.user_id == user.id,
                    StudySession.status == "planned",
                    StudySession.end_at < now,
                )
                .all()
            )
            for s in missed:
                s.status = "missed"
            db.commit()
        sched = generate_schedule(db, user, horizon_days=int(params.get("horizon_days", 7)), persist=True, source_tag="ai")
        msg.confirmation_status = "approved"
        msg.actions_json = list(msg.actions_json or []) + [
            {"type": "reschedule_executed", "sessions": len(sched.sessions), "status": sched.status}
        ]
        summary = (
            f"Done! Re-optimized the next **{sched.horizon_days} days** into **{len(sched.sessions)} study blocks** "
            f"(**{sched.total_scheduled_minutes / 60:.1f}h** scheduled, status: `{sched.status}`)."
        )
        if sched.warnings:
            summary += "\n\n⚠️ " + " ".join(sched.warnings)

    elif atype == "create_exam_plan":
        exam_dt = datetime.fromisoformat(f"{params['exam_date']}T09:00:00+00:00")
        plan = build_exam_prep_plan(
            db,
            user,
            course_or_title=params.get("subject", "Exam"),
            exam_date=exam_dt,
            total_hours=float(params.get("total_hours", 12.0)),
            persist=True,
        )
        msg.confirmation_status = "approved"
        msg.actions_json = list(msg.actions_json or []) + [
            {"type": "exam_plan_created", "assignment_id": plan["assignment_id"], "sessions": plan["sessions_created"]}
        ]
        summary = (
            f"Created **{plan['title']}** (**{plan['total_hours']:.1f}h** across 4 spaced phases) and scheduled "
            f"**{plan['sessions_created']} dedicated study sessions** before **{params['exam_date']}**."
        )
    else:
        msg.confirmation_status = "approved"
        summary = "Action completed."

    follow = AssistantMessage(
        user_id=user.id,
        role="assistant",
        content=summary,
        actions_json=msg.actions_json,
        engine_used="meridian-hybrid",
    )
    db.add(follow)
    db.commit()
    db.refresh(follow)
    return follow
