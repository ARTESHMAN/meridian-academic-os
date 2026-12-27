from __future__ import annotations

import os
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

# Point test DB to an isolated temporary SQLite file BEFORE importing app
_TMP_DIR = tempfile.mkdtemp(prefix="meridian_test_")
os.environ["MERIDIAN_DATABASE_URL"] = f"sqlite:///{Path(_TMP_DIR, 'test.db').as_posix()}"
os.environ["MERIDIAN_SCHEDULER_ENABLED"] = "false"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from app.ai.complexity import estimate_assignment_profile
from app.ai.nl_parser import (
    parse_availability_constraints,
    parse_duration_update,
    parse_exam_request,
    parse_priority_command,
)
from app.database import SessionLocal, init_db
from app.lms.aut_moodle import _has_captcha_or_mfa
from app.lms.base import NormalizedAssignment, NormalizedCourse
from app.lms.sync_service import _compute_source_hash
from app.main import app
from app.models.entities import Assignment, AvailabilityOverride, AvailabilityRule, Course, User
from app.scheduler.engine import generate_schedule
from app.security.auth import create_access_token, decode_access_token
from app.security.crypto import decrypt_secret, encrypt_secret, hash_password, mask_identifier, verify_password


@pytest.fixture(scope="module", autouse=True)
def setup_db():
    init_db()
    yield


def test_crypto_and_jwt_security():
    hashed = hash_password("SuperSecret!2026")
    assert hashed.startswith("scrypt$")
    assert verify_password("SuperSecret!2026", hashed) is True
    assert verify_password("wrong", hashed) is False

    cipher = encrypt_secret("moodle_token_xyz_123")
    assert "moodle_token_xyz_123" not in cipher
    assert decrypt_secret(cipher) == "moodle_token_xyz_123"
    assert decrypt_secret("corrupted") == ""

    assert mask_identifier("40131099") == "40****99"

    tok = create_access_token("u-1", "test@aut.ac.ir")
    decoded = decode_access_token(tok)
    assert decoded and decoded["sub"] == "u-1"


def test_lms_challenge_detection_never_bypasses():
    assert _has_captcha_or_mfa('<input name="otp" type="text">') is not None
    assert _has_captcha_or_mfa('<div class="g-recaptcha"></div>') is not None
    assert _has_captcha_or_mfa('<form><input name="username"><input name="password"></form>') is None


def test_source_hash_change_detection():
    base = NormalizedAssignment(
        external_id="a1",
        course_external_id="c1",
        title="HW1",
        description="Initial",
        deadline_at=datetime(2026, 12, 30, 20, 0, tzinfo=timezone.utc),
    )
    changed = NormalizedAssignment(
        external_id="a1",
        course_external_id="c1",
        title="HW1",
        description="Initial",
        deadline_at=datetime(2027, 1, 2, 20, 0, tzinfo=timezone.utc),
    )
    assert _compute_source_hash(base) != _compute_source_hash(changed)


def test_nl_parsers():
    today = date(2026, 12, 27)  # Sunday
    parsed = parse_availability_constraints(
        "I have 5 hours available today, 3 hours tomorrow, and 6 hours on Thursday.", today
    )
    assert len(parsed) == 3
    by_date = {p["date_iso"]: p["hours"] for p in parsed}
    assert by_date["2026-12-27"] == 5.0
    assert by_date["2026-12-28"] == 3.0
    assert by_date["2026-12-31"] == 6.0

    assert parse_priority_command("Increase the priority of my OS project to critical")["priority"] == "critical"
    assert parse_duration_update("This assignment will take approximately 10 hours") == 10.0
    exam = parse_exam_request("I have an exam next Wednesday for AI. Prepare a 14 hour study plan.", today)
    assert exam is not None and exam["total_hours"] == 14.0


def test_complexity_estimator():
    prof = estimate_assignment_profile(
        "xv6 Kernel Scheduler & Concurrency Benchmark",
        "Implement MLFQ with race condition proofs and benchmark graphs",
        "project",
    )
    assert prof["difficulty"] == 5
    assert prof["estimated_minutes"] >= 480
    assert len(prof["subtasks"]) >= 3


def test_cpsat_scheduler_respects_hard_capacity_constraints():
    """Exact prompt scenario: 5h today, 5h tomorrow; A=10h critical, B=4h due 3d, C=2h due tomorrow."""
    db = SessionLocal()
    try:
        u = User(
            email="sched_test@aut.ac.ir",
            full_name="Scheduler Tester",
            password_hash=hash_password("pass1234"),
            timezone="UTC",
            velocity_factor=1.0,
        )
        db.add(u)
        db.commit()
        db.refresh(u)

        for dow in range(7):
            db.add(
                AvailabilityRule(
                    user_id=u.id,
                    day_of_week=dow,
                    available_minutes=300,  # 5h/day
                    preferred_start_hour=9,
                    preferred_end_hour=21,
                    max_session_minutes=120,
                    break_minutes=30,
                )
            )
        now = datetime(2026, 12, 27, 8, 0, tzinfo=timezone.utc)
        c = Course(user_id=u.id, code="CE-401", title="Operating Systems")
        db.add(c)
        db.commit()
        db.refresh(c)

        db.add_all(
            [
                Assignment(
                    user_id=u.id, course_id=c.id, title="Assignment A",
                    estimated_minutes=600, difficulty=4, priority="critical",
                    deadline_at=now + timedelta(days=5), academic_weight=20,
                ),
                Assignment(
                    user_id=u.id, course_id=c.id, title="Assignment B",
                    estimated_minutes=240, difficulty=3, priority="medium",
                    deadline_at=now + timedelta(days=3), academic_weight=8,
                ),
                Assignment(
                    user_id=u.id, course_id=c.id, title="Assignment C",
                    estimated_minutes=120, difficulty=2, priority="high",
                    deadline_at=now + timedelta(days=1, hours=12), academic_weight=5,
                ),
            ]
        )
        db.commit()

        res = generate_schedule(db, u, horizon_days=4, persist=True, start_from=now)
        assert res.status in ("optimal", "feasible")
        assert len(res.sessions) > 0
        # Hard invariant: NEVER exceed 5h (300m) on any day
        for day in res.daily_load:
            assert day["total_minutes"] <= 300, f"Overbooked day: {day}"
        # Hard invariant: NO overlapping sessions
        ordered = sorted(res.sessions, key=lambda s: s.start_at)
        for i in range(len(ordered) - 1):
            assert ordered[i].end_at <= ordered[i + 1].start_at
        # Hard invariant: Assignment C (due tomorrow) is scheduled in first 2 days
        c_sessions = [s for s in res.sessions if s.title == "Assignment C"]
        assert c_sessions and all(s.end_at <= now + timedelta(days=1, hours=12) for s in c_sessions)
    finally:
        db.close()


def test_full_api_workflow():
    client = TestClient(app)

    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    # Demo sandbox login seeds AUT courses, assignments, classes, history & CP-SAT schedule
    r = client.post("/api/v1/auth/demo")
    assert r.status_code == 200
    assert r.json()["is_demo"] is True

    # Dashboard analytics
    r = client.get("/api/v1/analytics/overview")
    assert r.status_code == 200
    data = r.json()
    assert data["kpis"]["total_active"] >= 5
    assert len(data["upcoming_load"]) == 7

    # Assignments list & AI estimate
    r = client.get("/api/v1/assignments")
    assert r.status_code == 200
    tasks = r.json()
    assert len(tasks) >= 8
    first_id = tasks[0]["id"]

    r = client.post(f"/api/v1/assignments/{first_id}/decompose")
    assert r.status_code == 200
    assert len(r.json()["subtasks"]) >= 2

    # Calendar endpoint
    today = date.today()
    r = client.get(f"/api/v1/calendar?start={today.isoformat()}&end={(today + timedelta(days=7)).isoformat()}")
    assert r.status_code == 200
    cal = r.json()
    assert len(cal["sessions"]) > 0
    assert len(cal["deadlines"]) > 0

    # AI Assistant: NL availability update
    r = client.post("/api/v1/assistant/chat", json={"message": "I have 5 hours available today and 4 hours tomorrow."})
    assert r.status_code == 200
    assert len(r.json()["actions"]) >= 2

    # AI Assistant: Consequential action returns pending confirmation card (never silently overwrites!)
    r = client.post("/api/v1/assistant/chat", json={"message": "I couldn't finish yesterday's tasks. Rearrange my next 5 days."})
    assert r.status_code == 200
    msg_data = r.json()
    assert msg_data["confirmation_status"] == "pending"
    assert msg_data["pending_confirmation"] is not None

    # Confirm the pending action
    r = client.post(f"/api/v1/assistant/messages/{msg_data['id']}/confirm", json={"approved": True})
    assert r.status_code == 200
    assert "Re-optimized" in r.json()["content"]

    # What-if scenario does NOT mutate DB
    r = client.post(
        "/api/v1/schedule/what-if",
        json={
            "horizon_days": 5,
            "extra_assignments": [
                {"title": "Surprise Compiler Project", "estimated_minutes": 480, "difficulty": 5, "priority": "critical"}
            ],
        },
    )
    assert r.status_code == 200
    assert any(s["title"] == "Surprise Compiler Project" for s in r.json()["sessions"])

    # Weekly report
    r = client.post("/api/v1/reports/weekly/generate")
    assert r.status_code == 200
    assert "Weekly Academic Review" in r.json()["summary_markdown"]

    # Notifications
    r = client.get("/api/v1/notifications")
    assert r.status_code == 200
    assert "items" in r.json()


def test_split_windows_and_zero_hour_default():
    """Verify CP-SAT schedules ONLY inside split daily windows (e.g. 15:00-16:00 & 20:00-21:00) and skips 0h tasks."""
    db = SessionLocal()
    try:
        u = User(
            email="split_win@aut.ac.ir",
            full_name="Split Window Tester",
            password_hash=hash_password("pass1234"),
            timezone="UTC",
            velocity_factor=1.0,
        )
        db.add(u)
        db.commit()
        db.refresh(u)

        for dow in range(7):
            db.add(
                AvailabilityRule(
                    user_id=u.id,
                    day_of_week=dow,
                    available_minutes=120,
                    windows_json=[
                        {"start": "15:00", "end": "16:00"},
                        {"start": "20:00", "end": "21:00"},
                    ],
                    max_session_minutes=60,
                    break_minutes=30,
                )
            )
        now = datetime(2026, 12, 27, 8, 0, tzinfo=timezone.utc)
        db.add_all(
            [
                Assignment(
                    user_id=u.id, title="Zero Hour Task", estimated_minutes=0,
                    priority="high", deadline_at=now + timedelta(days=2),
                ),
                Assignment(
                    user_id=u.id, title="Two Hour Task", estimated_minutes=120,
                    difficulty=1, priority="critical", deadline_at=now + timedelta(days=2),
                ),
            ]
        )
        db.commit()

        res = generate_schedule(db, u, horizon_days=2, persist=True, start_from=now)
        # Zero-hour task must NOT be scheduled
        assert not any(s.title == "Zero Hour Task" for s in res.sessions)
        two_h = [s for s in res.sessions if s.title == "Two Hour Task"]
        assert two_h
        for s in two_h:
            assert s.start_at.hour in (15, 20), f"Scheduled outside split windows: {s.start_at}"
    finally:
        db.close()
