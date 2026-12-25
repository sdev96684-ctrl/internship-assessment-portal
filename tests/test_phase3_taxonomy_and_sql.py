"""Tests for Phase 3: skill taxonomy, tagging audit, SQL problems, and candidate data isolation."""

import json

from app.database import SessionLocal
from app.models import CodingProblem, MCQQuestion
from app.services.sandbox import ExecutionResult, SandboxRunner
from app.services.skill_service import find_untagged_items
from tests.conftest import get_csrf_headers


def test_seeded_banks_have_zero_untagged_items():
    """Verify all 120 MCQs and 12 coding/SQL problems pass the untagged audit."""
    db = SessionLocal()
    try:
        untagged = find_untagged_items(db)
        assert untagged["mcqs"] == [], f"Untagged MCQs found: {untagged['mcqs']}"
        assert untagged["coding"] == [], f"Untagged coding problems found: {untagged['coding']}"
        assert db.query(CodingProblem).filter(CodingProblem.problem_type == "sql").count() >= 3
    finally:
        db.close()


def test_untagged_audit_flags_missing_skill_or_invalid_difficulty():
    """Verify find_untagged_items catches missing primary_skill and invalid difficulty_level."""
    db = SessionLocal()
    try:
        bad_q = MCQQuestion(
            track="python",
            topic="strings",
            difficulty="medium",
            primary_skill=None,
            difficulty_level=9,
            source_type="bank",
            question_text="Untagged test question for audit verification?",
            options_json=json.dumps(["A", "B", "C", "D"]),
            correct_index=0,
        )
        db.add(bad_q)
        db.commit()
        db.refresh(bad_q)

        untagged = find_untagged_items(db)
        ids = [item["id"] for item in untagged["mcqs"]]
        assert bad_q.id in ids
    finally:
        db.close()


def test_sql_sandbox_wrapper_runs_in_memory_sqlite_query():
    """Verify SandboxRunner.run_sql wraps setup_sql + sql_query for in-memory SQLite."""
    captured = {}

    class CapturingRunner(SandboxRunner):
        def run_python(self, code, stdin_data, time_limit_seconds=5, memory_limit_mb=256):
            captured["code"] = code
            captured["stdin"] = stdin_data
            # Execute the wrapper against in-memory sqlite3 locally just to validate the wrapper logic
            import io
            import contextlib
            buf = io.StringIO()
            old_stdin = __import__("sys").stdin
            __import__("sys").stdin = io.StringIO(stdin_data)
            try:
                with contextlib.redirect_stdout(buf):
                    exec(compile(code, "<sql_wrapper>", "exec"), {"__name__": "__main__"})
            finally:
                __import__("sys").stdin = old_stdin
            return ExecutionResult(stdout=buf.getvalue().strip(), stderr="", exit_code=0, status="OK")

    runner = CapturingRunner()
    res = runner.run_sql(
        sql_query="SELECT name, score FROM users ORDER BY score DESC;",
        setup_sql="CREATE TABLE users (name TEXT, score INT); INSERT INTO users VALUES ('A', 10), ('B', 20);",
    )
    assert res.status == "OK"
    assert res.stdout == "B,20\nA,10"


def test_admin_skills_page_adds_skill(client):
    """Verify admin can view /admin/skills and add a new skill to a track."""
    headers = get_csrf_headers(client)
    client.post(
        "/admin/login",
        data={"username": "admin", "password": "admin12345"},
        headers=headers,
    )

    r_get = client.get("/admin/skills")
    assert r_get.status_code == 200
    assert "All active MCQs and coding problems are properly tagged" in r_get.text

    r_add = client.post(
        "/admin/skills/add",
        data={"track": "python", "skill_name": "AsyncIO", "description": "Async programming"},
        headers=headers,
        follow_redirects=False,
    )
    assert r_add.status_code == 303
    assert "AsyncIO" in client.get("/admin/skills").text
