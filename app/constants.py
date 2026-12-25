"""True application constants (enums, status names, HTTP status codes)."""

from enum import IntEnum


class HttpStatus(IntEnum):
    """Standard HTTP status codes used across routers and middleware."""

    OK = 200
    SEE_OTHER = 303
    BAD_REQUEST = 400
    UNAUTHORIZED = 401
    FORBIDDEN = 403
    NOT_FOUND = 404
    CONFLICT = 409
    PAYLOAD_TOO_LARGE = 413
    TOO_MANY_REQUESTS = 429


from app.tracks import get_valid_track_keys

VALID_TRACKS: tuple[str, ...] = get_valid_track_keys()

EXAM_MODES: tuple[str, ...] = ("multistage_adaptive", "fixed_all_visible", "fully_adaptive")
MCQ_COUNT_MODES: tuple[str, ...] = ("fixed", "random")

REVIEW_STATUSES: tuple[str, ...] = ("pending", "approved", "rejected", "retired")
ADMIN_DECISION_STATUSES: tuple[str, ...] = ("PENDING", "SHORTLISTED", "REJECTED", "HOLD")
