# Internship Assessment Portal

An enterprise technical assessment portal for evaluating internship applicants across three tracks (**Python Developer**, **Data Analyst**, and **AI and Data Science**) with adaptive MCQ testing, Docker-isolated Python/SQL execution, background LLM pipelines, and AI Skill Gap Analysis.

---

## Architecture & Tech Stack

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2, Jinja2
- **Database:** SQLite (`portal.db` for local dev) or PostgreSQL (`DATABASE_URL=postgresql+psycopg://...` for production)
- **Job Queue & Cache:** Redis + RQ (`worker.py`), with an automatic bounded `ThreadPoolExecutor` fallback when Redis is offline locally
- **Frontend:** HTML, CSS (CSS variables), vanilla JavaScript, CodeMirror 6
- **LLM & Vector Store:** Local Ollama (`qwen2.5:3b` / `llama3.1:8b`) + `nomic-embed-text` + persistent ChromaDB (`data/chroma_db`)
- **Resume Parsing:** PyMuPDF (`fitz`), `python-docx`, and Tesseract OCR (`pytesseract`) fallback for scanned PDFs
- **Code & SQL Execution Sandbox:** Docker (`--network none`, memory/CPU/PID limits, read-only rootfs, timeout), abstracted behind `SandboxRunner`

---

## Setup Instructions

### 1. Python Environment

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Environment Configuration

```powershell
Copy-Item .env.example .env
```

Key settings in `.env`:
- `DATABASE_URL`: SQLite default or PostgreSQL connection string
- `REDIS_URL` & `JOB_QUEUE_MODE`: `auto` (Redis/RQ when online, local thread pool otherwise) or `redis` (strict)
- `EXAM_MODE`: `adaptive` (deterministic 1-5 difficulty stepping) or `fixed`
- `SIMILARITY_THRESHOLD`: `0.75` (empirically tuned via `scripts/evaluate_similarity_threshold.py`)
- `DATA_RETENTION_DAYS`: `90`

### 3. Database Migrations (Alembic)

```powershell
.\.venv\Scripts\alembic.exe upgrade head
```

To migrate existing data from SQLite to PostgreSQL:

```powershell
.\.venv\Scripts\python.exe scripts/migrate_sqlite_to_postgres.py --source sqlite:///./portal.db --target postgresql+psycopg://postgres:postgres@localhost:5432/internship_portal
```

### 4. Ollama & Docker Sandbox

```powershell
ollama pull qwen2.5:3b
ollama pull nomic-embed-text
ollama serve

docker build -t portal-python-sandbox:latest -f docker/Dockerfile.sandbox .
```

### 5. Running the App (Local or Multi-Service Docker Compose)

Local development:

```powershell
.\.venv\Scripts\uvicorn.exe app.main:app --reload
# Optional separate RQ worker when Redis is running:
.\.venv\Scripts\python.exe worker.py
```

Production stack (PostgreSQL + Redis + 4 web workers + 2 RQ workers):

```powershell
docker compose up --build
```

- **Candidate Portal:** `http://127.0.0.1:8000`
- **Admin Dashboard:** `http://127.0.0.1:8000/admin`
- **Admin Analytics:** `http://127.0.0.1:8000/admin/analytics`
- **Admin Skills & Audit:** `http://127.0.0.1:8000/admin/skills`
- **Admin Background Jobs:** `http://127.0.0.1:8000/admin/jobs`

---

## Operations, Evaluation & Testing

- **Full Test Suite:**
  ```powershell
  .\.venv\Scripts\pytest.exe -v
  ```
- **Data Retention Cleanup (Dry-Run / Execute):**
  ```powershell
  .\.venv\Scripts\python.exe scripts/run_retention.py --dry-run
  .\.venv\Scripts\python.exe scripts/run_retention.py
  ```
- **Similarity Threshold Evaluation:**
  ```powershell
  .\.venv\Scripts\python.exe scripts/evaluate_similarity_threshold.py
  ```
- **Locust Load Test:**
  ```powershell
  .\.venv\Scripts\locust.exe -f tests/locustfile.py --headless -u 25 -r 5 -t 20s --host http://127.0.0.1:8010
  ```

---

## Docker Deployment (Windows Docker Desktop WSL2 & Production)

### 1. One-Command Start (Development)
```powershell
Copy-Item .env.example .env
docker compose up --build
```
Services started:
- `postgres` (PostgreSQL 16 + `postgres_data` volume)
- `redis` (Redis 7)
- `migrate` (runs `alembic upgrade head` once before app start)
- `sandbox-image` & `sandbox-runner` (owns `/var/run/docker.sock`; `web` never mounts the Docker socket)
- `web` (FastAPI on port `8000`, `RETENTION_SCHEDULER_ENABLED=false`)
- `worker` (RQ background worker)
- `scheduler` (dedicated retention cleanup container)
- `proxy` (Caddy reverse proxy on port `8088`)

### 2. Ollama Options (Host GPU vs Container)
- **Option A — Ollama on Host (Recommended for GPU reuse):**
  Run Ollama on your Windows/Linux host (`ollama pull qwen2.5:3b` and `ollama pull nomic-embed-text`). Containers reach it via `OLLAMA_BASE_URL=http://host.docker.internal:11434` (configured by default in `docker-compose.yml`).
- **Option B — Ollama inside Docker:**
  Start with the `local-ollama` profile to run Ollama + auto-pull models into the `ollama_models` volume:
  ```powershell
  docker compose --profile local-ollama up --build
  ```
  and set `OLLAMA_BASE_URL=http://ollama:11434` in `.env`.

### 3. Production Compose
```powershell
docker compose -f docker-compose.prod.yml up -d --build
```
(`docker-compose.prod.yml` has no source bind mounts, enables `restart: unless-stopped`, sets CPU/memory limits, and runs 4 uvicorn workers behind Caddy.)

### 4. Operations inside Docker
- **View logs (including scheduler retention proof):**
  ```powershell
  docker compose logs -f scheduler
  docker compose logs -f web worker
  ```
- **Run tests inside container:**
  ```powershell
  docker compose exec web pytest -v
  ```
- **Backup & Restore PostgreSQL volume:**
  ```powershell
  docker compose exec -T postgres pg_dump -U postgres internship_portal > backup.sql
  Get-Content backup.sql | docker compose exec -T postgres psql -U postgres internship_portal
  ```
- **Expose through ngrok:**
  ```powershell
  ngrok http 8088
  ```
  (Point ngrok at Caddy on `8088` or `web` on `8000`; `ProxyHeadersMiddleware` preserves `https` and public `Host`.)

---

## Integrity & Copy Protection Disclaimer
Web browsers cannot fully block operating-system screenshots, snipping tools, or an external phone camera. The portal implements best-effort prevention (CSS `user-select: none`, internal editor clipboard, shortcut detection, print hiding, blur overlay) and logs attempts with an offline retry queue. Technical users can block client-side logging, so missing events are never proof of good behaviour; integrity indicators are strictly prompts for human review.


## Salesforce Developer Track & Practical Round
- **Track:** `salesforce_developer` (Aptitude, Theory including SOQL/Trigger code items, Technical MCQ, Coding in Python/SQLite, plus invite-only Take-Home Practical round).
- **Content Validation:** `.\.venv\Scripts\python.exe scripts/validate_salesforce_content.py`
- **Mentor Decisions & Review Checklist:** See [docs/DECISIONS.md](docs/DECISIONS.md) and `reports/salesforce_question_review.csv`.

## SQLite WAL, Backups & OneDrive Warning

> **Warning (OneDrive & SQLite WAL):** Running `portal.db` in SQLite `WAL` mode inside a OneDrive-synced folder (`OneDrive\Desktop\...`) can cause file-lock conflicts or corrupt `-wal`/`-shm` sidecar files during sync. For reliable development or multi-candidate testing, move the repository (or set `DATABASE_URL`) outside OneDrive, or pause OneDrive sync while running the server.

Always create a **WAL-safe backup** before migrations or rollbacks using the SQLite backup API:

```powershell
.\.venv\Scripts\python.exe scripts/backup_db.py --src portal.db --dst portal.db.bak.my-label
```

To roll back a release safely:

```powershell
git reset --hard <tag>
Copy-Item portal.db.bak.my-label portal.db -Force
```
