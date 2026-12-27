from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.lms.registry import get_provider, list_providers
from app.lms.sync_service import run_lms_sync
from app.models.entities import LMSConnection, SyncLog, User
from app.schemas.dto import LMSConnectRequest, LMSSyncTriggerRequest
from app.security.auth import get_current_user
from app.security.crypto import encrypt_json, encrypt_secret, mask_identifier

router = APIRouter(prefix="/lms", tags=["lms"])


def _serialize_conn(c: LMSConnection) -> dict:
    return {
        "id": c.id,
        "provider_id": c.provider_id,
        "display_name": c.display_name,
        "base_url": c.base_url,
        "auth_method": c.auth_method,
        "username_masked": c.username_masked,
        "persist_password": c.persist_password,
        "has_saved_token": bool(c.encrypted_token),
        "status": c.status,
        "last_error": c.last_error,
        "challenge_hint": c.challenge_hint,
        "auto_sync_enabled": c.auto_sync_enabled,
        "sync_interval_minutes": c.sync_interval_minutes,
        "last_synced_at": c.last_synced_at.isoformat() if c.last_synced_at else None,
        "metadata": c.metadata_json or {},
    }


def _serialize_log(l: SyncLog) -> dict:
    return {
        "id": l.id,
        "connection_id": l.connection_id,
        "status": l.status,
        "courses_found": l.courses_found,
        "assignments_added": l.assignments_added,
        "assignments_updated": l.assignments_updated,
        "deadlines_changed": l.deadlines_changed,
        "diff_summary": l.diff_summary_json or [],
        "error_message": l.error_message,
        "duration_ms": l.duration_ms,
        "started_at": l.started_at.isoformat() if l.started_at else None,
        "completed_at": l.completed_at.isoformat() if l.completed_at else None,
    }


@router.get("/providers")
def get_providers():
    return list_providers()


@router.get("/probe")
async def probe_lms(provider_id: str = "aut_moodle", base_url: str = "https://courses.aut.ac.ir"):
    provider = get_provider(provider_id)
    return await provider.probe_capabilities(base_url)


@router.get("/connections")
def list_connections(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conns = (
        db.query(LMSConnection)
        .filter(LMSConnection.user_id == user.id)
        .order_by(LMSConnection.created_at.desc())
        .all()
    )
    return [_serialize_conn(c) for c in conns]


@router.post("/connections")
async def connect_lms(
    payload: LMSConnectRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    provider = get_provider(payload.provider_id)
    conn = (
        db.query(LMSConnection)
        .filter(LMSConnection.user_id == user.id, LMSConnection.provider_id == payload.provider_id)
        .first()
    )
    if not conn:
        conn = LMSConnection(
            user_id=user.id,
            provider_id=payload.provider_id,
            display_name=provider.display_name,
        )
        db.add(conn)

    conn.base_url = (payload.base_url or provider.default_base_url).rstrip("/")
    conn.auth_method = payload.auth_method
    conn.persist_password = payload.persist_password
    conn.auto_sync_enabled = payload.auto_sync_enabled
    conn.sync_interval_minutes = payload.sync_interval_minutes
    if payload.username:
        conn.username_masked = mask_identifier(payload.username)

    if payload.persist_password and payload.username and payload.password:
        conn.encrypted_credentials = encrypt_json({"username": payload.username, "password": payload.password})
    elif not payload.persist_password:
        conn.encrypted_credentials = None

    if payload.token:
        conn.encrypted_token = encrypt_secret(payload.token)

    db.commit()
    db.refresh(conn)

    # Immediately run first sync using transient credentials (never stored in plaintext)
    log = await run_lms_sync(
        db,
        conn,
        transient_username=payload.username,
        transient_password=payload.password,
        transient_token=payload.token,
    )
    db.refresh(conn)
    return {"connection": _serialize_conn(conn), "sync_log": _serialize_log(log)}


@router.post("/connections/{conn_id}/sync")
async def trigger_sync(
    conn_id: str,
    payload: LMSSyncTriggerRequest = LMSSyncTriggerRequest(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conn = (
        db.query(LMSConnection)
        .filter(LMSConnection.id == conn_id, LMSConnection.user_id == user.id)
        .first()
    )
    if not conn:
        raise HTTPException(status_code=404, detail="LMS connection not found.")
    log = await run_lms_sync(
        db,
        conn,
        transient_username=payload.username,
        transient_password=payload.password,
        transient_token=payload.token,
    )
    db.refresh(conn)
    return {"connection": _serialize_conn(conn), "sync_log": _serialize_log(log)}


@router.delete("/connections/{conn_id}")
def delete_connection(conn_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conn = (
        db.query(LMSConnection)
        .filter(LMSConnection.id == conn_id, LMSConnection.user_id == user.id)
        .first()
    )
    if not conn:
        raise HTTPException(status_code=404, detail="LMS connection not found.")
    db.delete(conn)
    db.commit()
    return {"ok": True}


@router.get("/logs")
def list_sync_logs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    logs = (
        db.query(SyncLog)
        .filter(SyncLog.user_id == user.id)
        .order_by(SyncLog.started_at.desc())
        .limit(30)
        .all()
    )
    return [_serialize_log(l) for l in logs]
