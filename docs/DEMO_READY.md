# Demo Readiness & Operations Guide

## Pre-Demo Startup Steps
1. Ensure Docker Desktop is running (for the code execution sandbox).
2. Ensure Ollama is running (`ollama serve`) with both `qwen2.5:3b` and `nomic-embed-text` pulled.
3. Warm up the active models before candidates connect:
   ```powershell
   .\.venv\Scripts\python.exe scripts/warm_up_models.py
   ```
   Confirm both `qwen2.5:3b` (`2.2 GB`, `100% GPU`) and `nomic-embed-text:latest` (`336 MB`, `100% GPU`) stay resident via:
   ```powershell
   ollama ps
   ```
4. Start the FastAPI server:
   ```powershell
   .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
   ```
5. Open:
   - Candidate Portal: `http://127.0.0.1:8000/`
   - Admin Dashboard: `http://127.0.0.1:8000/admin`

## Active Configuration
- **Models:** `qwen2.5:3b` for all 4 LLM jobs (`resume_parse_model`, `question_generation_model`, `verification_model`, `track_classification_model`) and `nomic-embed-text` for `embedding_model` (both stay resident at `100% GPU`).
- **Duplicate Check:** Template-stripped batched embeddings (`/api/embed`) with separate thresholds from the 60-pair evaluation (`data/duplicate_eval_pairs.json`):
  - `generated_similarity_threshold = 0.57` (100% precision, 100% recall, 0% false-duplicate on generated pairs)
  - `similarity_threshold = 0.70` (93.3% precision, 93.3% recall, 6.7% false-duplicate on bank pairs; bank pools >= 35 unique per track)
- **MCQ Mode:** `fixed_all_visible` (all `N` questions rendered on one scrollable page).
- **Budget & Generation Prompt:** `resume_mcq_time_budget_seconds = 40.0` (default kept; `70.0` recommended based on sweep), `resume_mcq_overgen_count = 8`, `resume_mcq_temperature = 0.5`, `ollama_concurrency_limit = 1`, angle-assigned batched prompt (`resume_mcq_angles`: 8 distinct engineering angles).

## Known Limits (Measured on Warm Runs)
- **Angle-Assigned Prompt + Temperature Sweep (5 resumes x 3 warm runs each, `budget=40.0s`):**
  - `temp=0.2`: `mean_acc=1.67/5`, `overall_med=2.0/5`, `dup_rate=23.2%`, `med_time=43.52s`
  - `temp=0.5` (**selected**): `mean_acc=1.80/5`, `overall_med=2.0/5`, `dup_rate=25.7%`, `med_time=44.12s` (`normal_ai_ds` `3.0/5`, `normal_data_analyst` `2.0/5`, `ai_resume_on_python` `2.0/5`, `single_project` `2.0/5`, `real_python` `0.0/5`)
  - `temp=0.7`: `mean_acc=1.33/5`, `overall_med=1.0/5`, `dup_rate=17.4%`, `med_time=42.83s`
- **Budget Sweep at `temp=0.5` (5 resumes, default kept at `40.0s`):**
  - `40s`: `med_acc=2.0/5`, `mean_acc=2.20/5`, `med_prep=41.86s`
  - `55s`: `med_acc=2.0/5`, `mean_acc=1.60/5`, `med_prep=50.47s`
  - `70s` (**recommended**): `med_acc=3.0/5`, `mean_acc=2.80/5`, `med_prep=48.24s` (`real_python` `4/5`, `normal_ai_ds` `4/5`, `normal_data_analyst` `3/5`, `single_project` `3/5`, `ai_resume_on_python` `0/5`)
- **Playwright Stability:** `test_playwright_full_exam_zero_false_focus_events` passed **20/20** consecutive runs (`12m20s`) with zero `net::ERR_ABORTED` errors.
- `qwen2.5:7b` was benchmarked and rejected under the Section 4 rule because it runs split `16%/84% CPU/GPU` (~45–53s/batch).

## Rollback Commands
- Roll back to before angle-assigned prompt (`pre-angles`) or previous release (`demo-ready-final`):
  ```powershell
  git reset --hard pre-angles
  # or
  git reset --hard demo-ready-final
  ```
- Roll back to before final fix (`pre-final-fix`) or `demo-ready-2026-12-16`:
  ```powershell
  git reset --hard pre-final-fix
  # or
  git reset --hard demo-ready-2026-12-16
  ```
- Roll back to before duplicate/GPU/ambiguity fixes:
  ```powershell
  git reset --hard pre-dedup-fix
  ```
- Roll back to pre-model-change + restore `portal.db`:
  ```powershell
  git reset --hard pre-model-change
  Copy-Item portal.db.bak.pre-model-change portal.db -Force
  ```
