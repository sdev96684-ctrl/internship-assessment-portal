"""Centralized application configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Typed application settings backed by .env and environment variables."""

    app_name: str = "Internship Assessment Portal"
    company_name: str = "Codetrade.io solutions"
    environment: str = "development"
    display_timezone: str = "Asia/Kolkata"
    dashboard_default_period_days: int = 30
    dashboard_cache_ttl_seconds: int = 15
    dashboard_low_sample_threshold: int = 3
    admin_page_size: int = 25
    secret_key: str = "change-me-in-production"
    database_url: str = f"sqlite:///{BASE_DIR / 'portal.db'}"

    # Resume upload and retention
    upload_dir: str = "uploads/resumes"
    max_resume_size_mb: int = 5
    data_retention_days: int = 90
    retention_check_interval_minutes: int = 1440
    retention_scheduler_enabled: bool = True
    resume_confidence_threshold: float = 0.60
    resume_chunk_size: int = 3500
    resume_chunk_overlap: int = 300
    resume_ocr_min_chars: int = 50

    # Security: Rate Limiting, CSRF & Sessions
    cookie_secure: bool = False
    csrf_enabled: bool = True
    admin_session_ttl_minutes: int = 480
    candidate_session_ttl_minutes: int = 240
    rate_limit_enabled: bool = True
    rate_limit_login: int = 10
    rate_limit_register: int = 10
    rate_limit_upload: int = 10
    rate_limit_answer: int = 120
    rate_limit_code_run: int = 30
    rate_limit_window_seconds: int = 60

    # Local LLM settings (used in Phase 2+)
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_embed_model: str = "nomic-embed-text"
    resume_parse_model: str = "qwen2.5:3b"
    question_generation_model: str = "qwen2.5:3b"
    verification_model: str = "qwen2.5:3b"
    track_classification_model: str = "qwen2.5:3b"
    embedding_model: str = "nomic-embed-text"
    ollama_concurrency_limit: int = 1

    # Redis & Background Job Queue
    redis_url: str = "redis://localhost:6379/0"
    job_queue_mode: str = "auto"  # auto | redis | inline
    job_timeout_seconds: int = 120
    job_max_retries: int = 2

    # Exam settings (used in Phase 3+)
    mcq_total_questions: int = 12
    mcq_resume_count: int = 6
    mcq_min_resume_questions: int = 5
    mcq_bank_count: int = 6
    mcq_max_per_topic: int = 2
    mcq_topic_share_tolerance: float = 0.25
    ai_ds_max_sql_mcqs: int = 1
    ai_ds_allow_sql_coding: bool = False
    mcq_time_limit_minutes: int = 15
    exam_mode: str = "fixed_all_visible"  # fixed_all_visible | multistage_adaptive | fully_adaptive
    adaptive_start_level: int = 3
    adaptive_weak_mistakes: int = 2
    skill_mcq_weight: float = 0.4
    skill_coding_weight: float = 0.6
    skill_min_evidence: int = 2
    skill_strong_threshold: float = 70.0
    skill_developing_threshold: float = 50.0
    rapid_answer_seconds: int = 3
    rapid_answer_min_chars: int = 60
    fast_hard_answer_seconds: int = 5
    focus_short_loss_ms: int = 1000
    focus_grace_ms: int = 2000
    hide_content_on_blur: bool = True
    copy_warning_cooldown_ms: int = 3000
    copy_warning_repeat_threshold: int = 5
    code_snapshot_idle_seconds: int = 10
    code_snapshot_large_insert_chars: int = 150
    code_snapshot_min_change_ratio: float = 0.10
    code_snapshot_max_per_problem: int = 40
    code_snapshot_max_code_bytes: int = 50000
    phone_country_prefix: str = "+91"
    phone_digits_length: int = 10
    phone_start_digits: str = "6789"
    grad_year_min_offset: int = -1
    grad_year_max_offset: int = 6
    ollama_keep_alive: str = "10m"
    ollama_warmup_on_startup: bool = True
    start_exam_budget_seconds: float = 2.0
    resume_mcq_time_budget_seconds: float = 40.0
    resume_mcq_background_budget_seconds: float = 150.0
    lazy_mcq_wait_seconds: float = 20.0
    resume_mcq_overgen_count: int = 8
    resume_mcq_temperature: float = 0.5
    resume_mcq_angles_json: str = '["data preparation", "model or algorithm choice", "evaluation metric", "a failure case", "an improvement", "tooling and libraries", "a code-level detail", "testing or deployment"]'
    sandbox_runner_url: str = ""
    coding_total_questions: int = 3
    coding_time_limit_minutes: int = 40
    # Section settings (aptitude, theory, technical_mcq, coding)
    aptitude_default_count: int = 5
    aptitude_minutes_per_question: float = 1.4
    theory_default_count: int = 5
    theory_minutes_per_question: float = 3.0
    theory_min_chars: int = 30
    theory_max_chars: int = 800
    theory_grading_model: str = "qwen2.5:7b"
    theory_partial_credit: float = 0.5
    theory_incorrect_penalty: float = 0.25
    theory_incorrect_max_penalty: float = 0.5
    theory_disagreement_threshold: float = 0.25
    theory_grading_concurrency: int = 1
    theory_grading_timeout_seconds: float = 45.0
    theory_grading_max_retries: int = 2
    section_weight_aptitude: float = 10.0
    section_weight_theory: float = 15.0
    section_weight_technical_mcq: float = 35.0
    section_weight_coding: float = 40.0
    # Empirically tuned via scripts/evaluate_similarity_threshold.py (nomic-embed-text F1=0.900)
    similarity_threshold: float = 0.70
    generated_similarity_threshold: float = 0.57
    chroma_persist_dir: str = "data/chroma_db"
    mcq_min_stats_attempts: int = 5
    mcq_too_easy_threshold: float = 0.95
    mcq_too_hard_threshold: float = 0.15

    # Default admin credentials (seeded on startup if no admin exists)
    admin_username: str = "admin"
    admin_password: str = "admin12345"

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def max_resume_size_bytes(self) -> int:
        """Return maximum allowed resume file size in bytes."""
        return self.max_resume_size_mb * 1024 * 1024

    @property
    def resolved_upload_dir(self) -> Path:
        """Return absolute path to the resume upload directory."""
        path = Path(self.upload_dir)
        if not path.is_absolute():
            path = BASE_DIR / path
        return path

    @property
    def resolved_chroma_dir(self) -> Path:
        """Return absolute path to the persistent ChromaDB directory."""
        path = Path(self.chroma_persist_dir)
        if not path.is_absolute():
            path = BASE_DIR / path
        return path


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance so .env is parsed once."""
    return Settings()
