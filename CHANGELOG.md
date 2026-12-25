# Changelog

All notable changes to the Internship Assessment Portal are documented in this file.

## [Admin UI Redesign] - 2026-12-18 (Phases 1-6)

### Added & Changed
- **Phase 1 (Design System & Shell)**: Added `app/static/css/tokens.css`, `app/static/css/admin.css`, self-hosted `Inter` font (`inter-variable.woff2`), vendored `Chart.js 4` & `Lucide` icons, `app/admin_nav.py`, `app/templates/admin/base.html`, `components/macros.html`, `/admin/_styleguide` (dev-only), and restyled `/admin/login`.
- **Phase 2 (Dashboard)**: Added `app/services/dashboard_view.py`, `GET /admin/api/dashboard`, `GET /admin/api/search`, `app/templates/admin/dashboard.html`, `app/static/js/admin/dashboard.js`, KPI deltas, trend/donut/bar charts, attention queue, and `round_half_up` (`section_service.py`).
- **Phase 3 (Candidates Directory)**: Added `app/services/candidate_list_service.py`, `app/templates/admin/candidates.html`, `app/static/js/admin/candidates.js`, `ON_HOLD` status, quick filter chips, server-side sorting/pagination, bulk actions with `AdminAuditLog`, and CSV reconciliation.
- **Phase 4 (Tabbed Candidate Detail)**: Added `/admin/candidates/{id}/{overview,scores,skills,code,integrity,resume,notes}` in `app/routers/admin.py`, `app/templates/admin/candidate_detail.html`, and `app/static/js/admin/candidate_detail.js`.
- **Phase 5 (Secondary Pages, Help & Error Pages)**: Extended `app/services/analytics.py`, added `app/templates/admin/analytics.html`, `help.html`, `error.html` (`403`/`404`/`500`), Jobs 10s auto-refresh (`jobs.js`), and Settings live search (`settings.js`).
- **Phase 6 (Responsive, A11y, Perf & Docs)**: Added `load_only` + pre-slice pagination for `< 300ms` p95 at 5,000 candidates, vendored `axe-core` (`app/static/vendor/axe.min.js`) with 0 serious/critical WCAG 2 AA violations across 5 widths, added `admin_ui` checks to `scripts/platform_audit.py`, removed dead old templates, and added `docs/ADMIN_UI.md`.

## [Unreleased] - 2026-12-16

### Added & Changed
- **One-Page `fixed_all_visible` MCQ Default & Proctoring Fix**: Set default `exam_mode` to `fixed_all_visible` (Alembic `a1b2c3d4e5f6`), added `#all-questions-view` scrollable list (`app/templates/mcq_exam.html`, `app/static/js/mcq_exam.js`), and fixed `mcq_exam.js` calling `window.ExamProctor.create(...)` instead of non-existent `window.initExamProctoring`.
- **Context-Aware Track Guard & Batched Resume Generation**: Added `tested_skill`, `tested_topic`, and `resume_detail_used` fields, updated `check_mcq_rules_and_keywords` so resume-context technology mentions in the stem do not block valid track questions (`app/services/track_guard.py`), and switched `mcq_generator.py` to batched structured-output prompts with `generation_attempts` logging and Admin red-banner alerts.
- **Per-Job Model Settings & Concurrency Control**: Added `resume_parse_model`, `question_generation_model`, `verification_model`, `track_classification_model`, `embedding_model`, and `ollama_concurrency_limit` in `app/config.py` and `app/services/runtime_settings.py`, plus `scripts/benchmark_models.py`, `scripts/warm_up_models.py`, and `docs/DECISIONS.md` (keeping `qwen2.5:3b` at `100% GPU` after benchmarking against split-CPU/GPU `qwen2.5:7b`; derived `resume_mcq_time_budget_seconds = 45.0`).

## [Unreleased] - 2026-12-15

### Added
- **Runtime Settings & Audit Trail (`/admin/settings`)**: DB-backed `app_settings` and `setting_audit_logs` tables with validation ranges, in-memory caching with invalidation, and a single `window.PORTAL_CONFIG` object injected into candidate pages (`app/services/runtime_settings.py`, Alembic `d4e8f9a1b2c3`).
- **Flexible Question Counts & Modes**: Configurable per-track MCQ (`10`, `12`, `15`) and coding (`2`–`4`) counts, `fixed` vs `random` count mode, proportional resume/bank splits (`10 -> 5/5`, `12 -> 6/6`, `15 -> 7/8`), and session freezing at exam start (`app/services/track_scope_service.py`, `app/services/question_selector.py`).
- **Multistage Adaptive MCQ Mode & Stage UI**: Added `multistage_adaptive` (new default), `fixed_all_visible`, and `fully_adaptive` modes with stage overviews, Mark for Review, focused `active_view_ms`, `answer_change_count`, and server-enforced stage locking (`app/services/adaptive_engine.py`, `app/static/js/mcq_exam.js`, Alembic `e5f9a2b3c4d5`).
- **Admin Coding Evaluation & Run Tracking**: Added `CodingRunLog` (`coding_run_logs`) tracking every Run/Submit click (hash, `changed_since_prev`, passed/total, error type, runtime), side-by-side `Reference solution` + `approach_notes`, expandable `Test Case Breakdown` (`test_results_json`), `No attempt (starter code unchanged)` label, and `starter_unchanged` snapshot flag (Alembic `f6a1b2c3d4e5`).
- **Integrity Calibration & Explanation Panel**: Length-based `fast_correct_hard` expected times, low single weight (`0.5`) vs repeated pattern weight (`3.0`), `PrintScreen` overlay blur deduplication (`screenshot_focus_grace_ms` + server dedup), clear `Score X (High starts above Y) | Focus lost: Zs` label, and `"How this score is calculated"` panel (`app/services/integrity.py`, `app/static/js/proctoring.js`).
- **Code Quality Guardrails**: Added `pyproject.toml` with ruff `PLR2004` magic-number checks and `tests/test_no_hardcoded_values.py`.


## [Platform Hardening] - 2026-12-16 (Phases 0-5)

### Added & Changed
- **Phase 0 (Audit & Golden Baselines)**: Added `scripts/platform_audit.py` (AST, seed, drift, capability, hygiene, and secret checks), `reports/platform_audit_baseline.md` (574 baseline findings), and `tests/test_phase0_golden_snapshots.py`.
- **Phase 1 (DB Isolation, Cleanup & Secrets)**: Added `assert_safe_database()` (`app/database.py`), `candidates.is_synthetic` (Alembic `c3d4e5f6a7b8`) with admin toggle/banner, `validate_startup_secrets()` (`app/main.py`), `scripts/cleanup_synthetic_data.py` (removed 3,000 synthetic rows from `portal.db`), and `scripts/export_project.py`.
- **Phase 2 (Settings Drift & Idempotent Seeding)**: Added `merge_missing_json_keys` and source/drift table in `/admin/settings` (`app/services/runtime_settings.py`), and hash-idempotent `seed_mcq_bank` / `seed_coding_bank` with `data/seed_manifest.json`.
- **Phase 3 (Single Track Registry)**: Created `app/tracks.py` (`TrackSpec` registry) and derived all schemas, scopes, taxonomy, guard prompts, coding selection rules, and aptitude/section defaults from it, verified with `tests/test_phase3_track_registry_contract.py` (`dummy_track` 200-exam contract).
- **Phase 4 (Sections Registry & Execution Capabilities)**: Created `app/sections.py` (with untimed `takehome` hook) and `app/execution.py` (`python`/`sql` capability enforcement), verified with `tests/test_phase4_sections_and_capabilities.py`.
- **Phase 5 (Final Proof & Docs)**: Integrated `platform_audit` into `tests/test_phase5_platform_audit.py` and non-prod startup, added `docs/PLATFORM_GUIDE.md`, and documented P1-P6 in `docs/KNOWN_ISSUES.md`.


## [Salesforce Developer Track & Practical Round] - 2026-12-18
- Added `salesforce_developer` track (`app/tracks.py`), `docs/salesforce/FACTS.md` (`F01`–`F52` + `EXT-01`–`EXT-09`), and `validate_track_topic_quotas()`.
- Added `data/salesforce/{mcq,theory,coding}.json` (93 MCQs, 32 Theory including `answer_type="code"` & unscored `profile_note`, 14 Coding including 2 SQLite), `scripts/validate_salesforce_content.py`, and `reports/salesforce_question_review.csv`.
- Added 18 Salesforce calibration cases to `scripts/calibrate_theory_grading.py` and `scripts/phase3_salesforce_resume_bench.py`.
- Added Take-Home Practical round (`practical_tasks`, `practical_invites`, `practical_submissions`, `practical_reviews`), magic-byte/zip-safe uploads (`/practical/{token}`), Admin Practical queue (`/admin/practical`), rubric review, and retention cleanup.
- Documented mentor defaults `(a)`–`(d)` and review checklist in `docs/DECISIONS.md`.


## [Bug Sweep (D1-D13)] - 2026-12-21 (Phases 0-5)
- **Phase 0 (Evidence)**: Read-only evidence report (`reports/bug_sweep/phase0_evidence.md`), before screenshots, and root-cause proof for D1-D12 across all tracks.
- **Phase 1 (Timers & Counts, D5-D6)**: Added `app/services/section_guard.py` (`409 section_expired`, sweeper, invariants), Alembic `b2c3d4e5f6a1` (unique indexes + `invariant_violations_json`), `Exam health` admin banner, `late_attempt` informational logging (`weight=0.0`), and removed unscored `profile_note` rows from Theory.
- **Phase 2 (Scoring & Explanation, D3-D4)**: Fixed `theory_max_score` inflation (`max_score <= 0` skipped), added `scripts/fix_theory_max_scores.py` (dry-run by default), improved hyphen/space tolerance in `verify_evidence_quote`, added `describe_theory_flag()`, and built the full per-answer explanation panel on the Scores tab.
- **Phase 3 (Latency & AI Questions, D1-D2)**: Split `job_queue.py` into priority-lane executors, unblocked Start Exam on `/instructions` while parsing, fixed stepper to `4 Overview`, fixed Overview AI-written score percentage, added `Resume Detail Used` column, and added `scripts/canary_resume_questions.py`.
- **Phase 4 (Admin Defects, D7-D12)**: Normalized coding `test_results` (`passed` + `"Not stored"`), added collapsible Revision History, populated Integrity `label`/`section`/`time_label` from `app/labels.py` and `app/sections.py`, removed prefilled `3` defaults on Notes, fixed `score_bar()` stray `%`, and aligned Overview cards (`align-items: start;`).
- **Phase 5 (Relapse Protection, D13)**: Added `tests/test_phase5_bug_sweep_relapse.py` across all registered tracks (unique IDs, zero wording artefacts, tab integrity checks) and updated `docs/KNOWN_ISSUES.md` and `CHANGELOG.md`.


## [.NET Developer Track & 2-Slot Coding Round] - 2026-12-21 (Phases 0-6)
- **Phase 0 (Read-Only Audit)**: Backup (`portal.db.bak.pre-dotnet-coding`), tag (`pre-dotnet-coding`), .NET/Docker feasibility check, topic quota check, and golden-diff preview.
- **Phase 1 (Blueprint, Slots, Settings & Migration)**: Added `csharp` & `apex` to `app/execution.py`, Alembic `c3d4e5f6a7b9`, slot settings (`coding_shared_timer_minutes=30`, `50/50` weights, pool minimums, `dotnet_allow_unreviewed`), 2-slot selection in `coding_service.py`, admin slot/static-review badges, and Decisions `(a)-(f)` in `docs/DECISIONS.md`.
- **Phase 2 (SQL Engine & Bank)**: Added read-only `app/services/sql_engine.py` and 14 verified shared SQLite problems (`data/seed_sql_slot.json`).
- **Phase 3 (Python-Family Banks)**: Added 36 verified from-scratch `track_code` problems (`python`: 12, `data_analyst`: 12, `ai_data_science`: 12).
- **Phase 4 (.NET Track & Content)**: Registered `dotnet_developer` in `app/tracks.py`, added `docs/dotnet/FACTS.md`, `docker/Dockerfile.dotnet-sandbox`, 66 MCQs (40 approved, 26 pending), 30 Theory items, 12 C# coding specs (`review_status="pending"`), and `reports/dotnet_question_review.csv`.
- **Phase 5 (Apex Static Review)**: Added `app/services/apex_static_review.py` and 10 verified Apex static-review problems (`data/salesforce/apex_coding.json`).
- **Phase 6 (Proof & Docs)**: Added `scripts/validate_coding_content.py`, `reports/coding_pilot_worksheet.md`, and updated `docs/KNOWN_ISSUES.md` and `CHANGELOG.md`.
