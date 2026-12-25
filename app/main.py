"""FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager
import threading

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.config import BASE_DIR, Settings, get_settings
from app.database import SessionLocal, init_db
from app.routers import admin_router, candidate_router, exam_router
from app.routers.practical import router as practical_router
from app.services.admin_auth import seed_default_admin
from app.services.aptitude_service import seed_aptitude_questions
from app.services.coding_service import seed_coding_bank
from app.services.practical_service import seed_practical_tasks
from app.services.theory_service import seed_theory_questions
from app.services.csrf import csrf_middleware
from app.services.llm_client import OllamaClient
from app.services.question_selector import seed_mcq_bank
from app.services.retention import start_retention_scheduler
from app.services.runtime_settings import seed_runtime_settings
from app.services.section_guard import SectionExpiredError, start_section_sweeper
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_scope_service import seed_track_scopes

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def validate_startup_secrets(settings: Settings | None = None) -> None:
    """Refuse to start in non-development environments with insecure default secrets."""
    cfg = settings or get_settings()
    if cfg.environment in ("development", "test"):
        return
    if cfg.secret_key == "change-me-in-production" or cfg.admin_password == "admin12345":
        raise RuntimeError(
            "Refusing to start in non-development environment with default SECRET_KEY or ADMIN_PASSWORD."
        )


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize database tables and required directories on startup."""
    settings = get_settings()
    validate_startup_secrets(settings)
    settings.resolved_upload_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    db = SessionLocal()
    try:
        seed_default_admin(db)
        seed_runtime_settings(db)
        seed_skill_taxonomy(db)
        seed_track_scopes(db)
        seed_mcq_bank(db)
        seed_aptitude_questions(db)
        seed_theory_questions(db)
        seed_coding_bank(db)
        seed_practical_tasks(db)
    finally:
        db.close()
    start_retention_scheduler()
    start_section_sweeper()
    if settings.environment not in ("production", "test"):
        try:
            from pathlib import Path
            from scripts.platform_audit import run_audit

            db_url = settings.database_url
            db_file = Path(db_url[len("sqlite:///"):]) if db_url.lower().startswith("sqlite:///") else (BASE_DIR / "portal.db")
            audit_findings, _ = run_audit(db_file, BASE_DIR / "data" / "platform_audit_allowlist.json")
            if audit_findings:
                logger.warning("Platform audit reported %d finding(s) at startup.", len(audit_findings))
        except Exception as exc:
            logger.debug("Startup platform audit skipped: %s", exc)
    if settings.ollama_warmup_on_startup and settings.environment != "test":
        def _bg_warmup() -> None:
            OllamaClient().warmup()

        threading.Thread(target=_bg_warmup, daemon=True).start()
    logger.info("Application started in %s mode.", settings.environment)
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        lifespan=lifespan,
    )

    application.add_middleware(ProxyHeadersMiddleware, trusted_hosts="*")
    application.middleware("http")(csrf_middleware)

    @application.exception_handler(SectionExpiredError)
    async def section_expired_handler(request: Request, exc: SectionExpiredError):
        return JSONResponse(
            status_code=409,
            content={"code": exc.code, "detail": exc.detail, "next_url": exc.next_url},
        )

    @application.middleware("http")
    async def add_security_headers(request: Request, call_next):
        """Attach defensive HTTP security headers to all responses."""
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        return response

    application.mount(
        "/static",
        StaticFiles(directory=str(BASE_DIR / "app" / "static")),
        name="static",
    )

    application.include_router(candidate_router)
    application.include_router(exam_router)
    application.include_router(admin_router)
    application.include_router(practical_router)

    @application.get("/health")
    def health_check() -> dict[str, str]:
        """Lightweight health check endpoint."""
        return {"status": "ok"}

    from fastapi.responses import JSONResponse
    from starlette.exceptions import HTTPException as StarletteHTTPException

    from app.routers.admin import templates as shared_templates

    def _wants_admin_html(request) -> bool:
        path = request.url.path or ""
        accept = request.headers.get("accept", "")
        return path.startswith("/admin") and not path.startswith("/admin/api/") and "text/html" in accept

    @application.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request, exc: StarletteHTTPException):
        if exc.status_code in (403, 404, 500) and _wants_admin_html(request):
            titles = {403: "Access Denied", 404: "Page Not Found", 500: "Server Error"}
            return shared_templates.TemplateResponse(
                request=request,
                name="admin/error.html",
                context={
                    "settings": settings,
                    "status_code": exc.status_code,
                    "title": titles.get(exc.status_code, "Error"),
                    "message": str(exc.detail or "The requested admin page could not be loaded."),
                },
                status_code=exc.status_code,
            )
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request, exc: Exception):
        logger.exception("Unhandled error on %s", request.url.path)
        if _wants_admin_html(request):
            return shared_templates.TemplateResponse(
                request=request,
                name="admin/error.html",
                context={
                    "settings": settings,
                    "status_code": 500,
                    "title": "Server Error",
                    "message": "An unexpected server error occurred. Please try again or check the server logs.",
                },
                status_code=500,
            )
        return JSONResponse({"detail": "Internal Server Error"}, status_code=500)

    return application


app = create_app()
