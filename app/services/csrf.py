"""HMAC-signed double-submit CSRF protection for HTML forms and JSON APIs."""

import hashlib
import hmac
import re
import secrets
from urllib.parse import parse_qs

from fastapi import Request
from fastapi.responses import JSONResponse

from app.config import get_settings

CSRF_COOKIE_NAME = "csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}


def _sign_nonce(nonce: str) -> str:
    """Sign a random nonce with the application SECRET_KEY."""
    settings = get_settings()
    return hmac.new(
        settings.secret_key.encode("utf-8"),
        nonce.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def generate_csrf_token() -> str:
    """Generate a fresh signed CSRF token in '<nonce>:<sig>' format."""
    nonce = secrets.token_urlsafe(24)
    return f"{nonce}:{_sign_nonce(nonce)}"


def verify_csrf_token(token: str | None) -> bool:
    """Return True if `token` has a valid format and HMAC signature."""
    if not token or ":" not in token:
        return False
    nonce, sig = token.split(":", 1)
    if not nonce or not sig:
        return False
    return hmac.compare_digest(sig, _sign_nonce(nonce))


def _extract_csrf_from_body(body: bytes, content_type: str) -> str | None:
    """Extract csrf_token from urlencoded or multipart form bytes without consuming Starlette's stream."""
    if "application/x-www-form-urlencoded" in content_type:
        parsed = parse_qs(body.decode("utf-8", errors="ignore"), keep_blank_values=True)
        vals = parsed.get("csrf_token")
        return vals[0] if vals else None
    if "multipart/form-data" in content_type:
        match = re.search(
            rb'name="csrf_token"\r?\n\r?\n([^\r\n]+)',
            body,
        )
        if match:
            return match.group(1).decode("utf-8", errors="ignore").strip()
    return None


def _csrf_error_response(request: Request, settings, detail: str):
    path = request.url.path or ""
    accept = request.headers.get("accept", "")
    if path.startswith("/admin") and not path.startswith("/admin/api/") and "text/html" in accept:
        from app.routers.admin import templates as admin_templates

        return admin_templates.TemplateResponse(
            request=request,
            name="admin/error.html",
            context={
                "settings": settings,
                "status_code": 403,
                "title": "Access Denied",
                "message": detail,
            },
            status_code=403,
        )
    return JSONResponse(status_code=403, content={"detail": detail})


async def csrf_middleware(request: Request, call_next):
    """
    Ensure every response has a valid signed csrf_token cookie and validate
    X-CSRF-Token / form csrf_token on all state-changing requests.
    """
    settings = get_settings()
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    has_valid_cookie = verify_csrf_token(cookie_token)
    active_token = cookie_token if has_valid_cookie else generate_csrf_token()
    request.state.csrf_token = active_token

    if settings.csrf_enabled and request.method not in SAFE_METHODS:
        if not has_valid_cookie:
            return _csrf_error_response(request, settings, "Missing or invalid CSRF cookie.")

        submitted_token = request.headers.get(CSRF_HEADER_NAME)
        if not submitted_token:
            content_type = request.headers.get("content-type", "").lower()
            if "application/x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
                body = await request.body()
                # Replay body so downstream FastAPI Form(...) / UploadFile parameters still read it intact.
                async def receive_replay():
                    return {"type": "http.request", "body": body, "more_body": False}

                request._receive = receive_replay
                submitted_token = _extract_csrf_from_body(body, content_type)

        if (
            not submitted_token
            or not verify_csrf_token(submitted_token)
            or not hmac.compare_digest(submitted_token, cookie_token or "")
        ):
            return _csrf_error_response(request, settings, "CSRF token validation failed.")

    response = await call_next(request)
    if not has_valid_cookie:
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=active_token,
            httponly=False,  # Readable by same-origin JS for X-CSRF-Token header
            samesite="lax",
            secure=settings.cookie_secure,
            max_age=60 * 60 * 8,
        )
    return response
