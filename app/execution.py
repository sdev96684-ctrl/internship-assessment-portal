"""Execution capability registry for coding problem types (P4)."""

from __future__ import annotations

import logging
from typing import Any

from app.tracks import get_track

logger = logging.getLogger(__name__)


class UnsupportedProblemTypeError(ValueError):
    """Raised when a problem_type is not supported by the sandbox or track capabilities."""


SUPPORTED_PROBLEM_TYPES: dict[str, dict[str, Any]] = {
    "python": {
        "label": "Python 3",
        "sandbox_mode": "python",
        "executable": True,
    },
    "sql": {
        "label": "SQLite SQL",
        "sandbox_mode": "sql",
        "executable": True,
    },
    "csharp": {
        "label": "C# (.NET 8)",
        "sandbox_mode": "csharp",
        "executable": True,
    },
    "apex": {
        "label": "Apex (Static Review)",
        "sandbox_mode": "static_review",
        "executable": False,
    },
}


def is_supported_problem_type(problem_type: str | None) -> bool:
    """Return True if `problem_type` has a registered sandbox runner."""
    return bool(problem_type and problem_type.strip().lower() in SUPPORTED_PROBLEM_TYPES)


def validate_problem_type_for_track(problem_type: str | None, track: str | None = None) -> str:
    """Validate that `problem_type` is supported by the sandbox and allowed for `track`."""
    pt = (problem_type or "").strip().lower()
    if pt not in SUPPORTED_PROBLEM_TYPES:
        logger.error("Unsupported problem_type '%s' (supported=%s)", pt, sorted(SUPPORTED_PROBLEM_TYPES.keys()))
        raise UnsupportedProblemTypeError(
            f"Unsupported problem_type '{problem_type}'. Supported types: {', '.join(sorted(SUPPORTED_PROBLEM_TYPES.keys()))}."
        )
    if track:
        spec = get_track(track)
        if pt not in spec.coding_capabilities:
            logger.error("Problem type '%s' is not enabled for track '%s' (allowed=%s)", pt, track, spec.coding_capabilities)
            raise UnsupportedProblemTypeError(
                f"Problem type '{pt}' is not allowed for track '{track}' (allowed: {', '.join(spec.coding_capabilities)})."
            )
    return pt


def get_execution_mode(problem_type: str | None) -> str:
    """Return sandbox execution mode for `problem_type` or raise UnsupportedProblemTypeError (never defaults to python)."""
    pt = (problem_type or "").strip().lower()
    if pt not in SUPPORTED_PROBLEM_TYPES:
        logger.error("Refusing to execute unknown problem_type '%s' as Python.", problem_type)
        raise UnsupportedProblemTypeError(f"Unsupported execution type '{problem_type}'.")
    return str(SUPPORTED_PROBLEM_TYPES[pt]["sandbox_mode"])
