"""Runtime-tunable settings service with DB persistence, validation, caching, and audit logging."""

from __future__ import annotations

import json
import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models.app_setting import AppSetting, SettingAuditLog
from app.tracks import get_aptitude_mix_defaults, get_exam_sections_defaults

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SettingSpec:
    """Schema definition for a single runtime-configurable setting."""

    key: str
    default: Any
    value_type: str  # "int", "float", "bool", "str", "json"
    category: str
    label: str
    description: str
    min_val: float | None = None
    max_val: float | None = None
    allowed_values: tuple[Any, ...] | None = None


SETTING_SPECS: tuple[SettingSpec, ...] = (
    # --- Exam Counts & Modes (Section 1.4) ---
    SettingSpec(
        key="mcq_count_mode",
        default="fixed",
        value_type="str",
        category="exam",
        label="MCQ Count Mode",
        description="Use 'fixed' per-track counts or 'random' within the allowed range per candidate.",
        allowed_values=("fixed", "random"),
    ),
    SettingSpec(
        key="mcq_allowed_counts",
        default=[10, 12, 15],
        value_type="json",
        category="exam",
        label="Allowed MCQ Counts",
        description="Allowed MCQ counts selectable per track (JSON array, e.g. [10, 12, 15]).",
    ),
    SettingSpec(
        key="mcq_random_min",
        default=10,
        value_type="int",
        category="exam",
        label="Random MCQ Min Count",
        description="Minimum MCQ count when MCQ Count Mode is set to random.",
        min_val=5,
        max_val=30,
    ),
    SettingSpec(
        key="mcq_random_max",
        default=15,
        value_type="int",
        category="exam",
        label="Random MCQ Max Count",
        description="Maximum MCQ count when MCQ Count Mode is set to random.",
        min_val=5,
        max_val=30,
    ),
    SettingSpec(
        key="mcq_resume_ratio",
        default=0.5,
        value_type="float",
        category="exam",
        label="Resume MCQ Ratio",
        description="Target fraction of MCQs anchored to the candidate's resume (e.g. 0.5 -> 5/5 for 10, 6/6 for 12, 7/8 for 15).",
        min_val=0.0,
        max_val=0.8,
    ),
    SettingSpec(
        key="mcq_min_resume_questions",
        default=5,
        value_type="int",
        category="exam",
        label="Minimum Resume MCQs",
        description="Minimum number of resume-linked MCQs per exam (clamped to total MCQ count).",
        min_val=0,
        max_val=15,
    ),
    SettingSpec(
        key="mcq_minutes_per_question",
        default=1.25,
        value_type="float",
        category="exam",
        label="MCQ Minutes Per Question",
        description="Used to derive the MCQ timer from the session question count.",
        min_val=0.5,
        max_val=5.0,
    ),
    SettingSpec(
        key="mcq_max_per_topic",
        default=2,
        value_type="int",
        category="exam",
        label="Max Bank MCQs Per Topic",
        description="Maximum number of standard bank MCQs from the same topic in one exam.",
        min_val=1,
        max_val=10,
    ),
    SettingSpec(
        key="mcq_topic_share_tolerance",
        default=0.25,
        value_type="float",
        category="exam",
        label="Topic Share Tolerance",
        description="Allowed deviation from target topic shares during exam assembly.",
        min_val=0.05,
        max_val=0.8,
    ),
    SettingSpec(
        key="ai_ds_max_sql_mcqs",
        default=1,
        value_type="int",
        category="exam",
        label="AI & DS Max SQL MCQs",
        description="Maximum SQL MCQs allowed in the AI and Data Science track.",
        min_val=0,
        max_val=5,
    ),
    SettingSpec(
        key="ai_ds_allow_sql_coding",
        default=False,
        value_type="bool",
        category="exam",
        label="AI & DS Allow SQL Coding",
        description="Allow SQL coding problems inside the AI and Data Science track.",
    ),
    SettingSpec(
        key="coding_count_min",
        default=2,
        value_type="int",
        category="exam",
        label="Min Coding Problems",
        description="Minimum configurable coding problems per track.",
        min_val=1,
        max_val=6,
    ),
    SettingSpec(
        key="coding_count_max",
        default=4,
        value_type="int",
        category="exam",
        label="Max Coding Problems",
        description="Maximum configurable coding problems per track.",
        min_val=1,
        max_val=6,
    ),
    SettingSpec(
        key="coding_minutes_per_problem",
        default=15.0,
        value_type="float",
        category="exam",
        label="Coding Minutes Per Problem",
        description="Used to derive the coding round timer from the session coding count.",
        min_val=5.0,
        max_val=45.0,
    ),
    SettingSpec(
        key="max_extra_time_minutes",
        default=120,
        value_type="int",
        category="exam",
        label="Max Admin Extra Time (min)",
        description="Maximum accommodation minutes an admin can grant a candidate.",
        min_val=0,
        max_val=240,
    ),
    SettingSpec(
        key="display_timezone",
        default="Asia/Kolkata",
        value_type="str",
        category="exam",
        label="Admin Display Timezone",
        description="IANA timezone used to format timestamps in Admin views (UTC shown in tooltip).",
    ),
    SettingSpec(
        key="dashboard_default_period_days",
        default=30,
        value_type="int",
        category="exam",
        label="Dashboard Default Period (days)",
        description="Default lookback period in days for the Admin Assessment Dashboard.",
        min_val=7,
        max_val=365,
    ),
    SettingSpec(
        key="dashboard_cache_ttl_seconds",
        default=15,
        value_type="int",
        category="exam",
        label="Dashboard Cache TTL (s)",
        description="Short cache TTL in seconds for dashboard aggregate metrics.",
        min_val=0,
        max_val=300,
    ),
    SettingSpec(
        key="dashboard_low_sample_threshold",
        default=3,
        value_type="int",
        category="exam",
        label="Dashboard Low Sample Threshold",
        description="Minimum sample size n below which trend points are marked low sample.",
        min_val=1,
        max_val=20,
    ),
    SettingSpec(
        key="admin_page_size",
        default=25,
        value_type="int",
        category="exam",
        label="Admin Candidates Page Size",
        description="Number of candidates per page on /admin/candidates.",
        min_val=10,
        max_val=100,
    ),
    SettingSpec(
        key="resume_mcq_background_budget_seconds",
        default=150.0,
        value_type="float",
        category="exam",
        label="Background Resume MCQ Budget (s)",
        description="Time budget in seconds for background LLM resume MCQ generation.",
        min_val=10.0,
        max_val=600.0,
    ),
    SettingSpec(
        key="lazy_mcq_wait_seconds",
        default=20.0,
        value_type="float",
        category="exam",
        label="Lazy MCQ Open Wait Cap (s)",
        description="Maximum seconds to wait for background resume MCQ generation when Technical MCQ opens.",
        min_val=0.0,
        max_val=120.0,
    ),
    # --- Adaptive & Scoring ---
    SettingSpec(
        key="exam_mode",
        default="fixed_all_visible",
        value_type="str",
        category="adaptive",
        label="MCQ Exam Mode",
        description="fixed_all_visible (default, all N on one page), multistage_adaptive, or fully_adaptive.",
        allowed_values=("fixed_all_visible", "multistage_adaptive", "fully_adaptive"),
    ),
    SettingSpec(
        key="mcq_stage_count",
        default=3,
        value_type="int",
        category="adaptive",
        label="MCQ Adaptive Stages",
        description="Number of stages when MCQ Exam Mode is multistage_adaptive (2 to 4).",
        min_val=2,
        max_val=4,
    ),
    SettingSpec(
        key="adaptive_start_level",
        default=3,
        value_type="int",
        category="adaptive",
        label="Adaptive Start Difficulty",
        description="Starting difficulty level (1-5) for adaptive MCQ mode.",
        min_val=1,
        max_val=5,
    ),
    SettingSpec(
        key="adaptive_weak_mistakes",
        default=2,
        value_type="int",
        category="adaptive",
        label="Weak Skill Mistake Threshold",
        description="Number of mistakes on a skill before flagging it as weak in adaptive mode.",
        min_val=1,
        max_val=10,
    ),
    SettingSpec(
        key="skill_mcq_weight",
        default=0.4,
        value_type="float",
        category="scoring",
        label="Skill Report MCQ Weight",
        description="Weight of MCQ score in per-skill evaluation (MCQ + Coding should sum to 1.0).",
        min_val=0.0,
        max_val=1.0,
    ),
    SettingSpec(
        key="skill_coding_weight",
        default=0.6,
        value_type="float",
        category="scoring",
        label="Skill Report Coding Weight",
        description="Weight of coding score in per-skill evaluation.",
        min_val=0.0,
        max_val=1.0,
    ),
    SettingSpec(
        key="skill_min_evidence",
        default=2,
        value_type="int",
        category="scoring",
        label="Skill Report Min Evidence",
        description="Minimum evidence items required before classifying a skill.",
        min_val=1,
        max_val=10,
    ),
    SettingSpec(
        key="skill_strong_threshold",
        default=70.0,
        value_type="float",
        category="scoring",
        label="Strong Skill Threshold (%)",
        description="Minimum percentage score to classify a skill as Strong.",
        min_val=10.0,
        max_val=100.0,
    ),
    SettingSpec(
        key="skill_developing_threshold",
        default=50.0,
        value_type="float",
        category="scoring",
        label="Developing Skill Threshold (%)",
        description="Minimum percentage score to classify a skill as Developing.",
        min_val=0.0,
        max_val=95.0,
    ),
    # --- Integrity & Proctoring ---
    SettingSpec(
        key="rapid_answer_seconds",
        default=3,
        value_type="int",
        category="integrity",
        label="Rapid Answer Threshold (s)",
        description="Answers faster than this on long stems trigger rapid_answer.",
        min_val=1,
        max_val=30,
    ),
    SettingSpec(
        key="rapid_answer_min_chars",
        default=60,
        value_type="int",
        category="integrity",
        label="Rapid Answer Min Chars",
        description="Minimum question length before rapid_answer checks apply.",
        min_val=10,
        max_val=500,
    ),
    SettingSpec(
        key="fast_hard_answer_seconds",
        default=5,
        value_type="int",
        category="integrity",
        label="Fast Hard Answer Threshold (s)",
        description="Fallback seconds threshold for fast_correct_hard checks.",
        min_val=1,
        max_val=30,
    ),
    SettingSpec(
        key="reading_chars_per_second",
        default=18.0,
        value_type="float",
        category="integrity",
        label="Expected Reading Speed (chars/sec)",
        description="Used to compute expected minimum reading time from question length.",
        min_val=5.0,
        max_val=50.0,
    ),
    SettingSpec(
        key="fast_hard_base_seconds",
        default=2.5,
        value_type="float",
        category="integrity",
        label="Fast Hard Base Time (s)",
        description="Base decision time added to reading time for fast_correct_hard.",
        min_val=0.5,
        max_val=15.0,
    ),
    SettingSpec(
        key="fast_hard_single_weight",
        default=0.5,
        value_type="float",
        category="integrity",
        label="Fast Hard Single Weight",
        description="Low weight for an isolated fast_correct_hard occurrence.",
        min_val=0.0,
        max_val=5.0,
    ),
    SettingSpec(
        key="fast_hard_repeat_weight",
        default=3.0,
        value_type="float",
        category="integrity",
        label="Fast Hard Repeated Weight",
        description="Full weight applied when fast_correct_hard repeats >= repeat_min_count times.",
        min_val=0.5,
        max_val=10.0,
    ),
    SettingSpec(
        key="fast_hard_repeat_min_count",
        default=3,
        value_type="int",
        category="integrity",
        label="Fast Hard Repeat Min Count",
        description="Occurrences in one exam before applying full fast_hard_repeat_weight.",
        min_val=2,
        max_val=10,
    ),
    SettingSpec(
        key="screenshot_focus_grace_ms",
        default=1500,
        value_type="int",
        category="integrity",
        label="Screenshot Overlay Grace (ms)",
        description="Suppresses brief blur/focus_lost caused by OS screenshot overlay.",
        min_val=0,
        max_val=10000,
    ),
    SettingSpec(
        key="focus_short_loss_ms",
        default=1000,
        value_type="int",
        category="integrity",
        label="Short Focus Loss (ms)",
        description="Focus losses shorter than this receive reduced integrity weight.",
        min_val=100,
        max_val=10000,
    ),
    SettingSpec(
        key="focus_long_loss_ms",
        default=5000,
        value_type="int",
        category="integrity",
        label="Long Focus Loss (ms)",
        description="Focus losses at or above this receive elevated integrity weight.",
        min_val=1000,
        max_val=60000,
    ),
    SettingSpec(
        key="focus_grace_ms",
        default=2000,
        value_type="int",
        category="integrity",
        label="Navigation Focus Grace (ms)",
        description="Grace period during page transitions where focus/blur events are suppressed.",
        min_val=0,
        max_val=10000,
    ),
    SettingSpec(
        key="focus_blur_verify_ms",
        default=150,
        value_type="int",
        category="integrity",
        label="Blur Verify Delay (ms)",
        description="Debounce delay before confirming a window_blur event.",
        min_val=0,
        max_val=2000,
    ),
    SettingSpec(
        key="hide_content_on_blur",
        default=True,
        value_type="bool",
        category="integrity",
        label="Hide Content on Blur",
        description="Overlay question content when the browser window loses focus.",
    ),
    SettingSpec(
        key="copy_warning_cooldown_ms",
        default=3000,
        value_type="int",
        category="integrity",
        label="Copy Warning Cooldown (ms)",
        description="Minimum milliseconds between proctoring warning modals.",
        min_val=500,
        max_val=30000,
    ),
    SettingSpec(
        key="copy_warning_repeat_threshold",
        default=5,
        value_type="int",
        category="integrity",
        label="Repeat Warning Threshold",
        description="Number of attempts before showing the firmer repeat warning message.",
        min_val=1,
        max_val=50,
    ),
    SettingSpec(
        key="integrity_short_loss_weight",
        default=0.25,
        value_type="float",
        category="integrity",
        label="Short Focus Loss Weight",
        description="Weight added to integrity score for focus losses shorter than focus_short_loss_ms.",
        min_val=0.0,
        max_val=5.0,
    ),
    SettingSpec(
        key="integrity_long_loss_weight",
        default=2.0,
        value_type="float",
        category="integrity",
        label="Long Focus Loss Weight",
        description="Weight added to integrity score for focus losses >= focus_long_loss_ms.",
        min_val=0.0,
        max_val=10.0,
    ),
    SettingSpec(
        key="integrity_low_max",
        default=4.0,
        value_type="float",
        category="integrity",
        label="Integrity Low Max Score",
        description="Scores up to this value are labeled Low.",
        min_val=0.0,
        max_val=50.0,
    ),
    SettingSpec(
        key="integrity_moderate_max",
        default=10.0,
        value_type="float",
        category="integrity",
        label="Integrity Moderate Max Score",
        description="Scores above this value are labeled High Review Needed.",
        min_val=1.0,
        max_val=100.0,
    ),
    SettingSpec(
        key="proctoring_warning_text",
        default="Notice: Copying and screenshots are not permitted during this assessment. This attempt has been recorded and will be reviewed by the evaluation team.",
        value_type="str",
        category="integrity",
        label="Proctoring Warning Text",
        description="Modal message shown when a copy or screenshot attempt is detected.",
    ),
    SettingSpec(
        key="proctoring_repeat_warning_text",
        default="Repeated attempts have been recorded.",
        value_type="str",
        category="integrity",
        label="Repeated Attempt Warning Text",
        description="Additional warning shown after copy_warning_repeat_threshold attempts.",
    ),
    # --- Code History ---
    SettingSpec(
        key="code_snapshot_idle_seconds",
        default=10,
        value_type="int",
        category="coding",
        label="Snapshot Idle Delay (s)",
        description="Seconds of idle pause after edits before capturing a code snapshot.",
        min_val=2,
        max_val=120,
    ),
    SettingSpec(
        key="code_snapshot_large_insert_chars",
        default=150,
        value_type="int",
        category="coding",
        label="Large Insert Threshold (chars)",
        description="Single-burst character insertion threshold that triggers an immediate flagged snapshot.",
        min_val=30,
        max_val=5000,
    ),
    SettingSpec(
        key="code_snapshot_min_change_ratio",
        default=0.10,
        value_type="float",
        category="coding",
        label="Snapshot Min Change Ratio",
        description="Minimum normalized token delta required to persist an idle snapshot.",
        min_val=0.01,
        max_val=1.0,
    ),
    SettingSpec(
        key="code_snapshot_max_per_problem",
        default=40,
        value_type="int",
        category="coding",
        label="Max Snapshots Per Problem",
        description="Cap on stored code snapshots per problem assignment.",
        min_val=5,
        max_val=200,
    ),
    SettingSpec(
        key="code_snapshot_max_code_bytes",
        default=50000,
        value_type="int",
        category="coding",
        label="Max Snapshot Code Bytes",
        description="Maximum byte length stored per coding snapshot.",
        min_val=1000,
        max_val=500000,
    ),
    SettingSpec(
        key="code_history_min_tokens_single_step",
        default=25,
        value_type="int",
        category="coding",
        label="Single-Step Min Tokens",
        description="Minimum non-starter token count for flagging no_intermediate_steps.",
        min_val=5,
        max_val=500,
    ),
    SettingSpec(
        key="coding_min_seconds_between_runs",
        default=0,
        value_type="int",
        category="coding",
        label="Min Seconds Between Runs",
        description="Cooldown in seconds between Run Sample Cases clicks per problem (0 = no cooldown).",
        min_val=0,
        max_val=120,
    ),
    SettingSpec(
        key="coding_max_runs_per_problem",
        default=0,
        value_type="int",
        category="coding",
        label="Max Runs Per Problem",
        description="Maximum Run Sample Cases clicks per problem (0 = unlimited).",
        min_val=0,
        max_val=500,
    ),
    SettingSpec(
        key="coding_allow_resubmit",
        default=True,
        value_type="bool",
        category="coding",
        label="Allow Problem Re-Submit",
        description="Allow candidates to submit a coding problem more than once before finishing the round.",
    ),
    SettingSpec(
        key="coding_submission_policy",
        default="last",
        value_type="str",
        category="coding",
        label="Coding Submission Policy",
        description="When re-submitting is allowed, keep the 'last' submission or the 'best' score.",
        allowed_values=("last", "best"),
    ),
    # --- Deduplication, Confidence & Validation ---
    SettingSpec(
        key="similarity_threshold",
        default=0.70,
        value_type="float",
        category="quality",
        label="Bank Near-Duplicate Cosine Threshold",
        description="Embedding cosine similarity threshold for rejecting near-duplicate bank questions.",
        min_val=0.4,
        max_val=0.99,
    ),
    SettingSpec(
        key="generated_similarity_threshold",
        default=0.57,
        value_type="float",
        category="quality",
        label="Generated Near-Duplicate Cosine Threshold",
        description="Embedding cosine similarity threshold for rejecting near-duplicate LLM-generated resume questions.",
        min_val=0.4,
        max_val=0.99,
    ),
    SettingSpec(
        key="resume_confidence_threshold",
        default=0.55,
        value_type="float",
        category="quality",
        label="Resume Confidence Threshold",
        description="Minimum extraction confidence before showing Confirm Your Details.",
        min_val=0.1,
        max_val=0.99,
    ),
    SettingSpec(
        key="resume_parse_model",
        default="qwen2.5:3b",
        value_type="str",
        category="llm",
        label="Resume Parse Model",
        description="Ollama model used to extract structured skills and projects from resumes.",
    ),
    SettingSpec(
        key="question_generation_model",
        default="qwen2.5:3b",
        value_type="str",
        category="llm",
        label="Question Generation Model",
        description="Ollama model used for batched resume-based MCQ generation.",
    ),
    SettingSpec(
        key="verification_model",
        default="qwen2.5:3b",
        value_type="str",
        category="llm",
        label="Verification Model",
        description="Ollama model used for second-pass MCQ verification.",
    ),
    SettingSpec(
        key="track_classification_model",
        default="qwen2.5:3b",
        value_type="str",
        category="llm",
        label="Track Classification Model",
        description="Ollama model used by Track Guard to classify track alignment.",
    ),
    SettingSpec(
        key="embedding_model",
        default="nomic-embed-text",
        value_type="str",
        category="llm",
        label="Embedding Model",
        description="Ollama embedding model used for deduplication and retrieval (keep as nomic-embed-text).",
    ),
    SettingSpec(
        key="ollama_concurrency_limit",
        default=1,
        value_type="int",
        category="llm",
        label="Ollama Concurrency Limit",
        description="Maximum simultaneous Ollama generation requests.",
        min_val=1,
        max_val=4,
    ),
    SettingSpec(
        key="resume_mcq_overgen_count",
        default=8,
        value_type="int",
        category="llm",
        label="Resume MCQ Over-Generation Count",
        description="Number of candidate MCQs requested in the single batched LLM call before filtering.",
        min_val=5,
        max_val=15,
    ),
    SettingSpec(
        key="resume_mcq_temperature",
        default=0.5,
        value_type="float",
        category="llm",
        label="Resume MCQ Generation Temperature",
        description="Sampling temperature for batched resume MCQ generation.",
        min_val=0.0,
        max_val=1.0,
    ),
    SettingSpec(
        key="resume_mcq_angles",
        default='["data preparation", "model or algorithm choice", "evaluation metric", "a failure case", "an improvement", "tooling and libraries", "a code-level detail", "testing or deployment"]',
        value_type="json",
        category="llm",
        label="Resume MCQ Diversity Angles",
        description="JSON list of distinct angles assigned 1-per-item in batched resume MCQ generation.",
    ),
    SettingSpec(
        key="exam_sections_config",
        default=json.dumps(get_exam_sections_defaults()),
        value_type="json",
        category="sections",
        label="Per-Track Exam Sections",
        description="Ordered section configs per track: key, label, question_count (3-10 for aptitude/theory), minutes_per_question, enabled.",
    ),
    SettingSpec(
        key="aptitude_track_mix",
        default=json.dumps(get_aptitude_mix_defaults()),
        value_type="json",
        category="sections",
        label="Aptitude Category Mix",
        description="Target category shares per track for bank-only Aptitude MCQs.",
    ),
    SettingSpec(
        key="theory_min_chars",
        default=30,
        value_type="int",
        category="theory",
        label="Theory Min Answer Length (chars)",
        description="Minimum character count required for written theory answers.",
        min_val=10,
        max_val=300,
    ),
    SettingSpec(
        key="theory_max_chars",
        default=800,
        value_type="int",
        category="theory",
        label="Theory Max Answer Length (chars)",
        description="Maximum character count allowed for written theory answers.",
        min_val=200,
        max_val=3000,
    ),
    SettingSpec(
        key="theory_code_max_chars",
        default=2000,
        value_type="int",
        category="theory",
        label="Theory Code Answer Max Length (chars)",
        description="Maximum character count allowed for code-style written theory answers (SOQL/Apex).",
        min_val=400,
        max_val=5000,
    ),
    SettingSpec(
        key="salesforce_allow_unreviewed",
        default=False,
        value_type="bool",
        category="exam",
        label="Allow Unreviewed External Salesforce MCQs",
        description="When false (default), external Salesforce MCQs with review_status=pending are excluded from exams.",
    ),
    SettingSpec(
        key="dotnet_allow_unreviewed",
        default=False,
        value_type="bool",
        category="exam",
        label="Allow Unreviewed External .NET MCQs",
        description="When false (default), external .NET MCQs with review_status=pending are excluded from exams.",
    ),
    SettingSpec(
        key="coding_shared_timer_minutes",
        default=30,
        value_type="int",
        category="exam",
        label="Coding Round Shared Timer (Minutes)",
        description="Shared time limit for the 2-problem coding round (1 SQL + 1 track code). Allowed range: 25 to 30.",
        min_val=25,
        max_val=30,
    ),
    SettingSpec(
        key="coding_slot_sql_weight",
        default=50,
        value_type="int",
        category="exam",
        label="Coding SQL Slot Weight (%)",
        description="Weight of the shared SQL slot inside the overall coding round score.",
        min_val=10,
        max_val=90,
    ),
    SettingSpec(
        key="coding_slot_track_code_weight",
        default=50,
        value_type="int",
        category="exam",
        label="Coding Track Code Slot Weight (%)",
        description="Weight of the track-specific code slot inside the overall coding round score.",
        min_val=10,
        max_val=90,
    ),
    SettingSpec(
        key="coding_sql_pool_min",
        default=14,
        value_type="int",
        category="exam",
        label="Minimum Active SQL Pool Size",
        description="Admin pool warning threshold for active shared SQL slot problems.",
        min_val=1,
        max_val=200,
    ),
    SettingSpec(
        key="coding_track_code_pool_min",
        default=12,
        value_type="int",
        category="exam",
        label="Minimum Active Track Code Pool Size",
        description="Admin pool warning threshold for active track_code slot problems per track.",
        min_val=1,
        max_val=200,
    ),
    SettingSpec(
        key="resume_mcq_chunk_size",
        default=2,
        value_type="int",
        category="llm",
        label="Resume MCQ Chunk Size",
        description="Number of MCQs requested per focused resume chunk (smaller chunks reduce timeouts and keep questions tightly anchored to one project).",
        min_val=1,
        max_val=8,
    ),
    SettingSpec(
        key="practical_mode",
        default="manual_invite",
        value_type="str",
        category="exam",
        label="Practical Round Mode",
        description="manual_invite (admin invites candidates) or auto_threshold (auto-invite at weighted score threshold).",
        allowed_values=("manual_invite", "auto_threshold"),
    ),
    SettingSpec(
        key="practical_unlock_threshold",
        default=70.0,
        value_type="float",
        category="exam",
        label="Practical Auto-Invite Threshold (%)",
        description="Weighted score percentage required to auto-invite when practical_mode is auto_threshold.",
        min_val=0.0,
        max_val=100.0,
    ),
    SettingSpec(
        key="practical_days",
        default=5,
        value_type="int",
        category="exam",
        label="Practical Invite Window (Days)",
        description="Default number of days before a practical invite token expires.",
        min_val=1,
        max_val=30,
    ),
    SettingSpec(
        key="practical_max_zip_mb",
        default=25,
        value_type="int",
        category="exam",
        label="Practical Max Source Zip (MB)",
        description="Maximum allowed upload size in MB for practical source zip archives.",
        min_val=1,
        max_val=100,
    ),
    SettingSpec(
        key="practical_max_doc_mb",
        default=10,
        value_type="int",
        category="exam",
        label="Practical Max Document (MB)",
        description="Maximum allowed upload size in MB for README, installation guide, or package files.",
        min_val=1,
        max_val=50,
    ),
    SettingSpec(
        key="practical_max_video_mb",
        default=50,
        value_type="int",
        category="exam",
        label="Practical Max Recording (MB)",
        description="Maximum allowed upload size in MB for mp4/webm session recordings.",
        min_val=1,
        max_val=200,
    ),
    SettingSpec(
        key="practical_zip_max_entries",
        default=500,
        value_type="int",
        category="exam",
        label="Practical Zip Max Entries",
        description="Maximum number of entries permitted inside an uploaded practical zip archive.",
        min_val=10,
        max_val=5000,
    ),
    SettingSpec(
        key="practical_zip_max_uncompressed_mb",
        default=100,
        value_type="int",
        category="exam",
        label="Practical Zip Max Uncompressed Size (MB)",
        description="Maximum total uncompressed size in MB allowed inside an uploaded practical zip archive.",
        min_val=5,
        max_val=500,
    ),
    SettingSpec(
        key="practical_rubric_weights",
        default=json.dumps({
            "app_creation": 5,
            "duplicate_prevention": 12,
            "assignment_notification": 10,
            "custom_lead_ui": 14,
            "record_level_access": 14,
            "secure_pdf_upload": 12,
            "rest_api": 12,
            "packaging": 10,
            "best_practices": 11,
        }),
        value_type="json",
        category="exam",
        label="Practical Rubric Weights",
        description="Per-item weights (total 100) for the 9 practical assessment rubric items.",
    ),
    SettingSpec(
        key="section_grace_seconds",
        default=0,
        value_type="int",
        category="exam",
        label="Section Deadline Grace (Seconds)",
        description="Server-side grace window in seconds after a timed section deadline before rejecting writes with 409 section_expired.",
        min_val=0,
        max_val=60,
    ),
    SettingSpec(
        key="section_sweeper_interval_seconds",
        default=30,
        value_type="int",
        category="exam",
        label="Expired Section Sweeper Interval (Seconds)",
        description="How often the background sweeper checks for expired open timed sections and locks/advances them.",
        min_val=10,
        max_val=300,
    ),
    SettingSpec(
        key="theory_grading_model",
        default="qwen2.5:7b",
        value_type="str",
        category="theory",
        label="Theory Grading Model",
        description="Ollama model used for rubric-based theory evaluation.",
    ),
    SettingSpec(
        key="theory_partial_credit",
        default=0.5,
        value_type="float",
        category="theory",
        label="Theory Partial Credit Multiplier",
        description="Fraction of key-point weight awarded when covered='partial'.",
        min_val=0.0,
        max_val=1.0,
    ),
    SettingSpec(
        key="theory_incorrect_penalty",
        default=0.25,
        value_type="float",
        category="theory",
        label="Theory Incorrect Claim Penalty",
        description="Points subtracted per confirmed incorrect claim in theory answer.",
        min_val=0.0,
        max_val=2.0,
    ),
    SettingSpec(
        key="theory_incorrect_max_penalty",
        default=0.5,
        value_type="float",
        category="theory",
        label="Theory Max Incorrect Penalty",
        description="Maximum total penalty deducted for incorrect claims on one answer.",
        min_val=0.0,
        max_val=3.0,
    ),
    SettingSpec(
        key="theory_disagreement_threshold",
        default=0.25,
        value_type="float",
        category="theory",
        label="Theory Dual-Pass Disagreement Threshold",
        description="Fraction of max_score difference between pass 1 and pass 2 that triggers needs_review.",
        min_val=0.05,
        max_val=0.80,
    ),
    SettingSpec(
        key="theory_grading_concurrency",
        default=1,
        value_type="int",
        category="theory",
        label="Theory Grading Concurrency",
        description="Max concurrent background theory grading jobs (low priority vs resume generation).",
        min_val=1,
        max_val=4,
    ),
    SettingSpec(
        key="theory_grading_timeout_seconds",
        default=45.0,
        value_type="float",
        category="theory",
        label="Theory Grading Timeout (s)",
        description="Timeout per Ollama theory grading pass.",
        min_val=10.0,
        max_val=180.0,
    ),
    SettingSpec(
        key="section_weights",
        default='{"aptitude":10.0,"theory":15.0,"technical_mcq":35.0,"coding":40.0}',
        value_type="json",
        category="scoring",
        label="Section Score Weights (%)",
        description="Weights for weighted total score: aptitude, theory, technical_mcq, coding.",
    ),
    SettingSpec(
        key="cgpa_max",
        default=10.0,
        value_type="float",
        category="validation",
        label="Max CGPA",
        description="Upper bound for CGPA validation.",
        min_val=4.0,
        max_val=10.0,
    ),
    SettingSpec(
        key="percentage_max",
        default=100.0,
        value_type="float",
        category="validation",
        label="Max Percentage",
        description="Upper bound for percentage validation.",
        min_val=50.0,
        max_val=100.0,
    ),
    SettingSpec(
        key="phone_country_prefix",
        default="+91",
        value_type="str",
        category="validation",
        label="Phone Country Prefix",
        description="Optional country code prefix accepted in registration phone validation.",
    ),
    SettingSpec(
        key="phone_digits_length",
        default=10,
        value_type="int",
        category="validation",
        label="Phone Digits Length",
        description="Required local phone digit count.",
        min_val=6,
        max_val=15,
    ),
    SettingSpec(
        key="phone_start_digits",
        default="6789",
        value_type="str",
        category="validation",
        label="Allowed Phone Start Digits",
        description="Allowed first digits for local phone numbers.",
    ),
    SettingSpec(
        key="grad_year_min_offset",
        default=-1,
        value_type="int",
        category="validation",
        label="Grad Year Min Offset",
        description="Offset from current year for earliest allowed graduation year.",
        min_val=-10,
        max_val=0,
    ),
    SettingSpec(
        key="grad_year_max_offset",
        default=6,
        value_type="int",
        category="validation",
        label="Grad Year Max Offset",
        description="Offset from current year for latest allowed graduation year.",
        min_val=1,
        max_val=15,
    ),
)

SPEC_BY_KEY: dict[str, SettingSpec] = {s.key: s for s in SETTING_SPECS}

_CACHE_LOCK = threading.Lock()
_SETTINGS_CACHE: dict[str, Any] = {}
_CACHE_LOADED = False


def invalidate_settings_cache() -> None:
    """Clear the in-memory runtime settings cache so next read reloads from DB."""
    global _CACHE_LOADED
    with _CACHE_LOCK:
        _SETTINGS_CACHE.clear()
        _CACHE_LOADED = False


def _default_from_env_or_spec(spec: SettingSpec, env_settings: Settings) -> Any:
    if hasattr(env_settings, spec.key):
        return getattr(env_settings, spec.key)
    return spec.default


def _coerce_value(spec: SettingSpec, raw: Any) -> Any:
    if spec.value_type == "int":
        val = int(float(raw))
    elif spec.value_type == "float":
        val = float(raw)
    elif spec.value_type == "bool":
        if isinstance(raw, bool):
            val = raw
        else:
            val = str(raw).strip().lower() in ("1", "true", "yes", "on")
    elif spec.value_type == "json":
        if isinstance(raw, (list, dict)):
            val = raw
        else:
            val = json.loads(str(raw))
    else:
        val = str(raw)

    if spec.min_val is not None and isinstance(val, (int, float)) and val < spec.min_val:
        raise ValueError(f"{spec.key} must be >= {spec.min_val} (got {val})")
    if spec.max_val is not None and isinstance(val, (int, float)) and val > spec.max_val:
        raise ValueError(f"{spec.key} must be <= {spec.max_val} (got {val})")
    if spec.allowed_values is not None and val not in spec.allowed_values:
        raise ValueError(f"{spec.key} must be one of {spec.allowed_values} (got {val})")
    return val


def _dynamic_json_default(spec: SettingSpec) -> Any:
    if spec.key == "aptitude_track_mix":
        from app.tracks import get_aptitude_mix_defaults

        return get_aptitude_mix_defaults()
    if spec.key == "exam_sections_config":
        from app.tracks import get_exam_sections_defaults

        return get_exam_sections_defaults()
    if spec.key == "section_weights":
        from app.sections import get_default_section_weights

        return get_default_section_weights()
    return json.loads(spec.default) if isinstance(spec.default, str) else spec.default


def merge_missing_json_keys(db: Session, spec: SettingSpec, row: AppSetting) -> list[str]:
    """Add missing top-level keys from code default into stored JSON setting without overwriting existing keys."""
    if spec.value_type != "json":
        return []
    try:
        default_obj = _dynamic_json_default(spec)
        stored_obj = json.loads(row.value_json)
        if isinstance(stored_obj, str):
            stored_obj = json.loads(stored_obj)
    except Exception:
        return []
    if not isinstance(default_obj, dict) or not isinstance(stored_obj, dict):
        return []

    repaired: list[str] = []
    for k, v in default_obj.items():
        if k not in stored_obj:
            stored_obj[k] = v
            repaired.append(k)
            logger.warning(
                "Repaired missing JSON key '%s' in stored setting '%s' from code default.",
                k,
                spec.key,
            )
    if repaired:
        row.value_json = json.dumps(stored_obj)
        db.add(
            SettingAuditLog(
                setting_key=f"{spec.key}.repair",
                old_value_json="missing_keys",
                new_value_json=json.dumps(repaired),
                changed_by="system_repair",
            )
        )
    return repaired


def get_settings_with_sources(db: Session) -> list[dict[str, Any]]:
    """Return each SettingSpec with its effective value, source (database/.env/code_default), and drift flag."""
    import os

    env_settings = get_settings()
    stored_rows = {r.key: r for r in db.query(AppSetting).all()}
    env_keys = set(os.environ.keys())
    out: list[dict[str, Any]] = []
    for spec in SETTING_SPECS:
        row = stored_rows.get(spec.key)
        default_val = spec.default
        if spec.value_type == "json" and isinstance(default_val, str):
            try:
                default_val = json.loads(default_val)
            except Exception:
                pass
        if row is not None:
            source = "database"
            try:
                eff = _coerce_value(spec, row.value_json)
            except Exception:
                eff = row.value_json
        elif spec.key.upper() in env_keys:
            source = ".env"
            eff = getattr(env_settings, spec.key, default_val)
        else:
            source = "code default"
            eff = _default_from_env_or_spec(spec, env_settings)
        if spec.value_type == "json" and isinstance(eff, str):
            try:
                eff = json.loads(eff)
            except Exception:
                pass
        out.append(
            {
                "key": spec.key,
                "label": spec.label,
                "source": source,
                "effective_value": eff,
                "default_value": default_val,
                "has_drift": eff != default_val,
            }
        )
    return out


def seed_runtime_settings(db: Session) -> int:
    """Ensure every SettingSpec exists in app_settings and repair missing JSON keys; return count inserted."""
    env_settings = get_settings()
    existing_rows = {row.key: row for row in db.query(AppSetting).all()}
    inserted = 0
    repaired_any = False
    for spec in SETTING_SPECS:
        if spec.key in existing_rows:
            if merge_missing_json_keys(db, spec, existing_rows[spec.key]):
                repaired_any = True
            continue
        default_val = _dynamic_json_default(spec) if spec.value_type == "json" else _default_from_env_or_spec(spec, env_settings)
        if spec.value_type == "json" and isinstance(default_val, str):
            try:
                default_val = json.loads(default_val)
            except Exception:
                pass
        db.add(
            AppSetting(
                key=spec.key,
                value_json=json.dumps(default_val),
                value_type=spec.value_type,
                category=spec.category,
                label=spec.label,
                description=spec.description,
                min_val=spec.min_val,
                max_val=spec.max_val,
                allowed_json=json.dumps(list(spec.allowed_values)) if spec.allowed_values else None,
                updated_by="system",
            )
        )
        inserted += 1
    if inserted or repaired_any:
        db.commit()
    invalidate_settings_cache()
    return inserted


def get_all_runtime_settings(db: Session) -> dict[str, Any]:
    """Return all runtime settings as a dictionary, using cache when warm."""
    global _CACHE_LOADED
    with _CACHE_LOCK:
        if _CACHE_LOADED and _SETTINGS_CACHE:
            return dict(_SETTINGS_CACHE)

    env_settings = get_settings()
    merged: dict[str, Any] = {
        spec.key: _default_from_env_or_spec(spec, env_settings) for spec in SETTING_SPECS
    }
    rows = db.query(AppSetting).all()
    for row in rows:
        spec = SPEC_BY_KEY.get(row.key)
        try:
            parsed = json.loads(row.value_json)
            if spec:
                parsed = _coerce_value(spec, parsed)
            merged[row.key] = parsed
        except (ValueError, TypeError, json.JSONDecodeError):
            continue

    with _CACHE_LOCK:
        _SETTINGS_CACHE.clear()
        _SETTINGS_CACHE.update(merged)
        _CACHE_LOADED = True
        return dict(_SETTINGS_CACHE)


def get_runtime_setting(db: Session, key: str, fallback: Any = None) -> Any:
    """Fetch a single runtime setting value by key."""
    all_vals = get_all_runtime_settings(db)
    if key in all_vals:
        return all_vals[key]
    return fallback


def update_runtime_settings(
    db: Session,
    updates: dict[str, Any],
    admin_username: str,
) -> list[str]:
    """Validate, persist, and audit-log runtime setting updates. Returns changed keys."""
    seed_runtime_settings(db)
    changed: list[str] = []
    now = datetime.now(timezone.utc)

    for key, raw_val in updates.items():
        spec = SPEC_BY_KEY.get(key)
        if not spec:
            continue
        new_val = _coerce_value(spec, raw_val)
        row = db.query(AppSetting).filter(AppSetting.key == key).first()
        old_json = row.value_json if row else json.dumps(spec.default)
        new_json = json.dumps(new_val)
        if old_json == new_json:
            continue

        if row:
            row.value_json = new_json
            row.updated_by = admin_username
            row.updated_at = now
        else:
            db.add(
                AppSetting(
                    key=key,
                    value_json=new_json,
                    value_type=spec.value_type,
                    category=spec.category,
                    label=spec.label,
                    description=spec.description,
                    min_val=spec.min_val,
                    max_val=spec.max_val,
                    allowed_json=json.dumps(list(spec.allowed_values)) if spec.allowed_values else None,
                    updated_by=admin_username,
                    updated_at=now,
                )
            )
        db.add(
            SettingAuditLog(
                setting_key=key,
                old_value_json=old_json,
                new_value_json=new_json,
                changed_by=admin_username,
                changed_at=now,
            )
        )
        changed.append(key)

    if changed:
        db.commit()
        invalidate_settings_cache()
    return changed


def get_frontend_config(db: Session, env_settings: Settings | None = None) -> dict[str, Any]:
    """Build the single server-provided JSON config object injected into candidate JS."""
    cfg = get_all_runtime_settings(db)
    s = env_settings or get_settings()
    return {
        "proctoring": {
            "focusGraceMs": int(cfg["focus_grace_ms"]),
            "blurVerifyMs": int(cfg["focus_blur_verify_ms"]),
            "screenshotFocusGraceMs": int(cfg["screenshot_focus_grace_ms"]),
            "warningCooldownMs": int(cfg["copy_warning_cooldown_ms"]),
            "repeatThreshold": int(cfg["copy_warning_repeat_threshold"]),
            "hideContentOnBlur": bool(cfg["hide_content_on_blur"]),
            "warningText": str(cfg["proctoring_warning_text"]),
            "repeatWarningText": str(cfg["proctoring_repeat_warning_text"]),
        },
        "coding": {
            "snapshotIdleSeconds": int(cfg["code_snapshot_idle_seconds"]),
            "largeInsertChars": int(cfg["code_snapshot_large_insert_chars"]),
            "maxCodeBytes": int(cfg["code_snapshot_max_code_bytes"]),
        },
        "validation": {
            "phonePrefix": str(cfg["phone_country_prefix"]),
            "phoneDigitsLength": int(cfg["phone_digits_length"]),
            "phoneStartDigits": str(cfg["phone_start_digits"]),
            "gradYearMinOffset": int(cfg["grad_year_min_offset"]),
            "gradYearMaxOffset": int(cfg["grad_year_max_offset"]),
            "cgpaMax": float(cfg["cgpa_max"]),
            "percentageMax": float(cfg["percentage_max"]),
            "maxResumeMb": int(s.max_resume_size_mb),
        },
    }


def get_job_model(job_key: str, db: Session | None = None) -> str:
    """Resolve the effective Ollama model for a job from runtime_settings or env config."""
    s = get_settings()
    env_map = {
        "resume_parse_model": s.resume_parse_model or s.ollama_model,
        "question_generation_model": s.question_generation_model or s.ollama_model,
        "verification_model": s.verification_model or s.ollama_model,
        "track_classification_model": s.track_classification_model or s.ollama_model,
        "embedding_model": s.embedding_model or s.ollama_embed_model,
    }
    fallback = env_map.get(job_key, s.ollama_model)
    if db is not None:
        val = str(get_runtime_setting(db, job_key) or "").strip()
        if val:
            return val
    return fallback
