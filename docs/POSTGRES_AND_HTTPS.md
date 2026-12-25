# Switching to PostgreSQL & HTTPS (Production Checklist)

## 1. PostgreSQL (Recommended Outside Local Dev / OneDrive)

Start a local or Docker PostgreSQL 16 instance:

```powershell
docker run -d --name portal-pg -e POSTGRES_USER=portal -e POSTGRES_PASSWORD=CHANGE_ME -e POSTGRES_DB=internship_portal -p 5432:5432 postgres:16-alpine
```

Update `.env`:

```env
DATABASE_URL=postgresql+psycopg://portal:CHANGE_ME@127.0.0.1:5432/internship_portal
```

Apply all migrations and seed pools:

```powershell
.\.venv\Scripts\alembic.exe upgrade head
```

## 2. Rotate Secrets (Required Because `.env` Was in Older Git Commits)

1. Generate a new `SECRET_KEY` (64 random hex chars) and update `.env`.
2. Rotate the admin password hash in the database:
   ```powershell
   .\.venv\Scripts\python.exe scripts/set_admin_password.py --username admin --db portal.db
   ```
3. Update `ADMIN_PASSWORD` in `.env` (or remove it once hashed in DB).

## 3. HTTPS & Secure Cookies (Required Before Internet Access)

Put Nginx, Caddy, or Cloudflare Tunnel in front of `uvicorn` so traffic uses `https://`, then set in `.env`:

```env
ENVIRONMENT=production
COOKIE_SECURE=true
```
