"""Pydantic validation schemas for candidate registration and track selection."""

from datetime import datetime, timezone
import re
from typing import Literal
import unicodedata

from pydantic import BaseModel, Field, field_validator

from app.config import get_settings
from app.tracks import get_allowed_tracks_dict, is_valid_track

ALLOWED_TRACKS: dict[str, dict[str, str]] = get_allowed_tracks_dict()

EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
CGPA_OR_PCT_PATTERN = re.compile(r"^(\d+(?:\.\d+)?)\s*(%|cgpa|percentage)?$", re.IGNORECASE)


def _norm_text(value: str) -> str:
    """Normalize Unicode (NFKC) and collapse surrounding/repeated spaces."""
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value)).strip()


def graduation_year_bounds() -> tuple[int, int]:
    """Return configurable (min_year, max_year) graduation year bounds."""
    settings = get_settings()
    cur_year = datetime.now(timezone.utc).year
    return cur_year + settings.grad_year_min_offset, cur_year + settings.grad_year_max_offset


class CandidateRegisterInput(BaseModel):
    """Validates candidate registration form fields strictly on the server."""

    full_name: str = Field(..., min_length=2, max_length=60)
    email: str = Field(..., max_length=254)
    phone: str = Field(..., min_length=10, max_length=16)
    college: str = Field(..., min_length=2, max_length=100)
    degree: str = Field(..., min_length=2, max_length=100)
    graduation_year: int
    cgpa_or_percentage: str = Field(..., min_length=1, max_length=30)
    consent_given: bool

    @field_validator("full_name", mode="before")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        cleaned = _norm_text(value)
        if not (2 <= len(cleaned) <= 60):
            raise ValueError("Full name must be between 2 and 60 characters.")
        if any(ch.isdigit() for ch in cleaned):
            raise ValueError("Full name cannot contain digits.")
        allowed_punct = {" ", "-", "'", "."}
        if not all(ch.isalpha() or ch in allowed_punct for ch in cleaned):
            raise ValueError("Full name may only contain letters, spaces, hyphens, apostrophes, and dots.")
        if sum(1 for ch in cleaned if ch.isalpha()) < 2:
            raise ValueError("Full name must include at least 2 letters.")
        return cleaned

    @field_validator("email", mode="before")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = _norm_text(value).lower()
        if not cleaned or len(cleaned) > 254:
            raise ValueError("Enter a valid email address (at most 254 characters).")
        if cleaned.count("@") != 1 or ".." in cleaned or not EMAIL_PATTERN.match(cleaned):
            raise ValueError("Enter a valid email address.")
        return cleaned

    @field_validator("phone", mode="before")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        settings = get_settings()
        cleaned = _norm_text(value)
        prefix = settings.phone_country_prefix
        body = cleaned
        has_prefix = False
        if prefix and cleaned.startswith(prefix):
            has_prefix = True
            body = cleaned[len(prefix):].strip()
        if not body.isdigit() or len(body) != settings.phone_digits_length:
            raise ValueError(
                f"Enter a valid {settings.phone_digits_length}-digit phone number (optional {prefix} prefix, digits only)."
            )
        if body[0] not in settings.phone_start_digits:
            raise ValueError(f"Phone number must start with {', '.join(settings.phone_start_digits)}.")
        return f"{prefix}{body}" if has_prefix else body

    @field_validator("college", mode="before")
    @classmethod
    def validate_college(cls, value: str) -> str:
        cleaned = _norm_text(value)
        if not (2 <= len(cleaned) <= 100):
            raise ValueError("College or university must be between 2 and 100 characters.")
        if any(ch.isdigit() for ch in cleaned):
            raise ValueError("College or university cannot contain digits.")
        allowed_punct = set(" ., &'()-/")
        if not all(ch.isalpha() or ch in allowed_punct for ch in cleaned):
            raise ValueError("College contains unsupported characters.")
        if sum(1 for ch in cleaned if ch.isalpha()) < 2:
            raise ValueError("College or university must include at least 2 letters.")
        return cleaned

    @field_validator("degree", mode="before")
    @classmethod
    def validate_degree(cls, value: str) -> str:
        cleaned = _norm_text(value)
        if not (2 <= len(cleaned) <= 100):
            raise ValueError("Degree must be between 2 and 100 characters.")
        if any(ch.isdigit() for ch in cleaned):
            raise ValueError("Degree cannot contain digits.")
        allowed_punct = set(" .-()/ ")
        if not all(ch.isalpha() or ch in allowed_punct for ch in cleaned):
            raise ValueError("Degree may only contain letters, spaces, dots, hyphens, slashes, and parentheses.")
        if sum(1 for ch in cleaned if ch.isalpha()) < 2:
            raise ValueError("Degree must include at least 2 letters.")
        return cleaned

    @field_validator("graduation_year", mode="before")
    @classmethod
    def validate_graduation_year(cls, value: object) -> int:
        raw = _norm_text(str(value)) if value is not None else ""
        if not re.fullmatch(r"\d{4}", raw):
            raise ValueError("Graduation year must be exactly 4 digits.")
        year = int(raw)
        min_y, max_y = graduation_year_bounds()
        if not (min_y <= year <= max_y):
            raise ValueError(f"Graduation year must be between {min_y} and {max_y}.")
        return year

    @field_validator("cgpa_or_percentage", mode="before")
    @classmethod
    def validate_cgpa_or_percentage(cls, value: str) -> str:
        cleaned = _norm_text(value)
        m = CGPA_OR_PCT_PATTERN.match(cleaned)
        if not m:
            raise ValueError("Enter a valid CGPA (0-10) or percentage (0-100).")
        num = float(m.group(1))
        unit = (m.group(2) or "").lower()
        if unit == "cgpa":
            if not (0.0 <= num <= 10.0):
                raise ValueError("CGPA must be between 0 and 10.")
        else:
            if not (0.0 <= num <= 100.0):
                raise ValueError("Percentage must be between 0 and 100.")
        return cleaned

    @field_validator("consent_given")
    @classmethod
    def require_consent(cls, value: bool) -> bool:
        if not value:
            raise ValueError("You must consent to resume and data processing to continue.")
        return value


class TrackSelectionInput(BaseModel):
    """Validates the selected internship track against the central Track Registry."""

    track: str

    @field_validator("track")
    @classmethod
    def validate_track_key(cls, value: str) -> str:
        cleaned = (value or "").strip()
        if not is_valid_track(cleaned):
            raise ValueError(f"Unsupported track '{cleaned}'.")
        return cleaned
