"""Admin password hashing (bcrypt), signed session tokens, and default seeding."""

import hashlib
import hmac
import logging
import secrets
import time

import bcrypt
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.admin import AdminUser

logger = logging.getLogger(__name__)

ADMIN_COOKIE_NAME = "admin_session"


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(plain_password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_admin_session_token(username: str) -> str:
    """
    Create an HMAC-SHA256 signed session token containing username, expiry,
    and a unique random jti so every login rotates to a fresh token.
    """
    settings = get_settings()
    ttl_seconds = settings.admin_session_ttl_minutes * 60
    exp = int(time.time()) + ttl_seconds
    jti = secrets.token_hex(16)
    payload = f"{username}:{exp}:{jti}"
    sig = hmac.new(
        settings.secret_key.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{payload}:{sig}"


def verify_admin_session_token(token: str | None) -> str | None:
    """Validate token signature and expiry; return username if valid else None."""
    if not token:
        return None
    parts = token.split(":")
    if len(parts) != 4:
        return None
    username, exp_str, jti, sig = parts
    try:
        exp = int(exp_str)
    except ValueError:
        return None
    if time.time() > exp:
        return None

    settings = get_settings()
    payload = f"{username}:{exp_str}:{jti}"
    expected_sig = hmac.new(
        settings.secret_key.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return None
    return username


def seed_default_admin(db: Session) -> None:
    """Create the initial admin account from .env if no admin users exist."""
    if db.query(AdminUser).count() > 0:
        return
    settings = get_settings()
    admin = AdminUser(
        username=settings.admin_username,
        password_hash=hash_password(settings.admin_password),
    )
    db.add(admin)
    db.commit()
    logger.info("Seeded default admin user '%s'.", settings.admin_username)
