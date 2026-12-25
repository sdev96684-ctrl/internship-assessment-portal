"""Skill taxonomy seeding, management, and untagged-item auditing."""

import logging
from typing import Any

from sqlalchemy.orm import Session

from app.models.coding import CodingProblem
from app.models.mcq import MCQQuestion
from app.models.skill import SkillTaxonomy
from app.models.theory import TheoryQuestion
from app.tracks import get_skill_tag_aliases, get_track, is_valid_track, list_tracks

logger = logging.getLogger(__name__)

DEFAULT_TAXONOMY: dict[str, list[tuple[str, str]]] = {
    t.key: t.taxonomy for t in list_tracks()
}


def canonicalize_skill_name(
    track: str,
    raw_skill: str,
    db: Session | None = None,
    *,
    strict: bool = False,
) -> str:
    """Normalize whitespace/case and map aliases to the canonical track taxonomy skill name."""
    cleaned = " ".join(str(raw_skill or "").split())
    if not cleaned:
        if strict:
            raise ValueError(f"Empty skill tag for track '{track}'.")
        return ""
    if track == "aptitude" or cleaned.lower() == "aptitude":
        return "Aptitude" if cleaned.lower() == "aptitude" else cleaned

    canonical_list: list[str] = []
    if db is not None:
        canonical_list = [
            r.skill_name
            for r in db.query(SkillTaxonomy)
            .filter(SkillTaxonomy.track == track, SkillTaxonomy.is_active.is_(True))
            .all()
        ]
    if not canonical_list and is_valid_track(track):
        canonical_list = [sk for sk, _ in get_track(track).taxonomy]

    by_lower = {" ".join(sk.split()).lower(): sk for sk in canonical_list}
    low = cleaned.lower()
    if low in by_lower:
        return by_lower[low]

    alias_map = get_skill_tag_aliases(track)
    if low in alias_map:
        target = alias_map[low]
        return by_lower.get(target.lower(), target)

    if strict:
        raise ValueError(f"Unknown skill tag '{raw_skill}' for track '{track}'.")
    return cleaned


def get_track_assessed_skills(db: Session, track: str) -> set[str]:
    """Derive canonical taxonomy skills actually assessed by active questions/problems in `track`."""
    assessed: set[str] = set()
    mcq_rows = (
        db.query(MCQQuestion.primary_skill, MCQQuestion.secondary_skill)
        .filter(
            MCQQuestion.track == track,
            MCQQuestion.is_active.is_(True),
            MCQQuestion.section_type == "technical_mcq",
        )
        .all()
    )
    for p_sk, s_sk in mcq_rows:
        if p_sk:
            assessed.add(canonicalize_skill_name(track, p_sk, db=db))
        if s_sk:
            assessed.add(canonicalize_skill_name(track, s_sk, db=db))

    th_rows = (
        db.query(TheoryQuestion.skill)
        .filter(TheoryQuestion.track == track, TheoryQuestion.is_active.is_(True))
        .all()
    )
    for (sk,) in th_rows:
        if sk:
            assessed.add(canonicalize_skill_name(track, sk, db=db))

    cp_rows = (
        db.query(CodingProblem.primary_skill, CodingProblem.secondary_skill)
        .filter(CodingProblem.track == track, CodingProblem.is_active.is_(True))
        .all()
    )
    for p_sk, s_sk in cp_rows:
        if p_sk:
            assessed.add(canonicalize_skill_name(track, p_sk, db=db))
        if s_sk:
            assessed.add(canonicalize_skill_name(track, s_sk, db=db))
    return assessed


def seed_skill_taxonomy(db: Session) -> int:
    """Seed default skill taxonomy per track and add any new default skills if missing."""
    existing_pairs = {
        (r.track, r.skill_name)
        for r in db.query(SkillTaxonomy.track, SkillTaxonomy.skill_name).all()
    }
    inserted = 0
    for spec in list_tracks():
        for skill_name, desc in spec.taxonomy:
            if (spec.key, skill_name) in existing_pairs:
                continue
            db.add(
                SkillTaxonomy(
                    track=spec.key,
                    skill_name=skill_name,
                    description=desc,
                    is_core=True,
                    is_active=True,
                )
            )
            inserted += 1

    if inserted:
        db.commit()
        logger.info("Seeded %d skill taxonomy entries across 3 tracks.", inserted)
    return inserted


def get_active_skills_by_track(db: Session) -> dict[str, set[str]]:
    """Return mapping of track -> set of active skill_name strings."""
    rows = db.query(SkillTaxonomy).filter(SkillTaxonomy.is_active.is_(True)).all()
    mapping: dict[str, set[str]] = {}
    for row in rows:
        mapping.setdefault(row.track, set()).add(row.skill_name)
    return mapping


def find_untagged_items(db: Session) -> dict[str, list[dict[str, Any]]]:
    """
    Audit all active MCQs and coding problems for missing or invalid skill tags
    or out-of-range difficulty_level (must be 1..5).
    """
    skills_by_track = get_active_skills_by_track(db)

    untagged_mcqs: list[dict[str, Any]] = []
    for q in db.query(MCQQuestion).filter(MCQQuestion.is_active.is_(True)).all():
        valid_skills = skills_by_track.get(q.track, set())
        reasons: list[str] = []
        if not q.primary_skill:
            reasons.append("Missing primary_skill")
        elif valid_skills and q.primary_skill not in valid_skills and q.source_type == "bank":
            reasons.append(f"Skill '{q.primary_skill}' not in {q.track} taxonomy")
        if q.difficulty_level < 1 or q.difficulty_level > 5:
            reasons.append(f"Invalid difficulty_level={q.difficulty_level}")
        if reasons:
            untagged_mcqs.append({"id": q.id, "track": q.track, "topic": q.topic, "reasons": reasons})

    untagged_coding: list[dict[str, Any]] = []
    for p in db.query(CodingProblem).filter(CodingProblem.is_active.is_(True)).all():
        valid_skills = skills_by_track.get(p.track, set())
        reasons = []
        if not p.primary_skill:
            reasons.append("Missing primary_skill")
        elif valid_skills and p.primary_skill not in valid_skills:
            reasons.append(f"Skill '{p.primary_skill}' not in {p.track} taxonomy")
        if p.difficulty_level < 1 or p.difficulty_level > 5:
            reasons.append(f"Invalid difficulty_level={p.difficulty_level}")
        if reasons:
            untagged_coding.append({"id": p.id, "track": p.track, "title": p.title, "reasons": reasons})

    return {"mcqs": untagged_mcqs, "coding": untagged_coding}
