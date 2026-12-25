# Platform Architecture & Extension Guide

## 1. How to Add a Track
All track metadata, capabilities, coding selection rules, scope defaults, taxonomy, topic aliases, resume skill hints, guidance, aptitude mix, and section defaults live in **`app/tracks.py`**.
1. Add a new `register_track(TrackSpec(...))` entry in `app/tracks.py`.
2. Add curated seed items for that track in `data/seed_mcq.json`, `data/seed_coding.json`, and `app/services/theory_service.py` (or a dedicated seed file).
3. Restart the application: `seed_track_scopes`, `seed_skill_taxonomy`, and `seed_runtime_settings` (`merge_missing_json_keys`) automatically populate the database and repair `aptitude_track_mix` / `exam_sections_config`.
4. Run `.\.venv\Scripts\python.exe scripts/platform_audit.py` and `.\.venv\Scripts\pytest.exe tests/test_phase3_track_registry_contract.py`.

## 2. How to Add a Section
All exam sections and post-exam stages live in **`app/sections.py`**.
1. Add a `register_section(SectionSpec(...))` entry with `key`, `label`, `url`, `kind` (`timed_mcq`, `timed_written`, `timed_coding`, or `takehome`), `weight_key`, `default_weight`, `in_weighted_total`, `default_count`, `default_minutes_per_question`, and `order`.
2. Implement the section route/template (or use `/exam/takehome/{section_key}` for untimed `takehome` stages).
3. `merge_missing_json_keys` and `app/services/section_service.py` automatically include the new section in `exam_sections_config`, `section_weights`, and navigation (`get_next_section_url`).

## 3. How to Add Seed Data
- `seed_mcq_bank` (`app/services/question_selector.py`) and `seed_coding_bank` (`app/services/coding_service.py`) are **hash-idempotent**: they insert any missing items by `(track, normalized_hash)` and skip existing items without overwriting or duplicating.
- `seed_aptitude_questions` and `seed_theory_questions` are likewise hash-idempotent.
- Simply append new items to `data/seed_mcq.json` or `data/seed_coding.json` (listed in `data/seed_manifest.json`) and restart the app.

## 4. Settings Precedence
Settings resolve in strict order: **`database` (`app_settings`) > `.env` > `code default` (`SettingSpec` / `app/config.py`)**.
- At startup, `seed_runtime_settings` inserts missing top-level keys and runs `merge_missing_json_keys` to add missing per-track or per-section keys into stored JSON settings without overwriting existing values.
- View effective sources and drift in `/admin/settings` under **Effective Settings Precedence & Drift**.


## How to Add a Label, a Status, a Skill, or a Score Row

### 1. Adding a Label or Status
1. Add the enum/key -> human-readable string mapping in `app/labels.py` (e.g. `ADMIN_STATUS_LABELS`, `EXAM_STATUS_LABELS`, `GENERATION_STATUS_LABELS`, `SOURCE_TYPE_LABELS`).
2. Never render raw `snake_case`, `ALL_CAPS`, or ISO timestamps directly in HR-facing templates; always pass through `humanize_enum()`, `format_duration_seconds()`, or `format_timestamp()` inside `app/services/admin_view.py`.
3. Update `tests/test_phase4_admin_ui_relapse.py` (`test_every_registered_enum_has_non_empty_label`) if you add a new label dictionary.

### 2. Adding a Skill
1. Add `(canonical_name, description)` to the track's `taxonomy` list in `app/tracks.py`, and add any resume term aliases to `resume_skill_aliases` and seed tag aliases to `skill_tag_aliases`.
2. Ensure all seed items (`mcq_questions`, `theory_questions`, `coding_problems`) use the canonical skill name or an alias in `skill_tag_aliases` — `canonicalize_skill_name(..., strict=True)` and `scripts/platform_audit.py` (`_check_skill_tags`) will fail on unknown or duplicate tags.
3. Track coverage is derived automatically from active questions/problems by `get_track_assessed_skills()`.

### 3. Adding a Score Row
1. Compute the section percentage and weight contribution inside `compute_weighted_total()` (`app/services/section_service.py`) and expose it on `ScoreCardView` (`app/services/admin_view.py`).
2. Add the section to `weighted_breakdown` so the reconciliation check (`abs(sum(contributions) - weighted_total) <= 0.1`) automatically verifies that all parts add up to the displayed total.
3. Never compute percentages or totals inside Jinja2 templates (`admin_candidate_detail.html`).


## Salesforce Developer Track & Practical Round
- **Track Registry:** `salesforce_developer` is registered in `app/tracks.py` with 9 topics, 7 taxonomy skills, `coding_capabilities=("python", "sql")`, and 2 formatted few-shot `good_examples`.
- **Content Banks & Review:** `data/salesforce/{mcq,theory,coding}.json` loaded via `data/seed_manifest.json`. External items (`review_status="pending"`) remain excluded until approved in `/admin/questions` (or `salesforce_allow_unreviewed = true`). Validate with `scripts/validate_salesforce_content.py`.
- **Practical Round:** Registered in `app/sections.py` (`kind="takehome"`, `in_weighted_total=False`, `invite_only=True`). See `docs/DECISIONS.md` for mentor defaults `(a)`–`(d)`.
