from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.lms.sync_service import run_lms_sync
from app.models.entities import (
    Assignment,
    AssignmentDependency,
    AvailabilityRule,
    CalendarEvent,
    LMSConnection,
    NotificationPreference,
    RecurringEvent,
    StudySession,
    User,
)
from app.scheduler.engine import generate_schedule
from app.security.crypto import hash_password

DEMO_EMAIL = "demo@aut.ac.ir"


def ensure_default_availability(db: Session, user_id: str) -> None:
    existing = db.query(AvailabilityRule).filter(AvailabilityRule.user_id == user_id).count()
    if existing > 0:
        return
    # Sensible university week (AUT runs Sat-Wed lectures, Thu-Fri lighter/flexible)
    defaults = [
        (0, 300, 9, 22, 120, 30),  # Mon: 5h
        (1, 240, 9, 22, 90, 30),   # Tue: 4h
        (2, 360, 9, 22, 120, 30),  # Wed: 6h
        (3, 300, 10, 22, 120, 30), # Thu: 5h
        (4, 180, 10, 21, 90, 30),  # Fri: 3h
        (5, 300, 9, 22, 120, 30),  # Sat: 5h
        (6, 240, 9, 22, 120, 30),  # Sun: 4h
    ]
    for dow, mins, ps, pe, ms, br in defaults:
        db.add(
            AvailabilityRule(
                user_id=user_id,
                day_of_week=dow,
                available_minutes=mins,
                preferred_start_hour=ps,
                preferred_end_hour=pe,
                max_session_minutes=ms,
                break_minutes=br,
                is_enabled=True,
            )
        )
    if not db.query(NotificationPreference).filter(NotificationPreference.user_id == user_id).first():
        db.add(NotificationPreference(user_id=user_id))
    db.commit()


async def get_or_create_demo_user(db: Session) -> User:
    user = db.query(User).filter(User.email == DEMO_EMAIL).first()
    if user:
        return user

    user = User(
        email=DEMO_EMAIL,
        full_name="Artesh · AUT CE Student",
        password_hash=hash_password("demo-meridian-2026"),
        timezone="Asia/Tehran",
        theme="dark",
        is_demo=True,
        velocity_factor=1.08,
        study_streak_days=6,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    ensure_default_availability(db, user.id)

    # Recurring AUT lecture blocks
    classes = [
        ("Operating Systems Lecture", 5, 9 * 60, 10 * 60 + 30, "class", "#6366f1"),
        ("Operating Systems Lecture", 0, 9 * 60, 10 * 60 + 30, "class", "#6366f1"),
        ("Design of Algorithms", 6, 10 * 60 + 30, 12 * 60, "class", "#0ea5e9"),
        ("Design of Algorithms", 1, 10 * 60 + 30, 12 * 60, "class", "#0ea5e9"),
        ("Computer Networks", 5, 13 * 60 + 30, 15 * 60, "class", "#10b981"),
        ("Database Systems Lab", 2, 14 * 60, 16 * 60, "lab", "#f59e0b"),
        ("Artificial Intelligence", 0, 14 * 60, 15 * 60 + 30, "class", "#ec4899"),
    ]
    for title, dow, sm, em, etype, color in classes:
        db.add(
            RecurringEvent(
                user_id=user.id,
                title=title,
                day_of_week=dow,
                start_minute=sm,
                end_minute=em,
                event_type=etype,
                color=color,
            )
        )
    db.commit()

    # Connect AUT Sandbox LMS & sync once
    conn = LMSConnection(
        user_id=user.id,
        provider_id="aut_sandbox",
        display_name="AUT CE Semester Sandbox (Demo)",
        base_url="https://courses.aut.ac.ir",
        auth_method="sandbox",
        username_masked="40*****99",
        status="disconnected",
        auto_sync_enabled=False,
    )
    db.add(conn)
    db.commit()
    db.refresh(conn)

    await run_lms_sync(db, conn)

    # Tune a couple realistic details (progress, priorities, dependency, historical completed sessions)
    now = datetime.now(timezone.utc)
    a_os = db.query(Assignment).filter(Assignment.user_id == user.id, Assignment.external_id == "aut_demo_a1").first()
    a_algo = db.query(Assignment).filter(Assignment.user_id == user.id, Assignment.external_id == "aut_demo_a2").first()
    a_rl = db.query(Assignment).filter(Assignment.user_id == user.id, Assignment.external_id == "aut_demo_a7").first()
    a_exam = db.query(Assignment).filter(Assignment.user_id == user.id, Assignment.external_id == "aut_demo_a5").first()
    a_graded = db.query(Assignment).filter(Assignment.user_id == user.id, Assignment.external_id == "aut_demo_a9").first()

    if a_os:
        a_os.priority = "critical"
        a_os.estimated_minutes = 600
        a_os.progress_pct = 25
        a_os.actual_minutes = 165
        a_os.notes = "MLFQ queue starvation edge case still needs unit test coverage."
    if a_algo:
        a_algo.priority = "high"
        a_algo.estimated_minutes = 240
    if a_rl and a_exam:
        db.add(AssignmentDependency(user_id=user.id, assignment_id=a_rl.id, depends_on_id=a_exam.id))
    if a_graded:
        a_graded.estimated_minutes = 180
        a_graded.actual_minutes = 195

    # Historical completed study sessions for rich analytics trend charts
    for days_ago, mins in [(6, 180), (5, 240), (4, 150), (3, 300), (2, 210), (1, 270)]:
        st = (now - timedelta(days=days_ago)).replace(hour=10, minute=0, second=0, microsecond=0)
        db.add(
            StudySession(
                user_id=user.id,
                assignment_id=a_os.id if (a_os and days_ago % 2 == 0) else (a_algo.id if a_algo else None),
                title="Deep Focus Block" if days_ago % 2 else "Problem Solving Session",
                start_at=st,
                end_at=st + timedelta(minutes=mins),
                duration_minutes=mins,
                status="completed",
                is_locked=True,
                source="optimizer",
                rationale="Completed historical focus block",
            )
        )

    # A couple personal calendar events
    db.add(
        CalendarEvent(
            user_id=user.id,
            title="Study Group — Algorithms DP Proofs",
            event_type="meeting",
            start_at=(now + timedelta(days=1)).replace(hour=16, minute=0, second=0, microsecond=0),
            end_at=(now + timedelta(days=1)).replace(hour=17, minute=30, second=0, microsecond=0),
            color="#0ea5e9",
            blocks_study=True,
        )
    )
    if a_exam and a_exam.deadline_at:
        db.add(
            CalendarEvent(
                user_id=user.id,
                course_id=a_exam.course_id,
                title="AI Midterm Exam (Hall B-204)",
                event_type="exam",
                start_at=a_exam.deadline_at,
                end_at=a_exam.deadline_at + timedelta(hours=2),
                color="#ec4899",
                blocks_study=True,
            )
        )

    db.commit()

    # Generate initial optimal CP-SAT study schedule!
    generate_schedule(db, user, horizon_days=14, persist=True, source_tag="optimizer")
    return user
