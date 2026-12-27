from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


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
    app_version: str = "1.0.0"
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
    frontend_dist_dir: Path = PROJECT_ROOT / "frontend" / "dist"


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
