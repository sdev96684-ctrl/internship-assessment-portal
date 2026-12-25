"""Single source-of-truth Track Registry (P1).

All track metadata, coding capabilities & selection rules, scope defaults,
taxonomy, topic aliases, resume skill hints, guidance, aptitude mix, and
section defaults live here. Unknown tracks raise ValueError and never fall
back silently to 'python'.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class TrackSpec:
    """Declarative specification for one assessment track."""

    key: str
    title: str
    subtitle: str
    description: str
    order: int
    coding_capabilities: tuple[str, ...]
    coding_rules: dict[str, Any]
    scope_defaults: dict[str, Any]
    taxonomy: list[tuple[str, str]]
    topic_aliases: dict[str, str]
    resume_hint_keywords: tuple[str, ...]
    skill_keyword_fallback: dict[str, str]
    resume_question_guidance: str
    aptitude_mix: dict[str, float]
    good_examples: str = ""
    section_defaults: list[dict[str, Any]] = field(default_factory=list)
    guard_summary: str = ""
    max_sql_mcqs: int = 0
    prefer_gen_ai_topics: tuple[str, ...] = ()
    resume_skill_aliases: dict[str, tuple[str, ...]] = field(default_factory=dict)
    skill_tag_aliases: dict[str, str] = field(default_factory=dict)


def _default_sections() -> list[dict[str, Any]]:
    from app.sections import get_default_sections_list

    return get_default_sections_list()


_REGISTRY: dict[str, TrackSpec] = {}


def register_track(spec: TrackSpec) -> TrackSpec:
    """Register or replace a TrackSpec in the central registry."""
    _REGISTRY[spec.key] = spec
    return spec


def unregister_track(key: str) -> None:
    """Remove a TrackSpec (used by contract tests for temporary tracks)."""
    _REGISTRY.pop(key, None)


def list_tracks() -> list[TrackSpec]:
    """Return all registered TrackSpecs sorted by `order`."""
    return sorted(_REGISTRY.values(), key=lambda t: (t.order, t.key))


def get_valid_track_keys() -> tuple[str, ...]:
    """Return ordered tuple of valid track keys."""
    return tuple(t.key for t in list_tracks())


def is_valid_track(key: str | None) -> bool:
    """Return True if `key` is a registered track."""
    return bool(key and key in _REGISTRY)


def get_track(key: str | None) -> TrackSpec:
    """Return TrackSpec for `key` or raise ValueError + log (never falls back to python)."""
    if not key or key not in _REGISTRY:
        logger.error("Unknown track requested: %r (valid=%s)", key, list(_REGISTRY.keys()))
        raise ValueError(f"Unknown track '{key}'. Must be one of: {', '.join(sorted(_REGISTRY.keys()))}")
    return _REGISTRY[key]


def get_allowed_tracks_dict() -> dict[str, dict[str, str]]:
    """Return UI card dict {key: {title, subtitle, description}} for /track page."""
    return {
        t.key: {"title": t.title, "subtitle": t.subtitle, "description": t.description}
        for t in list_tracks()
    }


def get_aptitude_mix_defaults() -> dict[str, dict[str, float]]:
    """Return per-track aptitude category mix defaults."""
    return {t.key: dict(t.aptitude_mix) for t in list_tracks()}


def get_exam_sections_defaults() -> dict[str, list[dict[str, Any]]]:
    """Return per-track exam_sections_config defaults."""
    return {t.key: [dict(s) for s in (t.section_defaults or _default_sections())] for t in list_tracks()}


# --- Built-in 3 Tracks ---

register_track(
    TrackSpec(
        key="python",
        title="Python Developer",
        subtitle="Backend logic, data structures, and clean scripting",
        description=(
            "Evaluates core Python fundamentals, string and collection manipulation, "
            "dictionary operations, and medium-level algorithmic problem solving."
        ),
        order=1,
        coding_capabilities=("python",),
        coding_rules={
            "total": 3,
            "required_categories": ["coding"],
            "allow_sql": False,
            "selection_groups": [],
        },
        scope_defaults={
            "track": "python",
            "display_name": "Python Developer",
            "allowed_topics": [
                "core_syntax",
                "data_structures",
                "control_flow_functions",
                "oop_basics",
                "error_handling_files",
                "stdlib_tools",
                "algorithms_complexity",
            ],
            "topic_shares": {
                "core_syntax": 0.15,
                "data_structures": 0.25,
                "control_flow_functions": 0.20,
                "oop_basics": 0.15,
                "error_handling_files": 0.10,
                "stdlib_tools": 0.05,
                "algorithms_complexity": 0.10,
            },
            "forbidden_topics": [
                "machine learning",
                "overfitting",
                "underfitting",
                "gradient descent",
                "neural network",
                "f1-score",
                "roc-auc",
                "confusion matrix",
                "sql query",
                "p-value",
                "hypothesis testing",
                "standard deviation",
                "web framework",
                "docker",
                "kubernetes",
                "cloud",
            ],
            "forbidden_libraries": [
                "pandas",
                "numpy",
                "scikit-learn",
                "sklearn",
                "sqlite3",
                "sqlalchemy",
                "django",
                "flask",
                "fastapi",
                "tensorflow",
                "pytorch",
                "matplotlib",
                "seaborn",
            ],
            "allowed_libraries": ["python_stdlib"],
            "coding_rules": {
                "total": 3,
                "required_categories": ["coding"],
                "allow_sql": False,
            },
        },
        taxonomy=[
            ("Python", "Core syntax, mutability, context managers, and standard library"),
            ("Data Structures", "Lists, dicts, sets, deques, and hashing"),
            ("Algorithms", "Sorting, searching, two-pointers, and complexity"),
            ("OOP and Functions", "Classes, decorators, scope, and clean abstractions"),
            ("SQL", "Relational queries, filtering, and aggregation"),
        ],
        topic_aliases={
            "syntax": "core_syntax",
            "data_types": "core_syntax",
            "mutability": "core_syntax",
            "boolean_logic": "core_syntax",
            "equality": "core_syntax",
            "type_hints": "core_syntax",
            "copying": "core_syntax",
            "strings": "data_structures",
            "lists": "data_structures",
            "dictionaries": "data_structures",
            "slicing": "data_structures",
            "comprehensions": "data_structures",
            "collections": "data_structures",
            "control_flow": "control_flow_functions",
            "functions": "control_flow_functions",
            "iterations": "control_flow_functions",
            "scope": "control_flow_functions",
            "oop": "oop_basics",
            "exceptions": "error_handling_files",
            "files": "error_handling_files",
            "context_managers": "error_handling_files",
            "modules": "stdlib_tools",
            "json": "stdlib_tools",
            "virtual_env": "stdlib_tools",
            "testing": "stdlib_tools",
            "git": "stdlib_tools",
            "algorithms": "algorithms_complexity",
            "complexity": "algorithms_complexity",
        },
        resume_hint_keywords=("python", "oop", "class", "api", "cli", "script", "algorithm", "dict", "list", "async", "pytest"),
        skill_keyword_fallback={
            "python": "Python",
            "django": "Python",
            "fastapi": "Python",
            "flask": "Python",
            "list": "Data Structures",
            "dict": "Data Structures",
            "set": "Data Structures",
            "tuple": "Data Structures",
            "oop": "OOP and Functions",
            "class": "OOP and Functions",
            "function": "OOP and Functions",
            "algorithm": "Algorithms",
            "search": "Algorithms",
            "sort": "Algorithms",
        },
        resume_question_guidance=(
            "Test core Python fundamentals (data structures, mutability, OOP, functions/decorators, "
            "async/concurrency, error handling, stdlib, complexity). You MAY mention the candidate's "
            "project/stack (e.g. FastAPI, LangChain, Redis) as context, as long as the question tests pure Python."
        ),
        good_examples=(
            "Good examples:\n"
            "- Context + core Python async: 'In your <Project> service, why use async def with await for HTTP calls?' -> 'Yields control to the event loop during I/O' (tested_topic=control_flow_functions, tested_skill=Python)\n"
            "- Context + file handling: 'In your <Project>, why use a with block for files?' -> 'Guarantees the file closes even on exceptions' (tested_topic=error_handling_files, tested_skill=Python)"
        ),
        aptitude_mix={
            "logical_reasoning": 0.40,
            "quantitative": 0.20,
            "series_patterns": 0.20,
            "verbal": 0.10,
            "data_interpretation": 0.10,
        },
        section_defaults=_default_sections(),
        guard_summary="core Python syntax, mutability, data structures, OOP, functions, error handling, stdlib, algorithms/complexity",
        skill_tag_aliases={
            "python": "Python",
            "oop": "OOP and Functions",
            "functions": "OOP and Functions",
            "data_structures": "Data Structures",
            "algorithms": "Algorithms",
        },
        max_sql_mcqs=0,
    )
)

register_track(
    TrackSpec(
        key="data_analyst",
        title="Data Analyst",
        subtitle="Data cleaning, aggregation, and exploratory analysis",
        description=(
            "Evaluates SQL-style thinking in pandas, CSV filtering, grouping, "
            "handling missing values, and interpreting summary metrics."
        ),
        order=2,
        coding_capabilities=("python", "sql"),
        coding_rules={
            "total": 3,
            "required_types": ["sql", "pandas", "analysis_or_cleaning"],
            "allow_sql": True,
            "selection_groups": ["sql", "pandas"],
        },
        scope_defaults={
            "track": "data_analyst",
            "display_name": "Data Analyst",
            "allowed_topics": [
                "sql",
                "pandas_analysis",
                "statistics_analyst",
                "data_cleaning",
                "excel_spreadsheets",
                "visualization_reporting",
                "business_thinking",
            ],
            "topic_shares": {
                "sql": 0.30,
                "pandas_analysis": 0.25,
                "statistics_analyst": 0.15,
                "data_cleaning": 0.10,
                "excel_spreadsheets": 0.05,
                "visualization_reporting": 0.10,
                "business_thinking": 0.05,
            },
            "forbidden_topics": [
                "machine learning",
                "neural network",
                "gradient descent",
                "hyperparameter tuning",
                "backpropagation",
                "deep learning",
                "mlops",
                "palindrome",
                "fibonacci",
                "prime number",
                "oop design",
                "inheritance",
                "polymorphism",
                "encapsulation",
                "web framework",
            ],
            "forbidden_libraries": [
                "scikit-learn",
                "sklearn",
                "tensorflow",
                "pytorch",
                "keras",
                "django",
                "flask",
                "fastapi",
            ],
            "allowed_libraries": ["python_stdlib", "pandas", "numpy", "sqlite_sql"],
            "coding_rules": {
                "total": 3,
                "required_types": ["sql", "pandas", "analysis_or_cleaning"],
                "allow_sql": True,
            },
        },
        taxonomy=[
            ("SQL", "Joins, grouping, HAVING, and aggregations"),
            ("Pandas and Data Cleaning", "Filtering, missing values, coercion, and string cleanup"),
            ("Aggregation and Joins", "GroupBy, merges, pivot tables, and window functions"),
            ("Statistics and Metrics", "Percentiles, IQR, correlation, and KPI ratios"),
            ("Data Visualization", "Chart selection and distribution inspection"),
        ],
        topic_aliases={
            "sql_basics": "sql",
            "window_functions": "sql",
            "pandas_basics": "pandas_analysis",
            "filtering": "pandas_analysis",
            "indexing": "pandas_analysis",
            "groupby": "pandas_analysis",
            "joins": "pandas_analysis",
            "aggregation": "pandas_analysis",
            "reshaping": "pandas_analysis",
            "dates": "pandas_analysis",
            "statistics": "statistics_analyst",
            "missing_data": "data_cleaning",
            "cleaning": "data_cleaning",
            "data_quality": "data_cleaning",
            "excel": "excel_spreadsheets",
            "visualization": "visualization_reporting",
            "metrics": "business_thinking",
        },
        resume_hint_keywords=("sql", "pandas", "excel", "dashboard", "tableau", "powerbi", "csv", "report", "analytics", "kpi", "clean"),
        skill_keyword_fallback={
            "sql": "SQL",
            "sqlite": "SQL",
            "postgres": "SQL",
            "mysql": "SQL",
            "pandas": "Pandas and Data Cleaning",
            "clean": "Pandas and Data Cleaning",
            "csv": "Pandas and Data Cleaning",
            "join": "Aggregation and Joins",
            "groupby": "Aggregation and Joins",
            "excel": "Aggregation and Joins",
            "chart": "Data Visualization",
            "matplotlib": "Data Visualization",
            "seaborn": "Data Visualization",
            "dashboard": "Data Visualization",
            "stat": "Statistics and Metrics",
            "metric": "Statistics and Metrics",
            "a/b": "Statistics and Metrics",
        },
        resume_question_guidance=(
            "Test SQL querying, pandas grouping/cleaning, descriptive statistics, visualization, "
            "or business KPI reasoning anchored in the candidate's project."
        ),
        good_examples=(
            "Good examples:\n"
            "- 'In your <Project>, why use LEFT JOIN between customers and orders?' -> 'Keeps customers with zero orders' (tested_topic=sql, tested_skill=SQL)\n"
            "- 'In your <Project>, why use median instead of mean for skewed order values?' -> 'Outliers inflate the mean, not the median' (tested_topic=data_cleaning, tested_skill=Data Cleaning)"
        ),
        aptitude_mix={
            "data_interpretation": 0.40,
            "quantitative": 0.25,
            "logical_reasoning": 0.15,
            "verbal": 0.10,
            "series_patterns": 0.10,
        },
        section_defaults=_default_sections(),
        guard_summary="SQL queries/joins, pandas analysis, data cleaning, descriptive statistics, visualization, business KPIs",
        skill_tag_aliases={
            "sql": "SQL",
            "business_thinking": "Statistics and Metrics",
            "statistics": "Statistics and Metrics",
            "data_cleaning": "Pandas and Data Cleaning",
            "excel": "Pandas and Data Cleaning",
            "pandas": "Pandas and Data Cleaning",
            "visualization": "Data Visualization",
            "aggregation": "Aggregation and Joins",
            "joins": "Aggregation and Joins",
        },
        max_sql_mcqs=4,
    )
)

register_track(
    TrackSpec(
        key="ai_data_science",
        title="AI and Data Science",
        subtitle="Statistics, machine learning fundamentals, and applied AI",
        description=(
            "Evaluates Python with NumPy and pandas, probability and statistics, "
            "core ML concepts, and foundational AI topics such as embeddings and NLP."
        ),
        order=3,
        coding_capabilities=("python", "sql"),
        coding_rules={
            "total": 3,
            "require_data_handling": True,
            "require_ml_ai": True,
            "require_gen_ai": True,
            "allow_sql": False,
            "selection_groups": ["data_analysis", "gen_ai", "ml_ai"],
        },
        scope_defaults={
            "track": "ai_data_science",
            "display_name": "AI and Data Science",
            "allowed_topics": [
                "python_data_science",
                "statistics_probability",
                "ml_fundamentals",
                "model_evaluation",
                "ai_dl_nlp_basics",
                "data_prep_ml",
                "sql",
                "rag",
                "llm_invoke",
                "gen_ai",
                "image_generation",
                "computer_vision",
                "transformers",
                "prompt_engineering",
            ],
            "topic_shares": {
                "python_data_science": 0.10,
                "statistics_probability": 0.12,
                "ml_fundamentals": 0.20,
                "model_evaluation": 0.10,
                "ai_dl_nlp_basics": 0.05,
                "data_prep_ml": 0.05,
                "rag": 0.06,
                "llm_invoke": 0.06,
                "gen_ai": 0.05,
                "image_generation": 0.05,
                "computer_vision": 0.05,
                "transformers": 0.05,
                "prompt_engineering": 0.06,
            },
            "forbidden_topics": [
                "python decorator trivia",
                "python generator trivia",
                "oop puzzle",
                "inheritance",
                "polymorphism",
                "metaclass",
                "palindrome",
                "fibonacci",
                "prime number",
                "web framework",
                "frontend",
                "networking",
                "devops",
                "research-level math",
                "training large models",
                "gan internals",
                "reinforcement learning",
                "mlops",
                "distributed training",
            ],
            "forbidden_libraries": [
                "django",
                "flask",
                "fastapi",
                "react",
                "docker",
                "kubernetes",
            ],
            "allowed_libraries": ["python_stdlib", "numpy", "pandas", "scikit-learn"],
            "coding_rules": {
                "total": 3,
                "require_data_handling": True,
                "require_ml_ai": True,
                "require_gen_ai": True,
                "allow_sql": False,
            },
        },
        taxonomy=[
            ("Python", "Core Python and vectorized coding"),
            ("SQL", "Experiment and dataset querying with SQL"),
            ("Statistics", "Probability, distributions, Z-scores, and hypothesis testing"),
            ("Machine Learning Fundamentals", "Train/test split, overfitting, metrics, and algorithms"),
            ("Data Handling", "NumPy, pandas, feature scaling, and encoding"),
            ("NLP and AI Concepts", "Embeddings, cosine similarity, tokenization, and neural nets"),
            ("Gen AI and LLMs", "RAG, LLM invocation, prompt engineering, transformers, and diffusion basics"),
            ("Computer Vision", "Image normalization, convolutions, object detection, and IoU"),
        ],
        topic_aliases={
            "python_numpy_pandas": "python_data_science",
            "numpy": "python_data_science",
            "pandas": "python_data_science",
            "statistics_probability": "statistics_probability",
            "statistics": "statistics_probability",
            "ml_fundamentals": "ml_fundamentals",
            "machine_learning": "ml_fundamentals",
            "ai_concepts": "ai_dl_nlp_basics",
            "nlp": "ai_dl_nlp_basics",
            "deep_learning": "ai_dl_nlp_basics",
            "data_prep": "data_prep_ml",
            "rag_optimization": "rag",
            "llm": "llm_invoke",
            "genai": "gen_ai",
            "diffusion": "image_generation",
            "cv": "computer_vision",
            "attention": "transformers",
            "prompting": "prompt_engineering",
        },
        resume_hint_keywords=("ml", "machine learning", "model", "nlp", "embedding", "scikit", "numpy", "pandas", "regression", "classification", "neural", "tf-idf", "llm"),
        skill_keyword_fallback={
            "python": "Python",
            "numpy": "Data Handling",
            "pandas": "Data Handling",
            "feature": "Data Handling",
            "imput": "Data Handling",
            "stat": "Statistics",
            "probab": "Statistics",
            "regression": "Machine Learning Fundamentals",
            "classif": "Machine Learning Fundamentals",
            "scikit": "Machine Learning Fundamentals",
            "overfit": "Machine Learning Fundamentals",
            "metric": "Machine Learning Fundamentals",
            "nlp": "NLP and AI Concepts",
            "llm": "NLP and AI Concepts",
            "embedding": "NLP and AI Concepts",
            "tf-idf": "NLP and AI Concepts",
            "neural": "NLP and AI Concepts",
            "sql": "SQL",
        },
        resume_question_guidance=(
            "Test ML modeling, feature engineering, evaluation metrics, probability/statistics, "
            "embeddings, RAG, LLMs, prompt engineering, transformers, or computer vision."
        ),
        good_examples=(
            "Good examples:\n"
            "- 'In your <Project> RAG pipeline, what is the purpose of chunk overlap?' -> 'Preserves context across chunk boundaries' (tested_topic=rag, tested_skill=Gen AI and LLMs)\n"
            "- 'In your <Project> on imbalanced data, why prefer F1-score over accuracy?' -> 'Accuracy can look high by predicting the majority class' (tested_topic=model_evaluation, tested_skill=Machine Learning Fundamentals)"
        ),
        aptitude_mix={
            "quantitative": 0.35,
            "data_interpretation": 0.30,
            "logical_reasoning": 0.15,
            "series_patterns": 0.10,
            "verbal": 0.10,
        },
        section_defaults=_default_sections(),
        guard_summary="numpy/pandas for ML & data prep, probability/stats, ML fundamentals, evaluation, NLP/RAG/LLMs/GenAI/CV",
        max_sql_mcqs=1,
        prefer_gen_ai_topics=("rag", "llm_invoke", "gen_ai", "image_generation", "computer_vision", "transformers", "prompt_engineering"),
        skill_tag_aliases={
            "python": "Python",
            "sql": "SQL",
            "statistics": "Statistics",
            "machine_learning": "Machine Learning Fundamentals",
            "ml": "Machine Learning Fundamentals",
            "nlp": "NLP and AI Concepts",
            "gen_ai": "Gen AI and LLMs",
            "llm": "Gen AI and LLMs",
            "llms": "Gen AI and LLMs",
            "rag": "Gen AI and LLMs",
            "transformers": "Gen AI and LLMs",
            "prompt_engineering": "Gen AI and LLMs",
            "computer_vision": "Computer Vision",
            "cv": "Computer Vision",
            "data_handling": "Data Handling",
        },
        resume_skill_aliases={
            "Machine Learning Fundamentals": ("machine learning", "ml", "scikit", "sklearn", "regression", "classification", "random forest", "xgboost", "clustering"),
            "Data Handling": ("numpy", "pandas", "data cleaning", "preprocessing", "feature engineering", "etl"),
            "NLP and AI Concepts": ("nlp", "nltk", "spacy", "tf-idf", "embeddings", "tokenization", "text"),
            "Gen AI and LLMs": ("llm", "rag", "langchain", "langgraph", "transformers", "prompt", "ollama", "openai", "genai", "gen ai"),
            "Computer Vision": ("opencv", "cv", "cnn", "yolo", "image"),
            "Statistics": ("statistics", "probability", "hypothesis", "distribution"),
        },
    )
)

register_track(
    TrackSpec(
        key="salesforce_developer",
        title="Salesforce Developer",
        subtitle="Apex, SOQL, Flow, LWC & CRM Architecture",
        description="CRM data modeling, security, declarative Flow automation, bulkified Apex & SOQL, Lightning Web Components, and REST integrations.",
        order=4,
        coding_capabilities=("python", "sql", "apex"),
        coding_rules={
            "problem_count": 3,
            "prefer_sql_count": 1,
            "min_category_mix": {"array_list": 1, "string_hash": 1},
            "notes": "3 intern-level problems (Python logic + SQLite query when available).",
        },
        scope_defaults={
            "track": "salesforce_developer",
            "display_name": "Salesforce Developer",
            "allowed_topics": [
                "sf_fundamentals",
                "sf_data_model",
                "sf_security",
                "sf_automation_flow",
                "sf_apex",
                "sf_soql_dml",
                "sf_lwc",
                "sf_integration_deployment",
                "sf_scenarios",
                "problem_solving",
            ],
            "forbidden_topics": [
                "machine_learning",
                "deep_learning",
                "pandas",
                "numpy",
                "scikit_learn",
                "django",
                "flask",
                "fastapi",
                "pytorch",
                "tensorflow",
            ],
            "allowed_libraries": ["python_stdlib", "sqlite_sql", "apex", "soql", "sosl", "lwc", "flow"],
            "forbidden_libraries": [
                "pandas",
                "numpy",
                "scikit-learn",
                "sklearn",
                "scipy",
                "matplotlib",
                "seaborn",
                "tensorflow",
                "pytorch",
                "torch",
                "keras",
                "xgboost",
                "flask",
                "django",
                "fastapi",
                "streamlit",
            ],
            "topic_shares": {
                "sf_fundamentals": 0.08,
                "sf_data_model": 0.12,
                "sf_security": 0.13,
                "sf_automation_flow": 0.12,
                "sf_apex": 0.17,
                "sf_soql_dml": 0.10,
                "sf_lwc": 0.10,
                "sf_integration_deployment": 0.10,
                "sf_scenarios": 0.08,
            },
            "mcq_count": 12,
            "coding_count": 2,
            "coding_rules": {
                "total": 3,
                "required_categories": ["coding"],
                "allow_sql": True,
                "sql_count": 1,
            },
        },
        taxonomy=[
            ("Salesforce Fundamentals", "CRM concepts, standard vs custom objects, Lead conversion, and sandboxes"),
            ("Data Model and Security", "Lookup vs Master-Detail, roll-ups, External IDs, profiles, permission sets, OWD, and FLS"),
            ("Automation (Flow)", "Flow types, before-save vs after-save, Flow vs Apex, and legacy migration"),
            ("Apex and SOQL", "Bulkified triggers, collections, governor limits, SOQL/SOSL, DML, and async Apex"),
            ("Lightning Web Components", "LWC bundle, @api/@wire/@track reactivity, parent-child events, and wired vs imperative Apex"),
            ("Integration and Deployment", "Apex REST (@RestResource), auth basics, 1GP/2GP packaging, and 75% test coverage"),
            ("Problem Solving", "Algorithms, data structures, and SQLite query logic"),
        ],
        topic_aliases={
            "apex": "sf_apex",
            "triggers": "sf_apex",
            "async_apex": "sf_apex",
            "soql": "sf_soql_dml",
            "sosl": "sf_soql_dml",
            "dml": "sf_soql_dml",
            "lwc": "sf_lwc",
            "lightning_web_components": "sf_lwc",
            "flow": "sf_automation_flow",
            "automation": "sf_automation_flow",
            "security": "sf_security",
            "sharing": "sf_security",
            "data_model": "sf_data_model",
            "fundamentals": "sf_fundamentals",
            "basics": "sf_fundamentals",
            "integration": "sf_integration_deployment",
            "deployment": "sf_integration_deployment",
            "rest": "sf_integration_deployment",
            "scenarios": "sf_scenarios",
        },
        resume_hint_keywords=(
            "salesforce",
            "apex",
            "soql",
            "sosl",
            "lwc",
            "lightning",
            "flow",
            "sfdx",
            "trailhead",
            "trigger",
            "crm",
            "rest",
        ),
        skill_keyword_fallback={
            "apex": "Apex and SOQL",
            "trigger": "Apex and SOQL",
            "bulk": "Apex and SOQL",
            "soql": "Apex and SOQL",
            "sosl": "Apex and SOQL",
            "dml": "Apex and SOQL",
            "lwc": "Lightning Web Components",
            "lightning": "Lightning Web Components",
            "@wire": "Lightning Web Components",
            "@api": "Lightning Web Components",
            "flow": "Automation (Flow)",
            "validation": "Automation (Flow)",
            "owd": "Data Model and Security",
            "permission": "Data Model and Security",
            "profile": "Data Model and Security",
            "lookup": "Data Model and Security",
            "master-detail": "Data Model and Security",
            "rest": "Integration and Deployment",
            "@restresource": "Integration and Deployment",
            "package": "Integration and Deployment",
            "deploy": "Integration and Deployment",
            "crm": "Salesforce Fundamentals",
            "lead": "Salesforce Fundamentals",
            "sandbox": "Salesforce Fundamentals",
        },
        resume_question_guidance=(
            "Assess intern-level Salesforce Developer concepts: CRM & data model, security (profiles, permission sets, OWD, FLS), "
            "Flow automation, bulkified Apex & SOQL (no SOQL/DML in loops), LWC (@api, @wire, @track, custom events), and Apex REST (@RestResource). "
            "If the resume lists non-Salesforce skills (e.g. Python or REST APIs), anchor to their project context while testing Salesforce concepts."
        ),
        good_examples=(
            "Good examples:\n"
            "- Project-anchored Apex/LWC: 'In your <Project> Apex trigger, why collect Account Ids in a Set before querying Contacts?' -> "
            "'To bulkify the query outside the loop and avoid hitting the 100-SOQL governor limit' "
            "(tested_topic=sf_apex, tested_skill=Apex and SOQL)\n"
            "- Non-Salesforce REST resume anchored to Salesforce: 'When exposing a Salesforce endpoint like your <Project> REST service, which annotation exposes an Apex class at /services/apexrest/?' -> "
            "'@RestResource(urlMapping=...)' "
            "(tested_topic=sf_integration_deployment, tested_skill=Integration and Deployment)\n"
        ),
        aptitude_mix={
            "logical_reasoning": 0.35,
            "quantitative": 0.20,
            "series_patterns": 0.15,
            "verbal": 0.15,
            "data_interpretation": 0.15,
        },
        section_defaults=_default_sections(),
        guard_summary=(
            "Salesforce CRM fundamentals, data model & security, Flow automation, bulkified Apex & SOQL, LWC, REST integration & deployment. "
            "NEVER ask ML, pandas, numpy, scikit-learn, or Python web framework questions."
        ),
        skill_tag_aliases={
            "salesforce fundamentals": "Salesforce Fundamentals",
            "sf_fundamentals": "Salesforce Fundamentals",
            "data model and security": "Data Model and Security",
            "sf_data_model": "Data Model and Security",
            "sf_security": "Data Model and Security",
            "automation (flow)": "Automation (Flow)",
            "sf_automation_flow": "Automation (Flow)",
            "apex and soql": "Apex and SOQL",
            "sf_apex": "Apex and SOQL",
            "sf_soql_dml": "Apex and SOQL",
            "apex": "Apex and SOQL",
            "soql": "Apex and SOQL",
            "lightning web components": "Lightning Web Components",
            "sf_lwc": "Lightning Web Components",
            "lwc": "Lightning Web Components",
            "integration and deployment": "Integration and Deployment",
            "sf_integration_deployment": "Integration and Deployment",
            "problem solving": "Problem Solving",
            "problem_solving": "Problem Solving",
            "sf_scenarios": "Apex and SOQL",
        },
        resume_skill_aliases={
            "Salesforce Fundamentals": ("salesforce", "crm", "trailhead", "platform developer i", "platform developer ii", "salesforce administrator", "sandbox"),
            "Data Model and Security": ("owd", "permission set", "permission sets", "profile", "fls", "sharing rules", "master-detail", "lookup"),
            "Automation (Flow)": ("flow", "salesforce flow", "process builder", "workflow"),
            "Apex and SOQL": ("apex", "soql", "sosl", "trigger", "batch apex", "queueable"),
            "Lightning Web Components": ("lwc", "lightning web components", "aura", "visualforce"),
            "Integration and Deployment": ("rest api", "@restresource", "sfdx", "salesforce cli", "git", "packaging"),
        },
    )
)

register_track(
    TrackSpec(
        key="dotnet_developer",
        title=".NET Developer",
        subtitle="C#, ASP.NET Core, LINQ, EF Core & SQL",
        description="Assesses C# fundamentals, OOP, collections/LINQ, memory/IDisposable, async/delegates, SQL & EF Core, ASP.NET Core, and design patterns.",
        order=5,
        coding_capabilities=("csharp", "sql"),
        coding_rules={
            "allow_sql": True,
            "min_data_analysis": 0,
            "max_ml_ai": 0,
            "min_sql": 1,
        },
        scope_defaults={
            "track": "dotnet_developer",
            "display_name": ".NET Developer",
            "allowed_topics": [
                "dn_fundamentals",
                "dn_oop",
                "dn_collections_linq",
                "dn_memory_gc",
                "dn_async_delegates",
                "dn_generics_exceptions",
                "dn_sql_ef",
                "dn_aspnet_api",
                "dn_patterns_solid",
            ],
            "topic_shares": {
                "dn_fundamentals": 0.13,
                "dn_oop": 0.13,
                "dn_collections_linq": 0.12,
                "dn_memory_gc": 0.10,
                "dn_async_delegates": 0.12,
                "dn_generics_exceptions": 0.10,
                "dn_sql_ef": 0.12,
                "dn_aspnet_api": 0.10,
                "dn_patterns_solid": 0.08,
            },
            "forbidden_topics": [
                "machine learning",
                "deep learning",
                "neural networks",
                "salesforce",
                "apex",
                "soql",
                "lwc",
            ],
            "forbidden_libraries": [
                "pandas",
                "numpy",
                "scikit-learn",
                "sklearn",
                "tensorflow",
                "pytorch",
            ],
            "allowed_libraries": [
                "dotnet_stdlib",
                "linq",
                "sqlite_sql",
            ],
            "coding_rules": {
                "default_count": 2,
                "default_minutes": 30,
                "min_sql": 1,
                "max_sql": 1,
                "allow_sql": True,
            },
            "coding_count_default": 2,
            "coding_minutes_default": 30,
        },
        taxonomy=[
            ("C# Fundamentals", "Value/reference types, strings, nullables, const/readonly, ref/out/in."),
            ("OOP", "Four pillars, abstract class vs interface, polymorphism, sealed, binding."),
            ("Collections and LINQ", "List, Dictionary, HashSet, deferred LINQ queries."),
            ("Memory and Resources", "Stack vs heap, boxing, GC, IDisposable, using statements."),
            ("Async and Delegates", "async/await, Task, delegates, events."),
            ("Data Access (SQL and EF Core)", "Relational joins, normalization, EF Core tracking/loading."),
            ("ASP.NET Core", "Middleware, routing, DI lifetimes, Web API."),
            ("Design Patterns", "SOLID principles, GoF patterns, xUnit basics."),
            ("SQL", "Window functions, CTEs, joins, aggregation, NULL safety."),
        ],
        topic_aliases={
            "dn_fundamentals": "dn_fundamentals",
            "dn_oop": "dn_oop",
            "dn_collections_linq": "dn_collections_linq",
            "dn_memory_gc": "dn_memory_gc",
            "dn_async_delegates": "dn_async_delegates",
            "dn_generics_exceptions": "dn_generics_exceptions",
            "dn_sql_ef": "dn_sql_ef",
            "dn_aspnet_api": "dn_aspnet_api",
            "dn_patterns_solid": "dn_patterns_solid",
        },
        resume_hint_keywords=(
            "c#", ".net", ".net core", "asp.net core", "mvc", "web api", "blazor",
            "entity framework", "ef core", "linq", "sql server", "t-sql", "azure",
            "visual studio", "nuget", "xunit", "nunit", "dapper", "signalr",
        ),
        skill_keyword_fallback={
            "c#": "C# Fundamentals",
            ".net": "C# Fundamentals",
            "linq": "Collections and LINQ",
            "ef core": "Data Access (SQL and EF Core)",
            "asp.net": "ASP.NET Core",
            "sql": "SQL",
            "xunit": "Design Patterns",
            "solid": "Design Patterns",
        },
        resume_question_guidance=(
            "Ask practical .NET Developer intern questions anchored in the candidate's projects or API/backend work. "
            "If the resume has no .NET experience, test their REST/OOP/SQL skills through C#, ASP.NET Core, or LINQ concepts. "
            "NEVER ask machine learning, pandas, numpy, scikit-learn, or Salesforce Apex/SOQL/LWC questions."
        ),
        good_examples=(
            "Example 1 (tested_topic: dn_async_delegates, tested_skill: Async and Delegates):\n"
            "\"In your ASP.NET Core Order API, why should controller actions use async/await with Task<IActionResult> instead of calling .Result?\"\n"
            "Example 2 (non-.NET resume with Python/REST API, tested_topic: dn_aspnet_api, tested_skill: ASP.NET Core):\n"
            "\"You built a REST API with dependency injection; in ASP.NET Core, which DI lifetime (Transient, Scoped, or Singleton) fits a per-request database context and why?\""
        ),
        aptitude_mix={
            "logical_reasoning": 0.30,
            "quantitative": 0.25,
            "data_interpretation": 0.20,
            "series_patterns": 0.15,
            "verbal": 0.10,
        },
        guard_summary=(
            "Track: .NET Developer. Allow C#, .NET, ASP.NET Core, LINQ, EF Core, SQL, OOP, async/await, generics, design patterns, xUnit. "
            "NEVER ask ML, pandas, numpy, scikit-learn, or Salesforce Apex/SOQL/LWC questions."
        ),
        skill_tag_aliases={
            "c# fundamentals": "C# Fundamentals",
            "dn_fundamentals": "C# Fundamentals",
            "oop": "OOP",
            "dn_oop": "OOP",
            "collections and linq": "Collections and LINQ",
            "dn_collections_linq": "Collections and LINQ",
            "linq": "Collections and LINQ",
            "memory and resources": "Memory and Resources",
            "dn_memory_gc": "Memory and Resources",
            "async and delegates": "Async and Delegates",
            "dn_async_delegates": "Async and Delegates",
            "dn_generics_exceptions": "C# Fundamentals",
            "data access (sql and ef core)": "Data Access (SQL and EF Core)",
            "dn_sql_ef": "Data Access (SQL and EF Core)",
            "asp.net core": "ASP.NET Core",
            "dn_aspnet_api": "ASP.NET Core",
            "design patterns": "Design Patterns",
            "dn_patterns_solid": "Design Patterns",
            "sql": "SQL",
        },
        resume_skill_aliases={
            "C# Fundamentals": ("c#", ".net", ".net core", "visual studio", "nuget"),
            "OOP": ("oop", "object oriented", "classes", "interfaces", "polymorphism"),
            "Collections and LINQ": ("linq", "collections", "list", "dictionary"),
            "Memory and Resources": ("gc", "garbage collection", "idisposable", "using"),
            "Async and Delegates": ("async", "await", "task", "delegates", "events"),
            "Data Access (SQL and EF Core)": ("entity framework", "ef core", "dapper", "sql server", "t-sql"),
            "ASP.NET Core": ("asp.net core", "mvc", "web api", "blazor", "signalr", "azure"),
            "Design Patterns": ("solid", "design patterns", "xunit", "nunit", "dependency injection"),
            "SQL": ("sql", "sql server", "t-sql", "sqlite", "postgresql", "mysql"),
        },
    )
)


DEFAULT_RESUME_SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    "Data Structures": ("data structures", "lists", "list", "dictionaries", "dict", "tuples", "sets", "arrays", "trees", "graphs", "linked list", "stack", "queue", "hash"),
    "Algorithms": ("algorithms", "sorting", "searching", "recursion", "dynamic programming", "binary search", "complexity", "dsa"),
    "OOP and Functions": ("oop", "object oriented", "classes", "objects", "inheritance", "polymorphism", "decorators", "generators", "functions", "fastapi", "flask", "django", "rest api", "rest apis"),
    "Aggregation and Joins": ("sql", "joins", "group by", "aggregation", "cte", "window functions", "mysql", "postgresql", "sqlite"),
    "Pandas and Data Cleaning": ("pandas", "data cleaning", "excel", "csv", "preprocessing", "numpy"),
    "Statistics and Metrics": ("statistics", "metrics", "probability", "kpi", "ab testing", "a/b testing", "funnel"),
    "Data Visualization": ("visualization", "matplotlib", "seaborn", "plotly", "tableau", "power bi", "powerbi", "charts"),
}


def get_resume_skill_aliases(track: str) -> dict[str, tuple[str, ...]]:
    """Return canonical skill -> resume term aliases for a track."""
    merged: dict[str, tuple[str, ...]] = dict(DEFAULT_RESUME_SKILL_ALIASES)
    if track in _REGISTRY:
        merged.update(_REGISTRY[track].resume_skill_aliases)
    return merged


def get_skill_tag_aliases(track: str) -> dict[str, str]:
    """Return lowercase raw skill tag -> canonical taxonomy skill name for a track."""
    if track in _REGISTRY:
        return dict(_REGISTRY[track].skill_tag_aliases)
    return {}


def validate_track_topic_quotas(
    spec: TrackSpec,
    *,
    allowed_counts: tuple[int, ...] = (10, 12, 15),
    max_per_topic: int = 2,
    tolerance: float = 0.15,
) -> list[str]:
    """Return error strings if `spec.scope_defaults['topic_shares']` cannot satisfy every allowed count under `max_per_topic`."""
    errors: list[str] = []
    shares: dict[str, float] = dict(spec.scope_defaults.get("topic_shares", {}))
    if not shares:
        return [f"Track '{spec.key}' defines no topic_shares."]

    total_share = sum(float(v) for v in shares.values())
    if abs(total_share - 1.0) > 0.02:
        errors.append(f"Track '{spec.key}' topic_shares sum to {total_share:.3f} (expected ~1.000).")

    max_capacity = len(shares) * max_per_topic
    for count in allowed_counts:
        if max_capacity < count:
            errors.append(
                f"Track '{spec.key}' has {len(shares)} topic(s) * cap {max_per_topic} = {max_capacity} < allowed count {count} "
                f"(needs at least {(count + max_per_topic - 1) // max_per_topic} topics)."
            )
        max_achievable_share = (max_per_topic / float(count)) + tolerance
        for topic, raw_share in shares.items():
            share = float(raw_share)
            if share - max_achievable_share > 1e-6:
                errors.append(
                    f"Track '{spec.key}' topic '{topic}' share {share:.2f} exceeds max satisfiable "
                    f"({max_per_topic}/{count} + tol {tolerance:.2f} = {max_achievable_share:.3f})."
                )
    return errors
