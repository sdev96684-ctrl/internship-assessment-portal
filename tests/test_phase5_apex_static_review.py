"""Phase 5 tests: Apex deterministic static review analyzer and 10-problem Salesforce Apex bank."""

from __future__ import annotations

import json
from pathlib import Path

from app.services.apex_static_review import analyze_apex_static

_APEX_BANK = Path(__file__).resolve().parent.parent / "data" / "salesforce" / "apex_coding.json"


def test_apex_static_review_detects_soql_and_dml_in_loops() -> None:
    bad_code = """
    trigger BadTrigger on Contact (after insert) {
      for (Contact c : Trigger.new) {
        List<Account> a = [SELECT Id FROM Account WHERE Id = :c.AccountId];
        update a;
      }
    }
    """
    res = analyze_apex_static(bad_code)
    assert res["mode"] == "static_review"
    assert res["provisional"] is True
    assert res["needs_hr_review"] is True
    by_key = {c["key"]: c for c in res["checks"]}
    assert not by_key["no_soql_in_loop"]["passed"]
    assert not by_key["no_dml_in_loop"]["passed"]
    assert res["score_percent"] < 50.0


def test_apex_static_review_ignores_comments_and_empty_scores_zero() -> None:
    empty = analyze_apex_static("")
    assert empty["score_percent"] == 0.0
    assert empty["provisional"] is True

    comment_only_soql = """
    public class CleanHandler {
      public static void run(List<Contact> rows) {
        if (rows == null) return;
        for (Contact c : rows) {
          // do NOT run [SELECT Id FROM Account] or update a; inside loops
          if (c.Email != null) {}
        }
      }
    }
    """
    res = analyze_apex_static(comment_only_soql)
    by_key = {c["key"]: c for c in res["checks"]}
    assert by_key["no_soql_in_loop"]["passed"]
    assert by_key["no_dml_in_loop"]["passed"]
    assert res["score_percent"] == 100.0


def test_all_10_apex_problems_pass_static_review_rubric() -> None:
    assert _APEX_BANK.exists()
    probs = json.loads(_APEX_BANK.read_text(encoding="utf-8"))
    assert len(probs) == 10
    for p in probs:
        assert p["track"] == "salesforce_developer"
        assert p["slot"] == "track_code"
        assert p["language"] == "apex"
        assert p["starter_code"] == ""
        assert "not executed" in p["statement"].lower()
        res = analyze_apex_static(p["reference_solution"], p["rubric"])
        assert res["score_percent"] == 100.0, f"Ref failed static review on {p['title']}: {res}"
        assert res["provisional"] is True
        assert res["needs_hr_review"] is True
