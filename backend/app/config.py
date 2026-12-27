from __future__ import annotations

import os
import secrets
import sys
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_data_dir(base_dir: Path) -> Path:
    env_dir = os.getenv("MERIDIAN_DATA_DIR")
    if env_dir and env_dir.strip():
        p = Path(env_dir.strip()).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        return p
    if getattr(sys, "frozen", False):
        if sys.platform == "win32":
            root = Path(os.getenv("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
            p = root / "Meridian" / "data"
        elif sys.platform == "darwin":
            p = Path.home() / "Library" / "Application Support" / "Meridian" / "data"
        else:
            root = Path(os.getenv("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
            p = root / "meridian" / "data"
        p.mkdir(parents=True, exist_ok=True)
        return p
    p = base_dir / "data"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _default_frontend_dist_dir(project_root: Path) -> Path:
    env_dir = os.getenv("MERIDIAN_FRONTEND_DIST_DIR")
    if env_dir and env_dir.strip():
        return Path(env_dir.strip()).expanduser()
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "frontend" / "dist"
        if bundled.exists():
            return bundled
    if getattr(sys, "frozen", False):
        sibling = Path(sys.executable).resolve().parent / "frontend" / "dist"
        if sibling.exists():
            return sibling
    return project_root / "frontend" / "dist"


BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent
DATA_DIR = _default_data_dir(BASE_DIR)


def _load_or_create_secret(env_name: str, filename: str, generator) -> str:
    env_val = os.getenv(env_name)
    if env_val and env_val.strip():
        return env_val.strip()
    key_path = DATA_DIR / filename
    if key_path.exists():
        val = key_path.read_text(encoding="utf-8").strip()
        if val:
            return val
    val = generator()
    key_path.write_text(val, encoding="utf-8")
    try:
        os.chmod(key_path, 0o600)
    except OSError:
        pass
    return val


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MERIDIAN_", env_file=".env", extra="ignore")

    app_name: str = "Meridian Academic OS"
    app_version: str = "2.2.0"
    environment: str = "development"
    debug: bool = False

    # Database: SQLite WAL by default; swap to postgresql+psycopg://... in production.
    database_url: str = f"sqlite:///{(DATA_DIR / 'meridian.db').as_posix()}"

    # Security
    jwt_secret: str = ""
    vault_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_hours: int = 24 * 7
    cookie_name: str = "meridian_session"
    cookie_secure: bool = False

    # CORS (allow LAN mobile APK requests cleanly via regex)
    cors_origins: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
        "http://localhost",
        "https://localhost",
        "capacitor://localhost",
    ]

    # LMS defaults
    aut_lms_base_url: str = "https://courses.aut.ac.ir"
    aut_cas_url: str = "https://accounts.aut.ac.ir/cas/login"
    lms_http_timeout_seconds: float = 60.0
    scheduler_enabled: bool = True

    # Optional external LLM defaults (can also be set per user in Settings)
    gemini_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    ollama_base_url: str = "http://127.0.0.1:11434"

    # Frontend static bundle path
    frontend_dist_dir: Path = _default_frontend_dist_dir(PROJECT_ROOT)


@lru_cache
def get_settings() -> Settings:
    from cryptography.fernet import Fernet

    s = Settings()
    if not s.jwt_secret:
        s.jwt_secret = _load_or_create_secret(
            "MERIDIAN_JWT_SECRET", ".meridian_jwt.key", lambda: secrets.token_urlsafe(48)
        )
    if not s.vault_key:
        s.vault_key = _load_or_create_secret(
            "MERIDIAN_VAULT_KEY", ".meridian_vault.key", lambda: Fernet.generate_key().decode("utf-8")
        )
    return s
