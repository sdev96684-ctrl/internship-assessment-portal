# System Invariants

These invariants must hold for every assessment session and are enforced at database, service, and API boundaries.

| ID | Invariant | Enforcement Points |
| :--- | :--- | :--- |
| **I1** | An exam has exactly `N` MCQs and the configured number of coding problems (`session.mcq_target_count`, `session.coding_target_count`). | `build_exam_plan()`, `check_invariants()`, `ExamSession` frozen counts |
| **I2** | No repeated `question_id`, canonical normalized text hash, or near-duplicate within an exam. | DB `UniqueConstraint(candidate_id, question_id)`, canonical hash unique index, `EmbeddingDeduplicator`, `check_invariants()` |
| **I3** | Counts per source (`resume_generated`, `resume_linked_bank`, `standard_bank`) add up to `N`, and resume slots are filled and labelled honestly without copying bank rows. | `build_exam_plan()`, `check_invariants()`, Admin score breakdown |
| **I4** | Every question belongs to the candidate's track (`track_guard`) or is a valid resume-linked question mapped to a track skill. | `check_mcq_guard()`, `validate_mcq_exam_assembly()`, `check_invariants()` |
| **I5** | Candidate responses, HTML templates, and static JS never expose `correct_index`, `explanation`, difficulty labels, `reference_solution`, scores, code history, run logs, or integrity data. | `CandidateMCQView`, `CandidateCodingProblemView`, `test_phase7_exam_blueprint_stress.py`, `test_phase4_coding_eval_and_runs.py` |
| **I6** | In staged modes, a later stage cannot be fetched or answered before the earlier stage is locked. | `GET /api/mcq/state?stage=...` (`403`), `POST /api/mcq/answer` (`403`) |
| **I7** | Every scoring denominator and timer comes from the session's stored counts (`ExamSession`), never hard-coded numbers. | `grader.py`, `track_scope_service.py`, `mcq_exam.js`, `test_no_hardcoded_values.py` |
| **I8** | Coding `starter_code` never contains `reference_solution`. | `check_coding_rules_and_keywords()`, `test_phase7_exam_blueprint_stress.py` |
