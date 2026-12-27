from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import academic, auth, intelligence, lms, planning
from app.config import get_settings
from app.database import SessionLocal, init_db
from app.lms.sync_service import run_lms_sync
from app.models.entities import LMSConnection, User
from app.notifications.service import evaluate_smart_notifications

logger = logging.getLogger("meridian")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

scheduler = AsyncIOScheduler()


async def _background_maintenance():
    """Periodic LMS sync & smart notification evaluation."""
    db = SessionLocal()
    try:
        users = db.query(User).filter(User.is_active == True).all()
        for u in users:
            evaluate_smart_notifications(db, u)
        conns = (
            db.query(LMSConnection)
            .filter(LMSConnection.auto_sync_enabled == True, LMSConnection.status == "connected")
            .all()
        )
        for c in conns:
            if c.provider_id == "aut_sandbox":
                continue
            await run_lms_sync(db, c)
    except Exception as exc:
        logger.warning("Background sync error: %s", exc)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    init_db()
    if settings.scheduler_enabled:
        scheduler.add_job(_background_maintenance, "interval", minutes=60, id="lms_maintenance", replace_existing=True)
        scheduler.start()
    yield
    if scheduler.running:
        scheduler.shutdown(wait=False)


settings = get_settings()
app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="AI-Powered Academic Assignment & Planning Platform integrated with courses.aut.ac.ir",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=r"^(http|https|capacitor)://(localhost|127\.0\.0\.1|192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+)(:\d+)?$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    return response


@app.get("/api/v1/health")
def health():
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "lms_target": settings.aut_lms_base_url,
    }


# Register API routers
app.include_router(auth.router, prefix="/api/v1")
app.include_router(lms.router, prefix="/api/v1")
app.include_router(academic.router, prefix="/api/v1")
app.include_router(planning.router, prefix="/api/v1")
app.include_router(intelligence.router, prefix="/api/v1")


# Serve built React SPA when present
dist_dir = settings.frontend_dist_dir
if dist_dir.exists() and (dist_dir / "index.html").exists():
    assets_dir = dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/"):
            return JSONResponse({"detail": "API endpoint not found"}, status_code=404)
        candidate = (dist_dir / full_path).resolve()
        if candidate.is_file() and str(candidate).startswith(str(dist_dir.resolve())):
            resp = FileResponse(candidate)
            if candidate.name == "index.html":
                resp.headers["Cache-Control"] = "no-store, max-age=0"
            return resp
        return FileResponse(dist_dir / "index.html", headers={"Cache-Control": "no-store, max-age=0"})
