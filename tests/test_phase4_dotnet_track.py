"""Phase 4 tests: .NET Developer track registration, topic quotas, FACTS.md, content counts, and trap validation."""

from __future__ import annotations

import json
from pathlib import Path

from app.tracks import get_track, is_valid_track, validate_track_topic_quotas

_ROOT = Path(__file__).resolve().parent.parent


def test_dotnet_track_registered_and_quotas_valid() -> None:
    assert is_valid_track("dotnet_developer")
    spec = get_track("dotnet_developer")
    assert spec.title == ".NET Developer"
    assert spec.coding_capabilities == ("csharp", "sql")
    assert any(name == "SQL" for name, _ in spec.taxonomy)
    errors = validate_track_topic_quotas(spec, allowed_counts=(10, 12, 15), max_per_topic=2)
    assert errors == [], f"Topic quota errors: {errors}"
    assert "Example 1" in spec.good_examples and "Example 2" in spec.good_examples


def test_dotnet_facts_and_content_banks_valid() -> None:
    facts_path = _ROOT / "docs" / "dotnet" / "FACTS.md"
    assert facts_path.exists()
    facts_text = facts_path.read_text(encoding="utf-8")
    assert "inline where declared" in facts_text
    assert "InvalidCastException" in facts_text
    assert "private protected" in facts_text
    assert "protected internal" in facts_text

    mcqs = json.loads((_ROOT / "data" / "dotnet" / "mcq.json").read_text(encoding="utf-8"))
    assert len(mcqs) >= 66
    approved = [m for m in mcqs if m["review_status"] == "approved"]
    pending = [m for m in mcqs if m["review_status"] == "pending"]
    assert len(approved) == 40
    assert len(pending) == 26
    for m in mcqs:
        assert len(m["options"]) == 4 and len(set(m["options"])) == 4
        assert "value types always live on the stack" not in " ".join(m["options"]).lower()
        for o in m["options"]:
            assert "all of the above" not in o.lower()
            assert "none of the above" not in o.lower()
        if m["review_status"] == "approved":
            assert m["source_fact"] in facts_text, f"Unverified fact {m['source_fact']}"
        else:
            assert m["source_fact"].startswith("external:")

    theory = json.loads((_ROOT / "data" / "dotnet" / "theory.json").read_text(encoding="utf-8"))
    assert len(theory) >= 30
    for t in theory:
        assert 3 <= len(t["key_points"]) <= 5

    coding = json.loads((_ROOT / "data" / "dotnet" / "coding.json").read_text(encoding="utf-8"))
    assert len(coding) >= 12
    for c in coding:
        assert c["slot"] == "track_code"
        assert c["language"] == "csharp"
        assert c["starter_code"] == ""
        assert int(c["difficulty_level"]) in (4, 5)

    assert (_ROOT / "reports" / "dotnet_question_review.csv").exists()
    assert (_ROOT / "docker" / "Dockerfile.dotnet-sandbox").exists()
