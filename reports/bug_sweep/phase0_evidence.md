# Phase 0 Bug Sweep Evidence Report

## Target Candidate: id=3004 (Ahan Sharma, track=salesforce_developer, status=COMPLETED)
- Created: `2026-12-21 05:41:02.970217` | Resume status: `READY`

## D1: Job Timeline, Concurrency & Ollama
| Job ID | Candidate | Type | Status | Enqueued | Started | Finished | Queue Wait (s) | Run (s) |
| ---: | ---: | --- | --- | --- | --- | --- | ---: | ---: |
| 9 | 3004 | `resume_parse` | `SUCCEEDED` | `2026-12-21 05:41:12.888346` | `2026-12-21 05:41:14.929900` | `2026-12-21 05:44:54.130712` | 2.04 | 219.20 |
| 10 | 3004 | `grade_theory` | `SUCCEEDED` | `2026-12-21 06:00:55.785604` | `2026-12-21 06:00:57.815558` | `2026-12-21 06:02:54.589212` | 2.03 | 116.77 |
| 11 | 3004 | `skill_report` | `SUCCEEDED` | `2026-12-21 06:17:49.908174` | `2026-12-21 06:17:51.948694` | `2026-12-21 06:18:04.170949` | 2.04 | 12.22 |

- Ollama log path: `C:\Users\Dev\AppData\Local\Ollama\server.log` (exists=True)
- Recent Ollama log lines matching load/unload/2026-12-21: `96`
  - `srv    load_model: prompt sharing between slots is disabled: single slot`
  - `slot   load_model: id  0 | task -1 | new slot, n_ctx = 4096`
  - `srv    load_model: prompt cache is enabled, size limit: 8192 MiB`
  - `srv    load_model: use `--cache-ram 0` to disable the prompt cache`
  - `srv    load_model: for more info see https://github.com/ggml-org/llama.cpp/pull/16391`
  - `srv    load_model: context checkpoints enabled, max = 32, min spacing = 8192`
  - `srv  server_run_i: model loaded`
  - `time=2026-12-21T11:49:19.783+05:30 level=INFO source=llama_server.go:1557 msg="llama-server started in 6.31 seconds"`
  - `time=2026-12-21T11:49:19.783+05:30 level=INFO source=images.go:431 msg="template selection" model=registry.ollama.ai/library/qwen2.5:7b selected=go_template renderer="" parser="" g`
  - `time=2026-12-21T11:49:19.783+05:30 level=INFO source=sched.go:803 msg="loaded runners" count=1`
  - `time=2026-12-21T11:49:19.783+05:30 level=INFO source=llama_server.go:1490 msg="waiting for llama-server to start responding"`
  - `time=2026-12-21T11:49:19.784+05:30 level=INFO source=llama_server.go:1557 msg="llama-server started in 6.31 seconds"`

## D2: Resume MCQ Generation & Provenance (12 Technical MCQs)
- `mcq_generation_report_json`: `{"requested": 6, "generated": 5, "fallback": 0, "rejected": {"schema_or_timeout": 0, "skill_mapping": 0, "missing_detail": 0, "ambiguity": 0, "guard": 0, "duplicate": 7, "verification": 0}, "status": "OK", "reason": "", "started_at": "2026-12-21T05:42:46.150831+00:00", "finished_at": "2026-12-21T05:44:54.122390+00:00", "duration_ms": 127987.8, "phase_timings_ms": {"generation_ms": 51921.0, "cheap_checks_ms": 40.6, "embeddings_ms": 67487.9, "batched_verification_ms": 7659.3, "total_ms": 127201.6}, "opened_before_generation_finished": false, "fallback_question_ids": [], "min_required": 5}`
- `generation_attempts` count: **12**
  - Attempt id=10 num=1 strategy=`project_batch` parse_ok=`True` accepted=False duration_ms=3811 reason=`duplicate` created=`2026-12-21 05:44:01.784835`
  - Attempt id=11 num=2 strategy=`project_batch` parse_ok=`True` accepted=False duration_ms=3811 reason=`duplicate` created=`2026-12-21 05:44:01.786826`
  - Attempt id=12 num=3 strategy=`project_batch` parse_ok=`True` accepted=False duration_ms=3811 reason=`duplicate` created=`2026-12-21 05:44:01.786826`
  - Attempt id=13 num=4 strategy=`project_batch` parse_ok=`True` accepted=False duration_ms=3811 reason=`duplicate` created=`2026-12-21 05:44:01.786826`
  - Attempt id=14 num=5 strategy=`project_batch` parse_ok=`True` accepted=False duration_ms=3811 reason=`duplicate` created=`2026-12-21 05:44:01.786826`
  - Attempt id=15 num=6 strategy=`project_batch` parse_ok=`True` accepted=True duration_ms=3811 reason=`` created=`2026-12-21 05:44:05.840210`
  - Attempt id=16 num=7 strategy=`project_batch` parse_ok=`True` accepted=True duration_ms=3811 reason=`` created=`2026-12-21 05:44:05.872630`
  - Attempt id=17 num=8 strategy=`project_batch` parse_ok=`True` accepted=True duration_ms=3811 reason=`` created=`2026-12-21 05:44:05.885550`
  - Attempt id=18 num=9 strategy=`skills_batch` parse_ok=`True` accepted=False duration_ms=5358 reason=`duplicate` created=`2026-12-21 05:44:50.483275`
  - Attempt id=19 num=10 strategy=`skills_batch` parse_ok=`True` accepted=False duration_ms=5358 reason=`duplicate` created=`2026-12-21 05:44:50.484275`
  - Attempt id=20 num=11 strategy=`skills_batch` parse_ok=`True` accepted=True duration_ms=5358 reason=`` created=`2026-12-21 05:44:54.091180`
  - Attempt id=21 num=12 strategy=`skills_batch` parse_ok=`True` accepted=True duration_ms=5358 reason=`` created=`2026-12-21 05:44:54.107125`

| # | CM_ID | Q_ID | source_type | Resume Match | Max Bank Jaccard | Text (truncated) |
| ---: | ---: | ---: | --- | --- | ---: | --- |
| 1 | 36045 | 360 | `bank` / `bank` | ['apex'] | 0.31 | What Apex test coverage is required for a production deployment? |
| 2 | 36046 | 402 | `resume` / `resume` | ['account', 'bulk', 'contact', 'deduplication'] | 0.22 | In the context of your Bulk-Safe Lead & Contact Deduplication Engine project, why do you u |
| 3 | 36047 | 406 | `resume` / `resume` | ['account', 'flow'] | 0.17 | In a Salesforce project, you need to handle a scenario where a user tries to insert a dupl |
| 4 | 36048 | 363 | `bank` / `bank` | ['apex'] | 0.22 | Which asynchronous Apex type is designed to process very large record sets in chunks? |
| 5 | 36049 | 405 | `resume` / `resume` | ['contact', 'integration', 'soql', 'sosl'] | 0.13 | When preparing data for a Salesforce integration project, which of the following is the be |
| 6 | 36050 | 339 | `bank` / `bank` | ['flow'] | 0.22 | Which Flow type is designed to guide a user through interactive screens and inputs? |
| 7 | 36051 | 393 | `bank` / `bank` | ['lead', 'lwc'] | 0.22 | In an LWC `lightning-datatable` displaying Leads, which attributes support client or serve |
| 8 | 36052 | 318 | `bank` / `bank` | [] | 0.20 | How does a Master-Detail relationship differ from a Lookup relationship? |
| 9 | 36053 | 316 | `bank` / `bank` | [] | 0.38 | What is a Salesforce sandbox used for? |
| 10 | 36054 | 403 | `resume` / `resume` | ['apex', 'lead', 'lwc'] | 0.26 | For your Lead LWC datatable project, which @wire annotation would you use to fetch data fr |
| 11 | 36055 | 404 | `resume` / `resume` | ['lead', 'lwc'] | 0.19 | Which evaluation metric would be best to use when assessing the performance of your Lead L |
| 12 | 36056 | 336 | `bank` / `bank` | [] | 0.32 | What is the secure way to hide a sensitive field from certain users in Salesforce? |

## D3, D4, D5, D6: Theory Rows, Arithmetic, and Deadlines
- `ExamSession.theory_target_count`: `5`
- `ExamSession.theory_score`: `4.02` | `theory_max_score`: `15.0`
- `ExamSession.theory_started_at`: `2026-12-21 05:45:56.702953` | `theory_deadline_at`: `2026-12-21 06:00:56.702953` | `theory_submitted_at`: `2026-12-21 06:00:55.761686`
- Total `CandidateTheoryAnswer` rows: **7**

| # | AnsID | QID | is_scored | answer_type | status | pass1 | pass2 | final_score | max_score | flags | updated_at | submitted_at |
| ---: | ---: | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | --- | --- | --- |
| 1 | 18 | 113 | `True` | `text` | `graded` | 0.65 | 0.7 | 0.68 | 1.0 | `["fabricated_quote"]` | `2026-12-21 06:39:55.583928` | `2026-12-21 06:00:55.761686` |
| 2 | 19 | 110 | `True` | `text` | `graded` | 0.62 | 0.62 | 0.62 | 1.0 | `[]` | `2026-12-21 06:01:54.916500` | `2026-12-21 06:00:55.761686` |
| 3 | 20 | 104 | `True` | `text` | `graded` | 1.0 | 1.0 | 1.0 | 1.0 | `[]` | `2026-12-21 06:02:14.808812` | `2026-12-21 06:00:55.761686` |
| 4 | 21 | 102 | `True` | `text` | `graded` | 0.55 | 0.08 | 0.32 | 1.0 | `["pass_disagreement"]` | `2026-12-21 06:47:06.114804` | `2026-12-21 06:00:55.761686` |
| 5 | 22 | 118 | `True` | `text` | `needs_review` | 0.65 | 0.65 | 0.65 | 1.0 | `["fabricated_quote"]` | `2026-12-21 06:02:54.568952` | `2026-12-21 06:00:55.761686` |
| 6 | 23 | 121 | `False` | `profile_note` | `graded` | None | None | 0.0 | 0.0 | `None` | `2026-12-21 06:00:55.778605` | `2026-12-21 06:00:55.761686` |
| 7 | 24 | 122 | `False` | `profile_note` | `graded` | None | None | 0.0 | 0.0 | `None` | `2026-12-21 06:00:55.778605` | `2026-12-21 06:00:55.761686` |

- Recomputed sum of scored `final_score`: **3.2700** / **5.0000** (65.40%)

## D7, D8, D9: Coding Submissions, Test Results & Problem 3 Replay
### Problem 1: `Case-Insensitive Palindrome Check (Apex Logic in Python)` (id=67, type=`python`, concept=`sf_palindrome_ignore_case`)
- Stored: `hidden_passed=6`, `hidden_total=6`, `score_percent=100.0`, `runs=2`, `snapshots=1`
- `test_results_json` (first 400 chars): `[{"case_number": 1, "visibility": "sample", "input": "RaceCar", "expected_output": "YES", "actual_output": "YES", "status": "pass", "runtime_ms": 360, "memory_mb": 256, "error_message": ""}, {"case_number": 2, "visibility": "sample", "input": "Apex", "expected_output": "NO", "actual_output": "NO", "status": "pass", "runtime_ms": 398, "memory_mb": 256, "error_message": ""}, {"case_number": 3, "visi`
### Problem 2: `Remove Duplicates Preserving Order (Apex Set/List Logic in Python)` (id=68, type=`python`, concept=`sf_dedup_preserve_order`)
- Stored: `hidden_passed=5`, `hidden_total=5`, `score_percent=100.0`, `runs=2`, `snapshots=1`
- `test_results_json` (first 400 chars): `[{"case_number": 1, "visibility": "sample", "input": "a b a c b d", "expected_output": "a b c d", "actual_output": "a b c d", "status": "pass", "runtime_ms": 343, "memory_mb": 256, "error_message": ""}, {"case_number": 2, "visibility": "sample", "input": "1 1 1", "expected_output": "1", "actual_output": "1", "status": "pass", "runtime_ms": 375, "memory_mb": 256, "error_message": ""}, {"case_number`
### Problem 3: `Lead Batch Validation & Duplicate Email Report (Apex Logic in Python)` (id=75, type=`python`, concept=`sf_lead_validation_dedupe`)
- Stored: `hidden_passed=0`, `hidden_total=5`, `score_percent=0.0`, `runs=7`, `snapshots=7`
- `test_results_json` (first 400 chars): `[{"case_number": 1, "visibility": "sample", "input": "[{\"id\":\"L1\",\"lead_source\":\"Web\",\"phone\":\"\",\"email\":\"a@x.com\"},{\"id\":\"L2\",\"lead_source\":\"Web\",\"phone\":\"999\",\"email\":\"a@x.com\"},{\"id\":\"L3\",\"lead_source\":\"Phone\",\"phone\":null,\"email\":\"A@X.COM\"}]", "expected_output": "L1:MISSING_PHONE\nL2:VALID\nL3:DUPLICATE_EMAIL", "actual_output": "", "status": "error`
- **Replay in real DockerSandboxRunner (7 cases):**
| Case | Input (trunc) | Expected | Candidate Actual | Cand Status | Ref Actual | Ref Status |
| ---: | --- | --- | --- | --- | --- | --- |
| 1 | `[{"id":"L1","lead_source":"Web","phone":"","e` | `L1:MISSING_PHONE
L2:VALID
L3:D` | `` | `TIMEOUT` (Execution timed out after 5 seconds.) | `L1:MISSING_PHONE
L2:VALID
L3:D` | `OK` |
| 2 | `[{"id":"L1","lead_source":"Referral","phone":` | `L1:VALID` | `` | `RUNTIME_ERROR` (Traceback (most recent call last):
  Fil) | `L1:VALID` | `OK` |
| 3 | `[{"id":"1","lead_source":"Web","phone":null,"` | `1:MISSING_PHONE` | `` | `RUNTIME_ERROR` (Traceback (most recent call last):
  Fil) | `1:MISSING_PHONE` | `OK` |
| 4 | `[{"id":"1","lead_source":"Web","phone":"   ",` | `1:MISSING_PHONE` | `` | `RUNTIME_ERROR` (Traceback (most recent call last):
  Fil) | `1:MISSING_PHONE` | `OK` |
| 5 | `[{"id":"1","lead_source":"Partner","phone":nu` | `1:VALID
2:DUPLICATE_EMAIL` | `` | `RUNTIME_ERROR` (Traceback (most recent call last):
  Fil) | `1:VALID
2:DUPLICATE_EMAIL` | `OK` |
| 6 | `[]` | `` | `` | `RUNTIME_ERROR` (Traceback (most recent call last):
  Fil) | `` | `OK` |
| 7 | `[{"id":"1","lead_source":"Web","phone":"111",` | `1:VALID
2:VALID` | `` | `RUNTIME_ERROR` (Traceback (most recent call last):
  Fil) | `1:VALID
2:VALID` | `OK` |

## D10: Raw Integrity Events (`tab_switch_events`)
- Total events: **8**
| ID | round_name | event_type | duration_ms | occurred_at | details |
| ---: | --- | --- | ---: | --- | --- |
| 4 | `mcq` | `focus_lost` | 2467 | `2026-12-21 05:44:12.042916` | `Duration: 2.47s; Section: question_1` |
| 5 | `mcq` | `focus_lost` | 1006 | `2026-12-21 05:44:14.470207` | `Duration: 1.01s; Section: question_1` |
| 6 | `mcq` | `focus_lost` | 5426 | `2026-12-21 05:44:22.833422` | `Duration: 5.43s; Section: question_1` |
| 7 | `mcq` | `focus_lost` | 1648 | `2026-12-21 05:44:26.414107` | `Duration: 1.65s; Section: question_1` |
| 8 | `mcq` | `rapid_answer` | 2476 | `2026-12-21 06:02:03.033912` | `Answered 150-char question in 2.5s (expected >= 3.0s)` |
| 9 | `mcq` | `rapid_answer` | 2189 | `2026-12-21 06:02:34.653464` | `Answered 83-char question in 2.2s (expected >= 3.0s)` |
| 10 | `mcq` | `rapid_answer` | 2274 | `2026-12-21 06:03:05.719507` | `Answered 111-char question in 2.3s (expected >= 3.0s)` |
| 11 | `mcq` | `rapid_answer` | 2752 | `2026-12-21 06:03:08.469735` | `Answered 82-char question in 2.8s (expected >= 3.0s)` |

## Other-Track Comparison Exams
- `python`: id=3002 synthetic=False status=`COMPLETED` theory_rows=5 theory_score=16.75/25.0
- `data_analyst`: No candidate found in portal.db
- `ai_data_science`: No candidate found in portal.db
