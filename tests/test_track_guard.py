"""Unit tests for Phase 3 Track Guard service."""

from types import SimpleNamespace

from app.database import SessionLocal, init_db
from app.services.llm_client import OllamaError
from app.services.skill_service import seed_skill_taxonomy
from app.services.track_guard import (
    check_coding_rules_and_keywords,
    check_mcq_guard,
    check_mcq_rules_and_keywords,
    validate_coding_exam_assembly,
    validate_mcq_exam_assembly,
)
from app.services.track_scope_service import seed_track_scopes


def _setup_db():
    init_db()
    db = SessionLocal()
    seed_skill_taxonomy(db)
    seed_track_scopes(db)
    return db


def test_python_mcq_rejects_pandas_and_trick_options_but_allows_var_names():
    db = _setup_db()
    try:
        bad_lib = check_mcq_rules_and_keywords(
            db,
            track="python",
            topic="data_structures",
            primary_skill="Data Structures",
            question_text="Which pandas method drops missing rows?",
            options=["dropna()", "fillna()", "isna()", "merge()"],
            correct_index=0,
            difficulty_level=2,
        )
        assert not bad_lib.passed
        assert any("pandas" in r.lower() for r in bad_lib.reasons)

        trick_opt = check_mcq_rules_and_keywords(
            db,
            track="python",
            topic="core_syntax",
            primary_skill="Python",
            question_text="Which of these is mutable?",
            options=["list", "dict", "set", "All of the above"],
            correct_index=3,
            difficulty_level=1,
        )
        assert not trick_opt.passed
        assert any("trick option" in r.lower() for r in trick_opt.reasons)

        valid_vars = check_mcq_rules_and_keywords(
            db,
            track="python",
            topic="mutability",
            primary_skill="Python",
            question_text="If a = [1, 2] and b = a, what happens after b.append(3)?",
            options=[
                "Both a and b become [1, 2, 3]",
                "Only b becomes [1, 2, 3]",
                "Only a becomes [1, 2, 3]",
                "Raises TypeError",
            ],
            correct_index=0,
            difficulty_level=2,
        )
        assert valid_vars.passed, valid_vars.reasons
    finally:
        db.close()


def test_data_analyst_and_ai_ds_forbidden_topic_checks():
    db = _setup_db()
    try:
        da_ml = check_mcq_rules_and_keywords(
            db,
            track="data_analyst",
            topic="statistics_analyst",
            primary_skill="Statistics",
            question_text="How does backpropagation update neural network weights?",
            options=["Gradient descent", "Sorting", "Hashing", "Indexing"],
            correct_index=0,
            difficulty_level=3,
        )
        assert not da_ml.passed
        assert any("neural network" in r.lower() or "backpropagation" in r.lower() for r in da_ml.reasons)

        ai_flask = check_mcq_rules_and_keywords(
            db,
            track="ai_data_science",
            topic="python_data_science",
            primary_skill="Python",
            question_text="Which Flask decorator defines a URL route?",
            options=["@app.route", "@app.url", "@app.path", "@app.view"],
            correct_index=0,
            difficulty_level=2,
        )
        assert not ai_flask.passed
        assert any("flask" in r.lower() for r in ai_flask.reasons)
    finally:
        db.close()


def test_coding_guard_blocks_sql_in_python_and_starter_leak():
    db = _setup_db()
    try:
        py_sql = check_coding_rules_and_keywords(
            db,
            track="python",
            problem_type="sql",
            category="coding",
            concept_tag="sql_filtering",
            primary_skill="Python",
            title="Top Earners",
            statement="Write a SQL query",
            starter_code="SELECT name FROM employees;",
            difficulty_level=2,
            hidden_cases_count=5,
        )
        assert not py_sql.passed
        assert any("sql" in r.lower() for r in py_sql.reasons)
        assert any("leaks" in r.lower() for r in py_sql.reasons)
    finally:
        db.close()


def test_llm_track_classification_check_with_mock_client():
    db = _setup_db()

    class MockMatchLLM:
        def generate_json(self, prompt: str, system=None):
            return {"best_track": "python", "best_skill": "Data Structures", "reason": "Core Python dict"}

    class MockMismatchLLM:
        def generate_json(self, prompt: str, system=None):
            return {"best_track": "data_analyst", "best_skill": "SQL", "reason": "About SQL joins"}

    class MockOfflineLLM:
        def generate_json(self, prompt: str, system=None):
            raise OllamaError("offline")

    try:
        ok = check_mcq_guard(
            db,
            track="python",
            topic="data_structures",
            primary_skill="Data Structures",
            question_text="What is average lookup time in a Python dict?",
            options=["O(1)", "O(n)", "O(log n)", "O(n^2)"],
            correct_index=0,
            use_llm=True,
            llm_client=MockMatchLLM(),
        )
        assert ok.passed

        mismatch = check_mcq_guard(
            db,
            track="python",
            topic="data_structures",
            primary_skill="Data Structures",
            question_text="What is average lookup time in a Python dict?",
            options=["O(1)", "O(n)", "O(log n)", "O(n^2)"],
            correct_index=0,
            use_llm=True,
            llm_client=MockMismatchLLM(),
        )
        assert not mismatch.passed
        assert any("expected 'python'" in r for r in mismatch.reasons)

        offline = check_mcq_guard(
            db,
            track="python",
            topic="data_structures",
            primary_skill="Data Structures",
            question_text="What is average lookup time in a Python dict?",
            options=["O(1)", "O(n)", "O(log n)", "O(n^2)"],
            correct_index=0,
            use_llm=True,
            llm_client=MockOfflineLLM(),
        )
        assert not offline.passed
    finally:
        db.close()


def test_exam_assembly_checks_topic_cap_sql_cap_and_coding_mix():
    db = _setup_db()
    try:
        # 3 bank MCQs in the same topic should violate mcq_max_per_topic=2
        mcqs = [
            SimpleNamespace(
                id=i,
                track="python",
                topic="data_structures",
                primary_skill="Data Structures",
                question_text=f"Python dict question {i}?",
                options=["A", "B", "C", "D"],
                correct_index=0,
                difficulty_level=2,
                source_type="bank",
            )
            for i in range(1, 4)
        ]
        res = validate_mcq_exam_assembly(db, track="python", selected_mcqs=mcqs, check_topic_shares=False)
        assert not res.passed
        assert any("appears 3 times" in r for r in res.reasons)

        # AI & DS coding exam missing ml_ai problem should fail
        coding_bad = [
            SimpleNamespace(
                id=i,
                track="ai_data_science",
                problem_type="python",
                category="data_analysis",
                concept_tag=f"concept_{i}",
                primary_skill=s,
                title=f"Problem {i}",
                statement="Analyze numpy array",
                starter_code="def solve(): pass",
                reference_solution="return 1",
                difficulty_level=2,
                hidden_cases_json='[{"input":"1","output":"1"},{"input":"2","output":"2"},{"input":"3","output":"3"},{"input":"4","output":"4"},{"input":"5","output":"5"}]',
            )
            for i, s in enumerate(["Python", "Data Handling", "Statistics"], 1)
        ]
        c_res = validate_coding_exam_assembly(db, track="ai_data_science", selected_problems=coding_bad)
        assert not c_res.passed
        assert any("ml_ai" in r for r in c_res.reasons)
    finally:
        db.close()


def test_ai_ds_accepts_gen_ai_topics_and_still_rejects_excluded_topics():
    db = _setup_db()
    try:
        for topic, skill in [
            ("rag", "Gen AI and LLMs"),
            ("llm_invoke", "Gen AI and LLMs"),
            ("gen_ai", "Gen AI and LLMs"),
            ("image_generation", "Gen AI and LLMs"),
            ("computer_vision", "Computer Vision"),
            ("transformers", "Gen AI and LLMs"),
            ("prompt_engineering", "Gen AI and LLMs"),
        ]:
            res = check_mcq_rules_and_keywords(
                db,
                track="ai_data_science",
                topic=topic,
                primary_skill=skill,
                question_text=f"In {topic}, why do we evaluate retrieval or output quality?",
                options=["To reduce errors", "To delete weights", "To skip validation", "To disable tokens"],
                correct_index=0,
                difficulty_level=2,
            )
            assert res.passed, (topic, res.reasons)

        # Still excluded: GAN internals / MLOps / Python track unchanged
        gan_bad = check_mcq_rules_and_keywords(
            db,
            track="ai_data_science",
            topic="image_generation",
            primary_skill="Gen AI and LLMs",
            question_text="Explain GAN internals and discriminator gradient penalties.",
            options=["Option A", "Option B", "Option C", "Option D"],
            correct_index=0,
            difficulty_level=3,
        )
        assert not gan_bad.passed

        py_rejects_rag = check_mcq_rules_and_keywords(
            db,
            track="python",
            topic="rag",
            primary_skill="Python",
            question_text="What is chunk overlap in RAG?",
            options=["A", "B", "C", "D"],
            correct_index=0,
            difficulty_level=2,
        )
        assert not py_rejects_rag.passed
    finally:
        db.close()


def test_resume_context_mention_allowed_when_tested_topic_fits_track():
    """FastAPI/PostgreSQL context in a resume question testing Python async is accepted; pandas answer is rejected."""
    db = _setup_db()
    try:
        accepted = check_mcq_rules_and_keywords(
            db,
            track="python",
            topic="resume_project",
            primary_skill="Python",
            tested_skill="Python",
            tested_topic="control_flow_functions",
            question_text="In your FastAPI and PostgreSQL service, why use `async def` with `await` for external HTTP calls?",
            options=[
                "It yields control back to the event loop while waiting on I/O",
                "It compiles Python bytecode to C automatically",
                "It eliminates all race conditions across threads",
                "It forces synchronous blocking execution",
            ],
            correct_index=0,
            difficulty_level=2,
            explanation="await suspends the coroutine so other tasks can run.",
            source_type="resume",
        )
        assert accepted.passed, accepted.reasons

        rejected = check_mcq_rules_and_keywords(
            db,
            track="python",
            topic="resume_project",
            primary_skill="Python",
            tested_skill="Python",
            tested_topic="data_structures",
            question_text="In your ChurnPredictor pipeline, how do you fill missing values in a table?",
            options=[
                "Call pandas DataFrame.fillna() with the column median",
                "Use a Python dict comprehension",
                "Use a list comprehension with None checks",
                "Use a set union",
            ],
            correct_index=0,
            difficulty_level=2,
            explanation="pandas DataFrame.fillna fills missing values.",
            source_type="resume",
        )
        assert not rejected.passed
        assert any("pandas" in r.lower() for r in rejected.reasons)
    finally:
        db.close()
