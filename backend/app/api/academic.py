from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.ai.complexity import decompose_assignment, estimate_assignment_profile
from app.database import get_db
from app.models.entities import Assignment, AssignmentDependency, Course, User
from app.scheduler.risk import compute_remaining_minutes, recalculate_velocity_factor, refresh_user_risk_scores
from app.schemas.dto import (
    AssignmentCreateRequest,
    AssignmentUpdateRequest,
    CourseCreateRequest,
    DependencyRequest,
)
from app.security.auth import get_current_user

router = APIRouter(tags=["academic"])


def _serialize_course(c: Course) -> dict:
    return {
        "id": c.id,
        "code": c.code,
        "title": c.title,
        "instructor": c.instructor,
        "term": c.term,
        "credits": c.credits,
        "color": c.color,
        "lms_url": c.lms_url,
        "source_provider": c.source_provider,
        "assignment_count": len([a for a in c.assignments if not a.is_archived]),
    }


def _serialize_assignment(a: Assignment, deps_map: dict[str, list[str]], user: User) -> dict:
    now = datetime.now(timezone.utc)
    hours_left = None
    if a.deadline_at:
        dl = a.deadline_at if a.deadline_at.tzinfo else a.deadline_at.replace(tzinfo=timezone.utc)
        hours_left = round((dl - now).total_seconds() / 3600.0, 1)
    return {
        "id": a.id,
        "course_id": a.course_id,
        "course_code": a.course.code if a.course else "",
        "course_title": a.course.title if a.course else "General",
        "course_instructor": a.course.instructor if a.course else "",
        "course_color": a.course.color if a.course else "#64748b",
        "title": a.title,
        "description": a.description,
        "task_type": a.task_type,
        "deadline_at": a.deadline_at.isoformat() if a.deadline_at else None,
        "hours_until_due": hours_left,
        "estimated_minutes": a.estimated_minutes,
        "remaining_minutes": compute_remaining_minutes(a, user.velocity_factor),
        "actual_minutes": a.actual_minutes,
        "difficulty": a.difficulty,
        "priority": a.priority,
        "academic_weight": a.academic_weight,
        "progress_pct": a.progress_pct,
        "status": a.status,
        "grade_score": a.grade_score,
        "grade_max": a.grade_max,
        "feedback": a.feedback,
        "attachments": a.attachments_json or [],
        "subtasks": a.subtasks_json or [],
        "notes": a.notes,
        "tags": a.tags_json or [],
        "dependencies": deps_map.get(a.id, []),
        "user_overrides": a.user_overrides_json or {},
        "lms_url": a.lms_url,
        "source_provider": a.source_provider,
        "risk_score": a.risk_score,
        "risk_level": a.risk_level,
    }


@router.get("/courses")
def list_courses(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    courses = db.query(Course).filter(Course.user_id == user.id, Course.is_archived == False).order_by(Course.title).all()
    return [_serialize_course(c) for c in courses]


@router.post("/courses", status_code=201)
def create_course(payload: CourseCreateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = Course(
        user_id=user.id,
        code=payload.code,
        title=payload.title,
        instructor=payload.instructor,
        term=payload.term,
        credits=payload.credits,
        color=payload.color,
        source_provider="manual",
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return _serialize_course(c)


@router.delete("/courses/{course_id}")
def delete_course(course_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    c = db.query(Course).filter(Course.id == course_id, Course.user_id == user.id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Course not found.")
    db.delete(c)
    db.commit()
    return {"ok": True}


@router.get("/assignments")
def list_assignments(
    status: Optional[str] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    course_id: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    refresh_user_risk_scores(db, user.id)
    q = db.query(Assignment).filter(Assignment.user_id == user.id, Assignment.is_archived == False)
    if status:
        q = q.filter(Assignment.status == status)
    if priority:
        q = q.filter(Assignment.priority == priority)
    if course_id:
        q = q.filter(Assignment.course_id == course_id)
    items = q.order_by(Assignment.deadline_at.asc().nulls_last()).all()
    if search:
        s = search.lower()
        items = [a for a in items if s in a.title.lower() or s in a.description.lower() or (a.course and s in a.course.title.lower())]

    deps = db.query(AssignmentDependency).filter(AssignmentDependency.user_id == user.id).all()
    deps_map: dict[str, list[str]] = {}
    for d in deps:
        deps_map.setdefault(d.assignment_id, []).append(d.depends_on_id)
    return [_serialize_assignment(a, deps_map, user) for a in items]


@router.post("/assignments", status_code=201)
def create_assignment(
    payload: AssignmentCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = estimate_assignment_profile(payload.title, payload.description, payload.task_type)
    a = Assignment(
        user_id=user.id,
        course_id=payload.course_id,
        source_provider="manual",
        title=payload.title,
        description=payload.description,
        task_type=payload.task_type,
        deadline_at=payload.deadline_at,
        estimated_minutes=payload.estimated_minutes if payload.estimated_minutes is not None else 0,
        difficulty=payload.difficulty or profile["difficulty"],
        priority=payload.priority or profile["recommended_priority"],
        academic_weight=payload.academic_weight,
        notes=payload.notes,
        subtasks_json=[],
    )
    db.add(a)
    db.commit()
    db.refresh(a)
    refresh_user_risk_scores(db, user.id)
    db.refresh(a)
    return _serialize_assignment(a, {}, user)


@router.patch("/assignments/{assignment_id}")
def update_assignment(
    assignment_id: str,
    payload: AssignmentUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    a = db.query(Assignment).filter(Assignment.id == assignment_id, Assignment.user_id == user.id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Assignment not found.")

    overrides = dict(a.user_overrides_json or {})
    data = payload.model_dump(exclude_unset=True)
    for key, val in data.items():
        if key in ("title", "description", "deadline_at", "estimated_minutes", "difficulty", "priority"):
            overrides[key] = True
        setattr(a, key, val)

    # Keep progress & status coherent
    if data.get("status") in ("completed", "submitted", "graded"):
        a.progress_pct = 100
    elif data.get("progress_pct") == 100 and a.status in ("pending", "in_progress", "overdue"):
        a.status = "completed"

    a.user_overrides_json = overrides
    db.commit()

    if a.status in ("completed", "submitted", "graded") and a.actual_minutes > 0:
        recalculate_velocity_factor(db, user)

    refresh_user_risk_scores(db, user.id)
    db.refresh(a)
    deps = [d.depends_on_id for d in db.query(AssignmentDependency).filter(AssignmentDependency.assignment_id == a.id).all()]
    return _serialize_assignment(a, {a.id: deps}, user)


@router.delete("/assignments/{assignment_id}")
def delete_assignment(assignment_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = db.query(Assignment).filter(Assignment.id == assignment_id, Assignment.user_id == user.id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    db.delete(a)
    db.commit()
    return {"ok": True}


@router.post("/assignments/{assignment_id}/decompose")
def decompose_task(assignment_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = db.query(Assignment).filter(Assignment.id == assignment_id, Assignment.user_id == user.id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    subtasks = decompose_assignment(a.title, a.description, a.task_type, a.estimated_minutes)
    a.subtasks_json = subtasks
    db.commit()
    return {"assignment_id": a.id, "subtasks": subtasks}


@router.post("/assignments/{assignment_id}/estimate")
def ai_estimate_task(assignment_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = db.query(Assignment).filter(Assignment.id == assignment_id, Assignment.user_id == user.id).first()
    if not a:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    return estimate_assignment_profile(a.title, a.description, a.task_type)


@router.post("/assignments/{assignment_id}/dependencies", status_code=201)
def add_dependency(
    assignment_id: str,
    payload: DependencyRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if assignment_id == payload.depends_on_id:
        raise HTTPException(status_code=400, detail="An assignment cannot depend on itself.")
    a = db.query(Assignment).filter(Assignment.id == assignment_id, Assignment.user_id == user.id).first()
    b = db.query(Assignment).filter(Assignment.id == payload.depends_on_id, Assignment.user_id == user.id).first()
    if not a or not b:
        raise HTTPException(status_code=404, detail="Assignment not found.")
    exists = (
        db.query(AssignmentDependency)
        .filter(
            AssignmentDependency.assignment_id == assignment_id,
            AssignmentDependency.depends_on_id == payload.depends_on_id,
        )
        .first()
    )
    if not exists:
        db.add(
            AssignmentDependency(
                user_id=user.id, assignment_id=assignment_id, depends_on_id=payload.depends_on_id
            )
        )
        db.commit()
    return {"ok": True}


@router.delete("/assignments/{assignment_id}/dependencies/{depends_on_id}")
def remove_dependency(
    assignment_id: str,
    depends_on_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.query(AssignmentDependency).filter(
        AssignmentDependency.user_id == user.id,
        AssignmentDependency.assignment_id == assignment_id,
        AssignmentDependency.depends_on_id == depends_on_id,
    ).delete()
    db.commit()
    return {"ok": True}
