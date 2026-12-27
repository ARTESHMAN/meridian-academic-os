from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from pydantic import BaseModel

from app.database import get_db
from app.demo_seed import ensure_default_availability, get_or_create_demo_user
from app.lms.sync_service import run_lms_sync
from app.models.entities import LMSConnection, User
from app.schemas.dto import LoginRequest, RegisterRequest, UserOut, UserUpdateRequest
from app.security.auth import (
    clear_session_cookie,
    create_access_token,
    get_current_user,
    set_session_cookie,
)
from app.security.crypto import encrypt_json, hash_password, mask_identifier, verify_password
import secrets


class AUTLoginRequest(BaseModel):
    username: str
    password: str
    persist_password: bool = False

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        timezone=user.timezone,
        theme=user.theme,
        is_demo=user.is_demo,
        velocity_factor=user.velocity_factor,
        study_streak_days=user.study_streak_days,
    )


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, response: Response, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        timezone=payload.timezone or "Asia/Tehran",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    ensure_default_availability(db, user.id)
    token = create_access_token(user.id, user.email)
    set_session_cookie(response, token)
    return {**_user_out(user).model_dump(), "access_token": token}


@router.post("/login")
def login(payload: LoginRequest, response: Response, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = create_access_token(user.id, user.email)
    set_session_cookie(response, token)
    return {**_user_out(user).model_dump(), "access_token": token}


@router.post("/aut-sso")
async def aut_sso_login(payload: AUTLoginRequest, response: Response, db: Session = Depends(get_db)):
    """One-step login using AUT Unified SSO (ورود با سامانه یکپارچه) username & password.

    Authenticates against accounts.aut.ac.ir/cas/login (never bypasses CAPTCHA/MFA),
    syncs real courses/assignments/descriptions/attachments, and issues a local Meridian session.
    """
    username = payload.username.strip()
    password = payload.password
    if not username or not password:
        raise HTTPException(status_code=400, detail="AUT username and password are required.")

    synthetic_email = f"{username.lower()}@aut.ac.ir"
    user = db.query(User).filter(User.email == synthetic_email).first()
    created_new = False
    if not user:
        user = User(
            email=synthetic_email,
            full_name=username,
            password_hash=hash_password(secrets.token_urlsafe(32)),
            timezone="Asia/Tehran",
            theme="dark",
            is_demo=False,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        ensure_default_availability(db, user.id)
        created_new = True

    conn = (
        db.query(LMSConnection)
        .filter(LMSConnection.user_id == user.id, LMSConnection.provider_id == "aut_moodle")
        .first()
    )
    if not conn:
        conn = LMSConnection(
            user_id=user.id,
            provider_id="aut_moodle",
            display_name="AUT Moodle LMS (courses.aut.ac.ir)",
            base_url="https://courses.aut.ac.ir",
        )
        db.add(conn)

    conn.auth_method = "cas_sso"
    conn.username_masked = mask_identifier(username)
    conn.persist_password = payload.persist_password
    if payload.persist_password:
        conn.encrypted_credentials = encrypt_json({"username": username, "password": password})
    else:
        conn.encrypted_credentials = None
    db.commit()
    db.refresh(conn)

    log = await run_lms_sync(db, conn, transient_username=username, transient_password=password)
    if log.status == "challenge_required":
        if created_new:
            db.delete(user)
            db.commit()
        raise HTTPException(status_code=403, detail=log.error_message or "MFA/CAPTCHA challenge required by AUT SSO.")
    if log.status == "error":
        if created_new:
            db.delete(user)
            db.commit()
        raise HTTPException(status_code=401, detail=log.error_message or "AUT login failed. Check username/password.")

    # Use display name from Moodle if available
    meta = conn.metadata_json or {}
    if meta.get("user_display_name") and user.full_name == username:
        user.full_name = f"{username} ({meta['user_display_name']})"
        db.commit()

    token = create_access_token(user.id, user.email)
    set_session_cookie(response, token)
    return {
        "user": _user_out(user).model_dump(),
        "access_token": token,
        "sync": {
            "status": log.status,
            "courses_found": log.courses_found,
            "assignments_added": log.assignments_added,
            "assignments_updated": log.assignments_updated,
        },
    }


@router.post("/demo")
async def demo_login(response: Response, db: Session = Depends(get_db)):
    """One-click entry into the realistic AUT CE Semester Sandbox."""
    user = await get_or_create_demo_user(db)
    token = create_access_token(user.id, user.email)
    set_session_cookie(response, token)
    return {**_user_out(user).model_dump(), "access_token": token}


@router.post("/logout")
def logout(response: Response):
    clear_session_cookie(response)
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user)):
    return _user_out(user)


@router.patch("/me", response_model=UserOut)
def update_me(payload: UserUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.timezone is not None:
        user.timezone = payload.timezone
    if payload.theme in ("dark", "light"):
        user.theme = payload.theme
    db.commit()
    db.refresh(user)
    return _user_out(user)
