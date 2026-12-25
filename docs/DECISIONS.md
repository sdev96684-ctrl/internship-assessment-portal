# Architectural & Mentor Decisions (`docs/DECISIONS.md`)

All decisions below are implemented as configurable defaults behind runtime settings (`app/services/runtime_settings.py`) so they can be changed without code edits.

## Salesforce Developer Track & Practical Round Defaults
- **(a) Sandbox execution for coding problems (`python` / `sqlite`):**
  - The isolated Docker sandbox executes Python (`python`) and SQLite (`sql`) only (`app/execution.py`).
  - DOCX coding items 43–50, 52, and 39 are implemented as Python-logic problems testing the exact same algorithmic/bulkification/null-safety logic; DOCX items 38 and 51 are implemented as SQLite relational queries testing `LEFT JOIN`/`GROUP BY` and `NOT IN` NULL-safety.
  - Original Apex/SOQL reference snippets are stored in `approach_notes` (admin-only, never sent to candidates).
- **(b) Written SOQL & Apex trigger items:**
  - Stored in `theory_questions` with `answer_type = "code"` and `max_chars = 2000` (`theory_code_max_chars` setting), rendered with a monospaced input, and graded via the existing dual-pass LLM rubric + HR override workflow.
- **(c) Unscored profile notes (DOCX 40 & 41) & debugging attitude (DOCX 42):**
  - DOCX 40 and 41 are stored with `is_scored = false` and `answer_type = "profile_note"`, excluded from `theory_max_score` and LLM grading, and shown to HR.
  - DOCX 42 is rubric-graded (`is_scored = true`).
- **(d) Take-home Practical Round gating & scoring:**
  - Registered in `app/sections.py` as `kind = "takehome"`, `in_weighted_total = False`, `invite_only = True`.
  - Controlled by `practical_mode` (`"manual_invite"` default, or `"auto_threshold"` with `practical_unlock_threshold = 70.0`), `practical_days = 5`, and `practical_rubric_weights` (9 rubric items totaling 100%).
  - Never LLM-graded; evaluated by human mentors/admins with full audit logging.

## Mentor Review Checklist
- [ ] Confirm decisions **(a)–(d)** above (or adjust `practical_mode`, `practical_unlock_threshold`, `practical_days`, `practical_rubric_weights` in `/admin/settings`).
- [ ] Review the 27 `pending` external MCQs in `reports/salesforce_question_review.csv` (`source_fact = external:...`) and approve vetted items in `/admin/questions` (until approved, `salesforce_allow_unreviewed = false` excludes them from exams).


## .NET Developer Track & 2-Problem Coding Round Defaults
- **(a) Two-slot coding blueprint & shared timer:** Every track assigns exactly **2** coding problems per exam: slot `sql` (shared pool) and slot `track_code` (candidate's track), under one shared timer (`coding_shared_timer_minutes = 30`, allowed range `25–30`). Default slot weights inside coding are `50/50` (`coding_slot_sql_weight = 50`, `coding_slot_track_code_weight = 50`). Overall coding section weight is unchanged.
- **(b) From scratch:** Code editors start empty (no function skeleton or starter logic). Statements specify input/output contracts, sample data, and constraints. The SQL editor starts empty with a schema panel.
- **(c) No puzzle-style problems:** Validators reject puzzle tropes (palindrome, FizzBuzz, factorial, two-sum, Fibonacci, reverse string, prime). Realistic tasks target difficulty `4–5`, estimated `10–12` min (SQL) and `15–18` min (code).
- **(d) Execution languages:** `python`, `data_analyst`, and `ai_data_science` use Python; `dotnet_developer` uses C# (.NET 8 SDK sandbox, offline compile + run); `salesforce_developer` uses Apex reviewed statically (`static_review`, provisional until HR review).
- **(e) SQL dialect:** SQLite (window functions and CTEs available); stated explicitly in every prompt.
- **(f) Historic coding problems:** Old coding problems remain in the database with `is_active = false` (nothing deleted) so historic results stay viewable.

## .NET Mentor Review Checklist
- [ ] Confirm decisions **(a)–(f)** above (or adjust `coding_shared_timer_minutes`, `coding_slot_sql_weight`, `coding_slot_track_code_weight` in `/admin/settings`).
- [ ] Review external `pending` .NET items in `reports/dotnet_question_review.csv` once Phase 4 lands (`dotnet_allow_unreviewed = false` by default).
