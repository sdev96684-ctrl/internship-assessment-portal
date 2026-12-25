# Stability Sweep — Phase 0 Baseline Evidence Report

Generated: 2026-12-23 (read-only audit against `portal.db`, HEAD `e4173c5`, tag `pre-stability-sweep`, backup `portal.db.bak.pre-stability-sweep`).

## a) Traceability Matrix

| Initiative | Status | Proof / Tag | Remaining Gap |
|---|---|---|---|
| **Bug Sweep D1–D13** | Done | `phase-5-bug-sweep-final` (`ab02cf6`) | D12 bar charts replaced with CSS bars (addressed in P3 below) |
| **Admin UI Redesign** | Done | `admin-redesign-final` | Candidate Detail Skill Profile / Score by Section lack Chart.js `<canvas>` |
| **Salesforce Track + Practical** | Done | `phase-5-salesforce-final` (`bf7b8d5`) + `phase-5-apex-static-review` (`2f0cc7f`) | Apex UI static-review panel polish |
| **.NET Developer Track** | Done | `phase-4-dotnet-track-content` (`67b4b23`), `phase-6b-dotnet-docker-verified` (`0ba5a71`), `phase-6e-banks-wired` (`53cfbe4`), `phase-6f-aptitude-and-2slot-fix` (`e4173c5`) | 26 external MCQs pending mentor approval |
| **2-Problem Coding Round** | Done | `phase-1-dotnet-coding-slots` (`81c750f`), `phase-2-sql-engine-bank` (`0c4bbad`), `phase-3-python-family-banks` (`bc760ef`), `phase-6f-aptitude-and-2slot-fix` (`e4173c5`) | Legacy L1–L3 Python problems still `is_active=1` |
| **Chunked Resume MCQ Gen** | Done | `phase-6d-chunking-tuned` (`11a330f`, live canary `22/24` across 4 tracks) | — |
| **SQLite WAL & Save Resilience** | Missing | `PRAGMA journal_mode` = `delete` | Needs WAL, busy timeout retry, client queue/retry, idempotency |
| **Track Enable Gate & Pool Health** | Missing | — | No hold page or `/admin/pool-health` page |

## b) Data Forensics (`portal.db`)

### Exam Sessions (Served vs Frozen Counts)
| Candidate | Name | Track | APT | TH | MCQ | COD | Flags |
|---:|---|---|---:|---:|---:|---:|---|
| `3001` | Spencer Johnson | `python` | 5/5 | 5/5 | 12/12 | 3/3 | — |
| `3002` | Dev Soni | `python` | 5/5 | 5/5 | 12/12 | 3/3 | — |
| `3003` | Aarav Sharma | `salesforce_developer` | 5/5 | **7/5** | 0/12 | 0/3 | `TH 7!=5` (historic unscored profile notes) |
| `3004` | Ahan Sharma | `salesforce_developer` | 5/5 | **7/5** | 12/12 | 3/3 | `TH 7!=5` (historic unscored profile notes) |
| `3006` | Rohan Mehta | `dotnet_developer` | **0/5** | 5/5 | 12/12 | 3/3 | `APT 0!=5` (pre-`d4e5f6a7b8c0` migration) |
| `3007` | Mihir solanki | `ai_data_science` | 5/5 | 5/5 | 12/12 | 2/2 | — |

### Pool Sizes After Migration `d4e5f6a7b8c0`
| Track | APT | TH (scored) | MCQ (approved/pending) | Track Code (active, non-SQL) |
|---|---:|---:|---:|---:|
| `ai_data_science` | 65 | 30 | 40 / 80 | 42 |
| `data_analyst` | 65 | 30 | 40 / 20 | 21 |
| `dotnet_developer` | 65 | 30 | 40 / 30 | 12 |
| `python` | 65 | 30 | 40 / 24 | 27 |
| `salesforce_developer` | 65 | 30 | 93 / 8 | 22 |
| **Shared SQL Slot** | — | — | — | **14** active |

### SQLite Pragmas
- `journal_mode`: **`delete`** (should be **`wal`** in development to eliminate reader/writer lock errors with background jobs)
- `busy_timeout`: `5000` ms

### CSRF & Answer Saving
- `app/templates/base.html` injects `X-CSRF-Token` via a global `window.fetch` wrapper (line 79).
- `app/static/js/mcq_exam.js` has **no retry/backoff**, **no `localStorage` queue**, **no idempotency key/sequence number**, **no pre-submit reconciliation**, and **no `beforeunload` unsaved warning**.

## c) Numbered Defect List (`S1`–`S6`)

| ID | Severity | Area | Root Cause / Evidence |
|---|---|---|---|
| **S1** | Blocker | P1 / Aptitude & Sections | No pool-readiness hold page, track-enable gate, or admin Pool Health page (allowed `dotnet_developer` candidate `3006` to open Aptitude with `0/5`). |
| **S2** | Blocker | P2 / Answer Saving | SQLite uses `journal_mode=delete` instead of `WAL`, causing lock contention with background jobs during autosave. |
| **S3** | Blocker | P2 / Client Save Resilience | `mcq_exam.js` shows `"Error saving"` and drops failed saves silently — no retry/backoff, no `localStorage` queue, no idempotency key, no pre-submit reconciliation, no `beforeunload` guard. |
| **S4** | Major | P3 / Candidate Detail Charts | `candidate_detail.html` renders **0 `<canvas>` charts** for **Score by Section** and **Skill Profile** (still CSS `score_bar()` lines). |
| **S5** | Minor | Legacy Python Pool | 15 legacy L1–L3 puzzle Python problems remain `is_active=1` in `portal.db` alongside the 12 new L4–L5 problems. |
| **S6** | Minor | Admin Startup Audit | `Platform audit` logged 22 findings after wiring new banks (pending allowlist/golden snapshot reconciliation). |
