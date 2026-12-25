# Known Issues and Regression Log

This document records every real bug investigated and fixed in the Internship Assessment Portal so none of these regressions can return.

---

## 1.1 Zero Resume-Based MCQs and Single Extracted Skill

- **Symptom:** Admin Candidate Detail showed `MCQ (Resume-Based) 0 / 0 (0%)` for a `python` track candidate whose resume described Agentic AI and LLM projects (`LangChain`, `LangGraph`, `FastAPI`, `PostgreSQL`, `Redis`, `Docker`), and `Skills` listed only `python`.
- **Root Cause:**
  1. `_merge_parsed_resumes()` in `app/services/resume_parser.py` only copied `item.skills` and ignored `project.technologies_used` and experience/project text aliases.
  2. When a resume had 2+ off-track AI/ML projects on the `python` track, `generate_resume_mcqs()` never fell through to skill-based prompts (`if len(chosen_projects) >= 2:`) and every project MCQ referencing forbidden ML/framework terms was rejected by the Track Guard.
  3. `prepare_candidate_mcqs()` silently fell back to 100% standard bank questions with `0` resume-linked questions and no generation report.
- **Fix:**
  - Merged `skills`, `projects[].technologies_used`, and known skill aliases (`sklearn` -> `Scikit-learn`, etc.) in `_merge_parsed_resumes()`.
  - Added a 3-stage retry ladder: (1) track-anchored project MCQs -> (2) track-relevant resume skill MCQs -> (3) resume-linked bank fallback (`source_type="resume_fallback"`) enforcing `mcq_min_resume_questions` (default `5`).
  - Added `Candidate.mcq_generation_report_json` and Admin Detail reporting (`Resume questions: X of Y generated, Z fallback`).
- **Regression Test:** `tests/test_phase2_regression_resume_and_proxy.py::test_zero_resume_mcq_and_skill_merge_regression`

---

## 1.3 Resume Review Raw JSON Screen and Ngrok Reverse Proxy Incident

- **Symptom:**
  1. Opening the portal via `https://...ngrok-free.dev` on a network blocking `cdn.ngrok.com` produced a blank white screen (`ERR_NGROK_6024`), and `app/main.py` lacked `ProxyHeadersMiddleware` for `X-Forwarded-Proto` / `X-Forwarded-Host`.
  2. Low-confidence resume parsing sent candidates to `/resume/review`, which displayed a raw JSON `<textarea>` and highlighted Step 3 (`Track`) instead of Step 2 (`Resume`).
- **Root Cause:**
  1. `uvicorn` without `ProxyHeadersMiddleware` does not trust `X-Forwarded-Proto` / `X-Forwarded-Host` headers behind a TLS-terminating proxy.
  2. `compute_resume_confidence()` used exact substring checks, penalizing reworded project titles, and `resume_review.html` exposed raw JSON with `current_step=3`.
- **Fix:**
  - Added `ProxyHeadersMiddleware(trusted_hosts="*")` in `app/main.py`.
  - Added fuzzy matching (`_fuzzy_match_in_text`) in `compute_resume_confidence()`.
  - Redesigned `resume_review.html` as "Confirm your resume details" (`current_step=2`, editable skill tags, project cards, zero raw JSON).
- **Regression Test:** `tests/test_phase2_regression_resume_and_proxy.py::test_resume_confirm_ui_and_proxy_headers_regression`

---

## 1.4 Repeated Questions (MCQ and Coding)

- **Symptom:** Candidates received duplicate MCQs or repeated coding problems within an exam or across consecutive attempts with the same email/phone.
- **Root Cause:**
  1. `CandidateMCQ` and `CandidateCodingProblem` lacked database-level `UniqueConstraint`s on `(candidate_id, question_id)` and `(candidate_id, problem_id)`.
  2. Bank selection did not track or exclude question/problem IDs previously served to the same candidate's `email`/`phone`, nor did `prepare_candidate_mcqs()` run a final uniqueness assertion before marking `exam_status = "READY"`.
  3. Hard-coded `12` / `3` counts were not snapshotted onto `ExamSession` per track blueprint.
- **Fix:**
  - Added `UniqueConstraint("candidate_id", "question_id", name="uq_candidate_mcq_question")` on `CandidateMCQ` and `UniqueConstraint("candidate_id", "problem_id", name="uq_candidate_coding_problem")` on `CandidateCodingProblem`.
  - Added `_get_prior_candidate_question_ids()` and `_get_prior_candidate_problem_ids()` to rotate away from items previously served to the same `email`/`phone`, plus final uniqueness assertion before `READY`.
  - Added `audit_question_banks()` and `scripts/audit_banks.py` to flag exact/near duplicates and small pools.
  - Added per-track `mcq_count` (`10..15`) and `coding_count` (`2..4`) on `TrackScope`, snapshotted onto `ExamSession` at start, with a coding Problem Overview List screen (`not_started` / `in_progress` / `submitted`).
- **Regression Test:** `tests/test_phase3_no_repeats_and_blueprint.py`

---

## 1.2 False Integrity Signals

- **Symptom:** A candidate who stayed on the exam screen the entire time without switching tabs saw `visibility_hidden: 4, window_blur: 2, rapid_answer: 1` (`Moderate`, 7 signals) on the admin detail page.
- **Root Cause:**
  1. `mcq_exam.js` and `coding_exam.js` registered separate `visibilitychange` and `window.blur` listeners, double-counting one focus change as two signals.
  2. Page navigation/unload (`submit_mcq_exam` -> `/exam/coding`, `finishAssessment` -> `/complete`), startup transitions, modal dialogs, and internal DOM focus changes (e.g., CodeMirror editor) triggered transient `blur`/`visibilitychange` events without suppression or duration checks.
  3. `rapid_answer` triggered on short 1-line questions without checking stem length or auto-advance.
- **Fix:**
  - Created shared [proctoring.js](file:///C:/Users/Dev/OneDrive/Desktop/Internship_portal/app/static/js/proctoring.js) (`window.ExamProctor.create`) with single-registration guard, 2s startup/UI-action grace periods, `beforeunload`/`pagehide`/submit navigation suppression, 150ms blur verification, and merged `focus_lost` events carrying `duration_ms` and raw diagnostic metadata.
  - Added `duration_ms`, `raw_meta_json`, and `is_suppressed` to `TabSwitchEvent`, gated logging to active exam clock states (`MCQ_IN_PROGRESS` / `CODING_IN_PROGRESS`), weighted `< 1000ms` losses at `0.25` in `compute_integrity_indicator()`, and added an Integrity Timeline with durations to `admin_candidate_detail.html`.
  - Gated `rapid_answer` by `rapid_answer_min_chars` (60 chars) and `not is_auto_advance`.
- **Regression Test:** `tests/test_phase4_integrity_signals.py` (including Playwright zero-false-event and real-tab-switch tests)

---

## 1.5 Start Exam Is Slow After the Resume Step

- **Symptom:** Starting the exam could stall or wait on embedding generation and cold-started Ollama models.
- **Root Cause:**
  1. `EmbeddingDeduplicator.is_duplicate_and_add()` called `OllamaClient.embed()` and `upsert()` for every bank MCQ on every exam instead of reusing cached vectors in persistent ChromaDB.
  2. `OllamaClient` did not send `keep_alive`, and there was no startup warm-up for Ollama models or bank embeddings.
  3. `/api/candidate/status` and `/instructions` lacked explicit stage names and progress percentages while background preparation ran.
- **Fix:**
  - Cached bank MCQ embeddings in persistent ChromaDB (`_collection.get(ids=[doc_id], include=["embeddings"])`) and added `precompute_bank_embeddings()` + non-blocking startup `OllamaClient().warmup()` in `app/main.py`.
  - Added `ollama_keep_alive` (`"10m"`), `ollama_warmup_on_startup`, and `start_exam_budget_seconds` (`2.0`) in `app/config.py`, plus `[TIMING]` logs per stage.
  - Added `stage_label` and `progress_percent` to `/api/candidate/status` and a live `#prep-progress-bar` on `instructions.html`.
- **Regression Test:** `tests/test_phase8_start_exam_speed.py`

---

## 2.1 Admin Coding Starter Unchanged Label, Reference Solution, Test Table & Run Counts

- **Symptom:** Admin Candidate Detail labeled untouched starter code submissions as `Wrong / Failed` with `no_intermediate_steps`, lacked side-by-side reference solutions and per-test breakdowns, and did not record repeated `Run Sample Cases` clicks when code was unchanged.
- **Root Cause:**
  1. `admin_candidate_detail.html` showed `Wrong / Failed` for any 0% submission regardless of whether `submitted_code` matched `starter_code`.
  2. `code_history.py` set `flag_no_intermediate_steps = True` whenever `total_cnt <= 2` and `token_count >= 25`, even for unchanged starter code.
  3. `evaluate_and_save_submission()` did not persist per-test outputs/runtimes, and `/api/coding/run` relied only on `record_code_snapshot()` which skipped unchanged hashes.
- **Fix:**
  - Added `flag_starter_unchanged`, `No attempt (starter code unchanged)` label, side-by-side `Reference solution` + `approach_notes`, and expandable `Test Case Breakdown` (`test_results_json`).
  - Added `CodingRunLog` (`coding_run_logs`) recording every Run and Submit click (hash, `changed_since_prev`, passed/total, error type, execution time) with configurable `coding_min_seconds_between_runs`, `coding_max_runs_per_problem`, `coding_allow_resubmit`, and `coding_submission_policy`.
- **Regression Test:** `tests/test_phase4_coding_eval_and_runs.py`

---

## 2.2 Hard-Coded Settings, Flexible Counts (10 / 12 / 15), and Multistage MCQ Modes

- **Symptom:** Exams still defaulted to `12` questions with `6/6` splits, business numbers/texts lived in JS and services, and candidates saw one MCQ at a time with `"Select an option to unlock the next question."`.
- **Root Cause:**
  1. Runtime settings had no DB-backed Admin UI/cache, `question_selector.py` used `min(mcq_resume_count, total_target)` instead of proportional scaling, and `proctoring.js` had inline thresholds and warning text.
  2. `exam_mode` defaulted to one-at-a-time `"adaptive"` without stage overview or mark-for-review.
- **Fix:**
  - Added `app_settings` + `setting_audit_logs`, `/admin/settings`, `window.PORTAL_CONFIG`, `pyproject.toml` (`PLR2004`), and proportional splits (`10 -> 5/5`, `12 -> 6/6`, `15 -> 7/8`) frozen onto `ExamSession` at start.
  - Added `multistage_adaptive` (default) and `fixed_all_visible` modes with stage overview, mark-for-review, focused `active_view_ms`, `answer_change_count`, and strict stage-lock `403` enforcement.
- **Regression Test:** `tests/test_no_hardcoded_values.py`, `tests/test_phase2_settings_and_counts.py`, `tests/test_phase3_mcq_modes.py`

---

## 2.3 Integrity Indicator Calibration (`0.5s away`, `fast_correct_hard`, `PrintScreen` Double-Count)

- **Symptom:** Admin Candidate Detail showed `High Review Needed (5 signals, score 10.25, 0.5s away)` from two `fast_correct_hard` events (`3.0` each), two `PrintScreen` events, and one `0.54s` `focus_lost` triggered by the OS capture overlay.
- **Root Cause:**
  1. `admin_candidate_detail.html` rendered `{{ total_focus_lost_sec }}s away` instead of a clear score threshold label.
  2. `fast_correct_hard` used a flat 5s threshold and full `3.0` weight on every single occurrence regardless of question length.
  3. `PrintScreen` / `Meta+Shift+S` in `proctoring.js` did not set a short grace window for the OS capture overlay.
- **Fix:**
  - Replaced `"s away"` with `Score X (High starts above Y) | Focus lost: Zs` and added the `"How this score is calculated"` breakdown panel.
  - Computed `fast_correct_hard` expected time from question length (`reading_chars_per_second`, `fast_hard_base_seconds`), weighted isolated occurrences at `0.5` and repeated patterns (`>= 3`) at `3.0`.
  - Added `screenshotFocusGraceMs` in `proctoring.js` and server-side overlap deduplication in `integrity.py`.
- **Regression Test:** `tests/test_phase5_integrity_calibration.py`


---

## P1. Scattered Track Literals & Silent Fallback to `python`
- **Symptom:** Adding a 4th track required editing >12 files (`constants.py`, `schemas/candidate.py`, `track_guard.py`, `track_scope_service.py`, `skill_service.py`, `mcq_generator.py`, `coding_service.py`, `runtime_settings.py`, etc.), and unknown tracks in `mcq_generator.py` silently fell back to `"python"`.
- **Root Cause:** Track keys, scopes, taxonomy, aliases, coding selection branches, and guidance were duplicated across modules instead of coming from a single registry.
- **Class of Bug:** Configuration fragmentation / implicit fallback.
- **Fix:** Created `app/tracks.py` (`TrackSpec` registry), derived all schemas/services/defaults from it, replaced coding `if track == ...` branches with declarative `coding_rules`, and raised `ValueError` on unknown tracks.
- **Regression Test:** `tests/test_phase3_track_registry_contract.py` (`test_add_a_track_contract_dummy_track`, `test_unknown_track_raises_and_never_falls_back_to_python`).

## P2. Early-Return Seeders Blocked New Bank Items
- **Symptom:** Adding new questions to `data/seed_mcq.json` or `data/seed_coding.json` did nothing on an existing database.
- **Root Cause:** `seed_mcq_bank` and `seed_coding_bank` returned `0` immediately whenever `count() > 0`.
- **Class of Bug:** Non-idempotent initialization.
- **Fix:** Replaced early returns with `(track, normalized_hash)` deduplicated upserts and added `data/seed_manifest.json`.
- **Regression Test:** `tests/test_phase2_drift_and_seeding.py` (`test_idempotent_mcq_and_coding_seeders_load_new_items_into_populated_db`).

## P3. Stored JSON Settings Drift (`app_settings` Missing Newer Keys)
- **Symptom:** Stored JSON settings (`aptitude_track_mix`, `exam_sections_config`, `section_weights`) could miss newer track or section keys, silently producing empty mixes.
- **Root Cause:** `seed_runtime_settings` only inserted missing top-level keys and double-encoded JSON string defaults.
- **Class of Bug:** Schema/config drift across upgrades.
- **Fix:** Added `merge_missing_json_keys` (plus dynamic defaults from `app/tracks.py` and `app/sections.py`), fixed JSON encoding, and added source/drift visibility in `/admin/settings`.
- **Regression Test:** `tests/test_phase2_drift_and_seeding.py` (`test_merge_missing_json_keys_repairs_deleted_track_entry`).

## P4. Unvalidated Sandbox `problem_type`
- **Symptom:** Coding problems with an unsupported `problem_type` fell through `if problem_type == "sql": ... else: run_python(...)` and were executed as Python.
- **Root Cause:** No central capability registry declared supported `problem_type`s or validated them per track.
- **Class of Bug:** Missing capability validation / unsafe fallback.
- **Fix:** Created `app/execution.py` (`SUPPORTED_PROBLEM_TYPES`, `validate_problem_type_for_track`, `get_execution_mode`) enforced in `seed_coding_bank`, `track_guard.py`, and `coding_service.py` (with safe generic error for candidates).
- **Regression Test:** `tests/test_phase4_sections_and_capabilities.py` (`test_execution_capabilities_reject_unsupported_problem_types`).

## P5. Hard-Coded 4-Section Keys
- **Symptom:** Section keys (`aptitude`, `theory`, `technical_mcq`, `coding`), URLs, and weights were duplicated in `section_service.py` and `runtime_settings.py`, blocking post-exam stages.
- **Root Cause:** No central `SectionSpec` registry existed.
- **Class of Bug:** Hard-coded enum/routing duplication.
- **Fix:** Created `app/sections.py` (`SectionSpec` registry) with support for untimed `takehome` stages excluded from timers and `weighted_total`, plus `/exam/takehome/{section_key}`.
- **Regression Test:** `tests/test_phase4_sections_and_capabilities.py` (`test_takehome_section_contract`).

## P6. Synthetic Data Pollution, Missing DB Guard & Exposed Secrets
- **Symptom:** `portal.db` contained 3,000 synthetic candidates (`@t.com`, `S_*`) inflating `times_served` and admin views; `.gitignore` missed `.env` and `portal.db`; `config.py` allowed insecure defaults in non-dev mode.
- **Root Cause:** Stress scripts imported `SessionLocal` without an isolated DB guard, and no `is_synthetic` flag or non-dev secret check existed.
- **Class of Bug:** Environment isolation & secret hygiene.
- **Fix:** Added `assert_safe_database()` (`app/database.py`), `candidates.is_synthetic` (`c3d4e5f6a7b8`), `validate_startup_secrets()` (`app/main.py`), `scripts/cleanup_synthetic_data.py` (cleaned 3,000 rows from `portal.db`), `scripts/export_project.py`, and updated `.gitignore`.
- **Regression Test:** `tests/test_phase1_hygiene_and_secrets.py`


---

## U1–U9: Admin Candidate Detail Accuracy, Labels, and Layout

### U1. Bank Fallback Questions Labelled as "MCQ (Resume-Based)"
- **Symptom:** Score card showed `MCQ (Resume-Based) 5 / 5 (100.0%)` when `resume_generated == 0` and `resume_linked_bank == 5`, contradicting the red zero-LLM alert.
- **Root Cause:** `admin_candidate_detail.html` displayed `session.mcq_resume_score / session.mcq_resume_total` (which pools both `resume` and `resume_fallback` rows) under the label `"MCQ (Resume-Based)"`.
- **Class of Bug:** Misleading aggregation / UI label mismatch.
- **Fix & Prevention:** `ScoreCardView` in `app/services/admin_view.py` counts `resume_ai`, `resume_fallback`, and `standard_bank` separately with distinct labels (`"Written from the resume by AI"`, `"Resume-linked from the question bank (fallback)"`, `"Standard bank"`), tested by `tests/test_phase2_admin_view.py` and `tests/test_phase4_admin_ui_relapse.py`.

### U2. Duplicate Skill Rows Differing Only by Case (`Python` vs `python`)
- **Symptom:** Skill Profile showed both `Python (16 evidence) 100% strong` and `python (5 evidence) 62% developing`.
- **Root Cause:** `theory_questions.skill` stored lowercase `"python"` while `skill_taxonomy` stored `"Python"`, and `compute_candidate_skill_scores()` bucketed strings without canonicalization.
- **Class of Bug:** Missing canonical normalization at ingestion and aggregation.
- **Fix & Prevention:** Added `canonicalize_skill_name()` in `app/services/skill_service.py` (enforced at seed/save time and in `skill_gap.py`), Alembic migration `d4e5f6a7b8c9`, and `_check_skill_tags` in `scripts/platform_audit.py`. Tested by `tests/test_phase1_skill_correctness.py`.

### U3. Unassessed Track Skill (`SQL` on `python`) Blamed as "Claimed, Not Demonstrated"
- **Symptom:** Every Python-track candidate listing SQL showed `SQL (0 evidence) insufficient_evidence` and `"Claimed on Resume, Not Strongly Demonstrated: SQL"`.
- **Root Cause:** `python` taxonomy includes `SQL`, while `python` track scope forbids SQL, and `skill_gap.py` did not check whether a taxonomy skill is actually assessed in that track.
- **Class of Bug:** Taxonomy vs. assessed-coverage mismatch.
- **Fix & Prevention:** Derived `get_track_assessed_skills()` from active questions/problems; unassessed skills are marked `not_assessed` (`"Not assessed in this track"`) and placed in `listed_not_assessed`, never `claimed_not_demonstrated`. Tested by `tests/test_phase1_skill_correctness.py`.

### U4. AI Summary Mentions "Aptitude Skills in Their Resume" and Exact-Matches Topic Names
- **Symptom:** Narrative stated `"the candidate has not demonstrated aptitude skills in their resume"` and listed `Data Structures`, `Algorithms`, `OOP and Functions`, and `Aptitude` as `"Demonstrated Strong, Not Listed on Resume"`.
- **Root Cause:** `Aptitude` was included in resume comparison, taxonomy topic names lacked resume aliases (`lists`, `oop`, `fastapi`, etc.), and LLM narrative output had no post-validation.
- **Class of Bug:** Unvalidated LLM output + missing domain exclusion/aliasing.
- **Fix & Prevention:** Excluded `Aptitude` from resume signals, added `get_resume_skill_aliases()` in `app/tracks.py`, and added `_validate_narrative()` rejecting banned Aptitude phrases and unknown skill names. Tested by `tests/test_phase1_skill_correctness.py`.

### U5. Aptitude Score Discrepancy (`60.0%` vs `71.4%`)
- **Symptom:** Aptitude appeared as `3 / 5 (60.0%)` in the Score card and `71.4%` in the Skill Profile with no explanation.
- **Root Cause:** Section score is unweighted (`3/5`), while `skill_gap.py` weights MCQs by `difficulty_level` (`1..5`), and the UI showed no label or tooltip.
- **Class of Bug:** Unexplained metric definition difference.
- **Fix & Prevention:** Tagged `Aptitude` with `is_difficulty_weighted=True` and rendered `"Aptitude (difficulty-weighted)"` with an explanatory tooltip in `admin_candidate_detail.html`.

### U6 & U7. Raw Enums, ISO Timestamps, and Technical Diagnostics in HR Score Card
- **Symptom:** Raw `PARTIAL_FALLBACK`, `FIXED_ALL_VISIBLE`, `PENDING`, `COMPLETED`, `python`, ISO timestamps, `phase_timings_ms`, and a red Ollama alert appeared in the main HR Score card.
- **Root Cause:** Templates rendered raw DB columns and JSON report fields directly without a view-model layer or label registry.
- **Class of Bug:** Missing presentation/view-model boundary.
- **Fix & Prevention:** Added `app/labels.py` + `CandidateDetailView` (`app/services/admin_view.py`), replaced the fallback red alert with an amber plain-language notice linking to `#generation-diagnostics`, and isolated all technical fields into `<details id="generation-diagnostics">`. Tested by `tests/test_phase2_admin_view.py` and `tests/test_phase4_admin_ui_relapse.py`.

### U8. Missing Aptitude and Theory Durations in "Time Taken"
- **Symptom:** Profile `Time Taken` showed only `MCQ` and `Coding`.
- **Root Cause:** `admin.py` only computed durations for MCQ and Coding.
- **Class of Bug:** Incomplete view-model coverage across sections.
- **Fix & Prevention:** `TimeTakenView` in `app/services/admin_view.py` formats `Aptitude`, `Theory`, `MCQ`, `Coding`, and `Total` (`"X min Y s"` or `"Not recorded"`).

### U9. Weighted Total Duplicated Across Endpoints and Templates
- **Symptom:** Score percentages were recomputed in `section_service.py`, `admin.py` list/CSV, and Jinja `{% set %}` blocks, with no visible contribution breakdown.
- **Root Cause:** Lack of a single view model shared by list, CSV, and detail.
- **Class of Bug:** Duplicated business arithmetic in presentation layers.
- **Fix & Prevention:** `CandidateListRowView` and `CandidateDetailView` both read `compute_weighted_total()`, render a per-section contribution table, and run an automatic reconciliation check (`<= 0.1%` tolerance). Tested by `tests/test_phase4_admin_ui_relapse.py`.

---

## Admin UI Redesign (Phases 1-6)

### R1. Half-Up Rounding Mismatch (`91.05` -> `91.0` instead of `91.1`)
- **Symptom:** Python's built-in `round(91.05, 1)` used round-half-to-even (`91.0`) while HR expected standard half-up rounding (`91.1`).
- **Root Cause:** Built-in `round()` in `compute_weighted_total()` (`app/services/section_service.py`).
- **Fix & Prevention:** Added `round_half_up()` using `decimal.Decimal(..., ROUND_HALF_UP)` and verified in `tests/test_phase2_dashboard_view.py`.

### R2. 5,000-Candidate List Latency (`487ms` -> `< 300ms`)
- **Symptom:** `/admin/candidates?page=1` took `487ms` p95 with 5,000 candidates because it hydrated full ORM rows and built 5,000 `CandidateListRowView` Pydantic models before paginating.
- **Root Cause:** View-model construction and settings lookups ran for all rows prior to slicing the visible page.
- **Fix & Prevention:** Added `load_only(...)` projections, pre-fetched `weights` / `display_tz`, and sliced `[start:end]` before `build_candidate_list_row_view()` in `app/services/candidate_list_service.py`, verified by `tests/test_phase6_redesign_proof.py` (`p95 < 300ms`).

### R3. WCAG AA Contrast & Mobile Drawer Accessibility
- **Symptom:** `axe-core` flagged `.notif-badge` (`#EF4444`), `--color-primary` (`#2F6BFF` with white text), `progress_bar` missing `aria-label`, and collapsed sidebar `<a>` links missing `aria-label` at `390px`.
- **Root Cause:** Primary button / badge tokens were slightly below 4.5:1 on `#FFFFFF`, and icon/hidden-label controls lacked `aria-label`.
- **Fix & Prevention:** Darkened `--color-primary` to `#2459E6` (`tokens.css`), switched `.notif-badge` to `var(--color-danger-text)`, and added `aria-label`s to `progress_bar` and sidebar links, verified with zero serious/critical `axe-core` violations at `1440px` and `390px` in `tests/test_phase6_redesign_proof.py`.


## Salesforce Track & Practical Round
- **Topic-cap feasibility & validator:** Tracks with `< 8` topics or topic shares exceeding `mcq_max_per_topic` trigger "Rebuilding" during exam assembly; `validate_track_topic_quotas()` in `app/tracks.py` and `scripts/platform_audit.py` now enforce feasibility at load/audit time.
- **Practical upload hardening:** Renamed executables, zip bombs, symlinks, and path-traversal entries are rejected by magic-byte and `zipfile` metadata inspection without extracting archives (`app/services/practical_service.py`).


---

## Bug Sweep (D1-D13, Phases 0-5)

### D1. Start Exam Blocked by Resume Parsing & Stepper Highlight
- **Symptom:** `/instructions` disabled `#start-exam-btn` while `resume_status="PARSING"` and highlighted `4 Aptitude`.
- **Root Cause:** Single shared `ThreadPoolExecutor` allowed long jobs to starve parsing; `instructions.html` and `/exam/start` required `READY`; stepper lacked an `Overview` step.
- **Fix & Prevention:** Dedicated priority lanes in `app/services/job_queue.py`, early Start Exam enabled for `UPLOADED`/`PARSING`/`READY`/`FALLBACK`/`FAILED`, and `stepper_steps` putting `4 Overview` on `/instructions`. Tested by `tests/test_phase3_bug_sweep_latency_ai.py`.

### D2. Missing Score on AI-Written MCQ Row & Resume Detail Visibility
- **Symptom:** Overview omitted percentage on `"Written from the resume by AI"` and Scores omitted the resume detail used.
- **Root Cause:** Template omitted `view.scores.resume_ai_pct` and `mcq_details` lacked `resume_detail_used`.
- **Fix & Prevention:** Rendered `resume_ai_pct` (or `N/A`), added `Resume Detail Used` column, and added `scripts/canary_resume_questions.py`. Tested by `tests/test_phase3_bug_sweep_latency_ai.py`.

### D3 & D4. Theory Grading Explanation & `theory_max_score` Inflation
- **Symptom:** `fabricated_quote` / `pass_disagreement` unexplained; candidate `3004` showed `4.02 / 15.0 (26.8%)` instead of `4.02 / 5.0 (80.4%)`.
- **Root Cause:** `float(ans.max_score or 5.0)` converted `0.0` (unscored `profile_note` rows) to `5.0`; `verify_evidence_quote` failed on hyphen/space variance.
- **Fix & Prevention:** `recompute_session_theory_totals` skips `max_score <= 0` and uses `is not None`; added `scripts/fix_theory_max_scores.py` (dry-run by default), `THEORY_FLAG_LABELS`/`THEORY_FLAG_DESCRIPTIONS`, and full key-point explanation panel with collapsed technical details. Tested by `tests/test_phase2_bug_sweep_scoring.py` (including 500 random exams).

### D5 & D6. Extra Theory Rows & Post-Deadline Writes
- **Symptom:** 7 theory rows served vs frozen 5; late writes accepted after timer end.
- **Root Cause:** `prepare_candidate_theory` appended unscored `profile_note` rows; endpoints lacked a unified server-side guard.
- **Fix & Prevention:** Removed unscored rows from `prepare_candidate_theory`; added `app/services/section_guard.py` (`409 section_expired`, sweeper thread, `invariant_violations_json`, Exam health banner, unique DB indexes in Alembic `b2c3d4e5f6a1`). Tested by `tests/test_phase1_bug_sweep_timers_counts.py`.

### D7-D12. Admin Candidate Detail Defects
- **Symptom:** Code rows showed `Fail` when header said `Passed 7 of 7`; revision history missing; Integrity cells empty; Notes prefilled `3`; stray `(Weight 10.0% (+ 10.0)%)` and `(4 evidence%)`; stretched Score card.
- **Root Cause:** Template checked `tr.passed` vs `status == "pass"`; `integrity.py` lacked `label`/`section`/`time_label`; `score_bar` macro unconditionally appended `%`.
- **Fix & Prevention:** Canonical `TestResult` dict with `"Not stored"`, collapsible Revision History, `INTEGRITY_EVENT_LABELS` + `SECTION_LABELS` derived from `app/sections.py`, unset Notes inputs, fixed `score_bar()`, and `align-items: start;`. Tested by `tests/test_phase4_bug_sweep_admin_pages.py` and `tests/test_phase5_bug_sweep_relapse.py`.


---

## .NET Developer Track & 2-Slot Coding Round (Phases 0-6)
- **Two-slot coding selection & scoring:** Shared `sql` slot + per-track `track_code` slot under one `25-30` min shared timer (`coding_shared_timer_minutes=30`, `50/50` slot weights). Legacy problems stay inactive (`is_active=false`) when promoted; new banks are validated by `scripts/validate_coding_content.py`.
- **SQL safety & determinism:** `app/services/sql_engine.py` enforces read-only authorizer, single `SELECT`/`WITH` validation, 3 s progress-handler timeout, NULL-aware/numeric-tolerance comparison, and row caps.
- **C# sandbox status:** `docker/Dockerfile.dotnet-sandbox` provides the offline non-root .NET 8 SDK image. `data/dotnet/coding.json` stays `review_status="pending"` until reference solutions are compiled & benchmarked inside Docker Desktop.
- **Apex static review:** `app/services/apex_static_review.py` performs deterministic structural checks (bulkification, SOQL/DML outside loops, null safety, `addError`, handler separation) and always marks submissions `provisional=True`, `needs_hr_review=True`.
