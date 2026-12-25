# Stability Sweep — Phase 4 Final Report

Completed across all 5 registered tracks: `python`, `data_analyst`, `ai_data_science`, `salesforce_developer`, `dotnet_developer`.

## Defect Resolution Summary (`S1`–`S6`)

| ID | Severity | Area | Status | Resolution / Tag |
|---|---|---|---|---|
| **S1** | Blocker | P1 / Aptitude & Sections | **Fixed** | Added `app/services/pool_health.py` (`evaluate_pool_health`, `is_track_selectable`), `503` hold page `section_hold.html` (auto-retry), and `GET /admin/pool-health`. Tag: `phase-1-stability-pool-health` (`ec7f974`). |
| **S2** | Blocker | P2 / Answer Saving (DB Locks) | **Fixed** | Enabled SQLite `WAL` mode, `busy_timeout=15000`, `synchronous=NORMAL` in `app/database.py` (and switched live `portal.db` to `wal`), plus separate `aptitude_answer` rate-limit bucket. Tag: `phase-2-stability-save-resilience` (`95b8959`). |
| **S3** | Blocker | P2 / Client Save Resilience | **Fixed** | Added `_postAnswerWithRetry` (`0/400/1200/2500 ms` backoff), `localStorage` queue, live status text, and `beforeunload` warning in `app/static/js/mcq_exam.js`. Tag: `phase-2-stability-save-resilience` (`95b8959`). |
| **S4** | Major | P3 / Candidate Detail Charts | **Fixed** | Added Chart.js `<canvas>` + declarative `<script type="application/json">` blocks for **Score by Section** (`#section-score-chart`) and **Skill Profile** (`#skill-profile-chart`) in `app/templates/admin/candidate_detail.html`, keeping accessible CSS fallback bars. Fixed duplicate-ID regex in `tests/test_phase5_bug_sweep_relapse.py`. Tag: `phase-3-stability-charts` (`a9f3014`). |
| **S5** | Minor | Legacy Python Pool (15 L1–L3) | **Documented (Unmodified)** | Left active pending mentor approval so no pool changes occur silently. `python` has 12 new L4–L5 (`102..113`) + 15 legacy L1–L3 (`1, 2, 3, 13–19, 35–39`). Other tracks currently have: `data_analyst` 12 L4 + 15 L2–L3; `ai_data_science` 11 L4 + 31 L1–L3; `salesforce_developer` 10 L4 Apex + 14 L1–L3; `dotnet_developer` 12 L4 C#; shared SQL pool 14 (9× L4 + 5× L5). |
| **S6** | Minor | Platform Audit (`capabilities`) | **Fixed** | `scripts/platform_audit.py` had a stale hardcoded `SUPPORTED_PROBLEM_TYPES = {"python", "sql"}` instead of deriving from `app/execution.py` (`python`, `sql`, `csharp`, `apex`). Importing the single source of truth reduced audit findings from **22 -> 0** across all 11 checks. |

## Platform Audit Result (`scripts/platform_audit.py`)

```text
=== PLATFORM AUDIT SUMMARY ===
  track_literals      : 0
  section_literals    : 0
  seed_loaders        : 0
  settings_drift      : 0
  capabilities        : 0
  data_hygiene        : 0
  insecure_defaults   : 0
  skill_tags          : 0
  admin_ui            : 0
  topic_quotas        : 0
  salesforce_content  : 0
  TOTAL FINDINGS      : 0
```

## Historic Exams Left Unmodified in `portal.db`

Per the release rules, no historic scores or answers were rewritten silently:
- Candidate `3003` (`salesforce_developer`): `TH 7/5` (historic unscored profile notes).
- Candidate `3004` (`salesforce_developer`): `TH 7/5` (historic unscored profile notes).
- Candidate `3006` (`dotnet_developer`): `APT 0/5` (taken prior to migration `d4e5f6a7b8c0`).
- Clean historic exams: `3001`, `3002`, `3007` (`COD 2/2`).

## Release Tags & Rollback

- Baseline: `pre-stability-sweep` (`e4173c5`), backup `portal.db.bak.pre-stability-sweep`
- Phase 1: `phase-1-stability-pool-health` (`ec7f974`)
- Phase 2: `phase-2-stability-save-resilience` (`95b8959`)
- Phase 3: `phase-3-stability-charts` (`a9f3014`)
- Phase 4: `phase-4-stability-final`
