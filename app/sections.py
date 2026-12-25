"""Single source-of-truth Exam Sections Registry (P5)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class SectionSpec:
    """Declarative specification for one exam section or post-exam stage."""

    key: str
    label: str
    url: str
    kind: str  # "timed_mcq" | "timed_written" | "timed_coding" | "takehome"
    weight_key: str | None
    default_weight: float
    in_weighted_total: bool
    default_count: int
    default_minutes_per_question: float
    order: int
    min_count: int = 1
    max_count: int = 20
    invite_only: bool = False


_SECTION_REGISTRY: dict[str, SectionSpec] = {}


def register_section(spec: SectionSpec) -> SectionSpec:
    """Register or replace a SectionSpec in the central registry."""
    _SECTION_REGISTRY[spec.key] = spec
    return spec


def unregister_section(key: str) -> None:
    """Remove a SectionSpec (used by contract tests)."""
    _SECTION_REGISTRY.pop(key, None)


def list_sections() -> list[SectionSpec]:
    """Return all registered sections sorted by `order`."""
    return sorted(_SECTION_REGISTRY.values(), key=lambda s: (s.order, s.key))


def get_section(key: str) -> SectionSpec:
    """Return SectionSpec for `key` or raise ValueError."""
    if key not in _SECTION_REGISTRY:
        raise ValueError(f"Unknown section '{key}'")
    return _SECTION_REGISTRY[key]


def is_valid_section(key: str) -> bool:
    """Return True if `key` is a registered section."""
    return key in _SECTION_REGISTRY


def get_valid_section_keys() -> set[str]:
    """Return set of all registered section keys."""
    return set(_SECTION_REGISTRY.keys())


def get_section_url_map() -> dict[str, str]:
    """Return mapping {section_key: route_url}."""
    return {s.key: s.url for s in list_sections()}


def get_default_section_weights() -> dict[str, float]:
    """Return default weights for sections included in weighted_total."""
    return {
        s.weight_key: float(s.default_weight)
        for s in list_sections()
        if not s.invite_only
        if s.in_weighted_total and s.weight_key
    }


def get_default_sections_list() -> list[dict[str, Any]]:
    """Return default per-track section list for exam_sections_config."""
    return [
        {
            "key": s.key,
            "label": s.label,
            "question_count": s.default_count,
            "minutes_per_question": s.default_minutes_per_question,
            "enabled": True,
        }
        for s in list_sections()
        if not s.invite_only
    ]


# --- Built-in 4 Sections ---

register_section(
    SectionSpec(
        key="aptitude",
        label="Aptitude",
        url="/exam/aptitude",
        kind="timed_mcq",
        weight_key="aptitude",
        default_weight=10.0,
        in_weighted_total=True,
        default_count=5,
        default_minutes_per_question=1.4,
        order=1,
        min_count=3,
        max_count=10,
    )
)

register_section(
    SectionSpec(
        key="theory",
        label="Theory",
        url="/exam/theory",
        kind="timed_written",
        weight_key="theory",
        default_weight=15.0,
        in_weighted_total=True,
        default_count=5,
        default_minutes_per_question=3.0,
        order=2,
        min_count=3,
        max_count=10,
    )
)

register_section(
    SectionSpec(
        key="technical_mcq",
        label="Technical MCQ",
        url="/exam/mcq",
        kind="timed_mcq",
        weight_key="technical_mcq",
        default_weight=35.0,
        in_weighted_total=True,
        default_count=12,
        default_minutes_per_question=1.25,
        order=3,
        min_count=5,
        max_count=30,
    )
)

register_section(
    SectionSpec(
        key="coding",
        label="Coding",
        url="/exam/coding",
        kind="timed_coding",
        weight_key="coding",
        default_weight=40.0,
        in_weighted_total=True,
        default_count=2,
        default_minutes_per_question=15.0,
        order=4,
        min_count=2,
        max_count=4,
    )
)

register_section(
    SectionSpec(
        key="practical",
        label="Practical",
        url="/practical",
        kind="takehome",
        weight_key=None,
        default_weight=0.0,
        in_weighted_total=False,
        default_count=1,
        default_minutes_per_question=0.0,
        order=5,
        min_count=1,
        max_count=1,
        invite_only=True,
    )
)
