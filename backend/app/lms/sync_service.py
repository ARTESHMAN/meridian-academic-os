from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.ai.complexity import estimate_assignment_profile
from app.lms.base import (
    LMSAuthError,
    LMSChallengeRequired,
    LMSCredentials,
    LMSError,
    NormalizedAssignment,
)
from app.lms.registry import get_provider
from app.models.entities import (
    Assignment,
    Course,
    LMSConnection,
    Notification,
    SyncLog,
    User,
)
from app.security.crypto import decrypt_json, decrypt_secret, encrypt_secret


def _compute_source_hash(item: NormalizedAssignment) -> str:
    payload = {
        "title": item.title,
        "description": item.description,
        "deadline_at": item.deadline_at.isoformat() if item.deadline_at else None,
        "status": item.status,
        "grade_score": item.grade_score,
        "feedback": item.feedback,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def _emit_notification(
    db: Session,
    user_id: str,
    category: str,
    severity: str,
    title: str,
    message: str,
    assignment_id: Optional[str] = None,
    dedup_key: Optional[str] = None,
) -> None:
    if dedup_key:
        exists = (
            db.query(Notification)
            .filter(Notification.user_id == user_id, Notification.dedup_key == dedup_key)
            .first()
        )
        if exists:
            return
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


async def run_lms_sync(
    db: Session,
    connection: LMSConnection,
    transient_password: str = "",
    transient_username: str = "",
    transient_token: str = "",
) -> SyncLog:
    """Execute a read-only LMS sync with full diff detection and user-override protection."""
    started = time.perf_counter()
    log = SyncLog(
        connection_id=connection.id,
        user_id=connection.user_id,
        status="running",
    )
    db.add(log)
    connection.status = "syncing"
    connection.last_error = None
    connection.challenge_hint = None
    db.commit()

    try:
        provider = get_provider(connection.provider_id)
        stored_creds = decrypt_json(connection.encrypted_credentials)
        stored_token = decrypt_secret(connection.encrypted_token)

        creds = LMSCredentials(
            username=transient_username or stored_creds.get("username", ""),
            password=transient_password or stored_creds.get("password", ""),
            token=transient_token or stored_token,
            auth_method=connection.auth_method,
            base_url=connection.base_url,
        )

        payload = await provider.authenticate_and_fetch(creds)

        # Save refreshed token encrypted at rest
        if payload.token:
            connection.encrypted_token = encrypt_secret(payload.token)

        # Upsert courses
        ext_to_course: dict[str, Course] = {}
        for nc in payload.courses:
            existing_c = (
                db.query(Course)
                .filter(Course.user_id == connection.user_id, Course.external_id == nc.external_id)
                .first()
            )
            if existing_c:
                existing_c.title = nc.title
                existing_c.code = nc.code or existing_c.code
                if nc.instructor:
                    existing_c.instructor = nc.instructor
                if nc.lms_url:
                    existing_c.lms_url = nc.lms_url
                ext_to_course[nc.external_id] = existing_c
            else:
                new_c = Course(
                    user_id=connection.user_id,
                    external_id=nc.external_id,
                    source_provider=connection.provider_id,
                    code=nc.code,
                    title=nc.title,
                    instructor=nc.instructor,
                    term=nc.term,
                    credits=nc.credits,
                    color=nc.color,
                    lms_url=nc.lms_url,
                )
                db.add(new_c)
                db.flush()
                ext_to_course[nc.external_id] = new_c

        diff_items: list[dict] = []
        added = 0
        updated = 0
        deadlines_changed = 0
        now = datetime.now(timezone.utc)

        for na in payload.assignments:
            src_hash = _compute_source_hash(na)
            course_obj = ext_to_course.get(na.course_external_id)
            existing = (
                db.query(Assignment)
                .filter(Assignment.user_id == connection.user_id, Assignment.external_id == na.external_id)
                .first()
            )

            attachments_data = [
                {
                    "name": att.name,
                    "url": att.url,
                    "size_bytes": att.size_bytes,
                    "mime_type": att.mime_type,
                }
                for att in na.attachments
            ]

            if not existing:
                # Use intelligent complexity estimator on freshly imported assignments
                profile = estimate_assignment_profile(na.title, na.description, na.task_type)
                computed_status = na.status
                if na.deadline_at and na.deadline_at < now and computed_status == "pending":
                    computed_status = "overdue"
                progress = 100 if computed_status in ("submitted", "graded", "completed") else (
                    30 if computed_status == "in_progress" else 0
                )
                new_a = Assignment(
                    user_id=connection.user_id,
                    course_id=course_obj.id if course_obj else None,
                    external_id=na.external_id,
                    source_provider=connection.provider_id,
                    title=na.title,
                    description=na.description,
                    task_type=na.task_type,
                    deadline_at=na.deadline_at,
                    available_from=na.available_from,
                    # Default to 0 hours so the user explicitly decides how long each task needs
                    estimated_minutes=0,
                    difficulty=profile["difficulty"],
                    priority=profile["recommended_priority"],
                    academic_weight=na.academic_weight,
                    progress_pct=progress,
                    status=computed_status,
                    grade_score=na.grade_score,
                    grade_max=na.grade_max,
                    feedback=na.feedback,
                    attachments_json=attachments_data,
                    subtasks_json=[],
                    source_hash=src_hash,
                    lms_url=na.lms_url,
                )
                db.add(new_a)
                db.flush()
                added += 1
                diff_items.append({"type": "added", "title": na.title, "course": course_obj.code if course_obj else ""})
                _emit_notification(
                    db,
                    connection.user_id,
                    "new_lms_assignment",
                    "info",
                    f"New LMS task: {na.title[:80]}",
                    f"Imported from {course_obj.title if course_obj else 'LMS'}. Set your required study hours in Assignments.",
                    assignment_id=new_a.id,
                    dedup_key=f"lms_new_{na.external_id}",
                )
            elif existing.source_hash != src_hash:
                overrides = existing.user_overrides_json or {}
                changes: list[str] = []

                if "title" not in overrides and existing.title != na.title:
                    existing.title = na.title
                    changes.append("title")
                if "description" not in overrides and existing.description != na.description:
                    existing.description = na.description
                    changes.append("description")
                if na.deadline_at and existing.deadline_at != na.deadline_at:
                    if "deadline_at" not in overrides:
                        old_dl = existing.deadline_at.isoformat() if existing.deadline_at else "none"
                        existing.deadline_at = na.deadline_at
                        changes.append(f"deadline ({old_dl[:10]} -> {na.deadline_at.isoformat()[:10]})")
                        deadlines_changed += 1
                        _emit_notification(
                            db,
                            connection.user_id,
                            "changed_deadline",
                            "warning",
                            f"Deadline updated: {existing.title[:70]}",
                            f"New deadline detected on LMS: {na.deadline_at.strftime('%Y-%m-%d %H:%M UTC')}.",
                            assignment_id=existing.id,
                            dedup_key=f"dl_{na.external_id}_{na.deadline_at.isoformat()[:13]}",
                        )
                    else:
                        changes.append("lms_deadline_changed_override_preserved")

                if na.grade_score is not None:
                    existing.grade_score = na.grade_score
                    existing.grade_max = na.grade_max
                    existing.status = "graded"
                    existing.progress_pct = 100
                    changes.append("grade")
                elif na.status in ("submitted", "graded") and existing.status not in ("completed", "graded"):
                    existing.status = na.status
                    existing.progress_pct = 100
                    changes.append("status")

                if na.feedback:
                    existing.feedback = na.feedback
                if attachments_data:
                    existing.attachments_json = attachments_data
                existing.source_hash = src_hash
                updated += 1
                diff_items.append({"type": "updated", "title": existing.title, "changes": changes})

        # Update connection status
        connection.status = "connected"
        connection.last_synced_at = datetime.now(timezone.utc)
        meta = dict(connection.metadata_json or {})
        meta["auth_method_used"] = payload.auth_method_used
        meta["user_display_name"] = payload.user_display_name
        meta["warnings"] = payload.warnings
        connection.metadata_json = meta

        log.status = "partial" if payload.warnings else "success"
        log.courses_found = len(payload.courses)
        log.assignments_added = added
        log.assignments_updated = updated
        log.deadlines_changed = deadlines_changed
        log.diff_summary_json = diff_items
        log.duration_ms = int((time.perf_counter() - started) * 1000)
        log.completed_at = datetime.now(timezone.utc)
        db.commit()

        # Recalculate risk scores after sync
        from app.scheduler.risk import refresh_user_risk_scores
        refresh_user_risk_scores(db, connection.user_id)
        return log

    except LMSChallengeRequired as exc:
        connection.status = "challenge_required"
        connection.challenge_hint = str(exc)
        connection.last_error = str(exc)
        log.status = "challenge_required"
        log.error_message = str(exc)
        log.duration_ms = int((time.perf_counter() - started) * 1000)
        log.completed_at = datetime.now(timezone.utc)
        db.commit()
        return log

    except (LMSAuthError, LMSError, Exception) as exc:
        connection.status = "error"
        connection.last_error = str(exc)
        log.status = "error"
        log.error_message = str(exc)
        log.duration_ms = int((time.perf_counter() - started) * 1000)
        log.completed_at = datetime.now(timezone.utc)
        db.commit()
        return log
