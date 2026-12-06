# Study Planner

Personal, cloud-connected Study Management System (PWA) built with Python, Flask, PostgreSQL, Alembic, Chart.js, FullCalendar, and ReportLab.

## Local Development Setup

1. **Create environment file**
   ```powershell
   Copy-Item .env.example .env
   ```
2. **Start local PostgreSQL**
   ```powershell
   docker compose up -d
   ```
3. **Create virtual environment and install dependencies**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
4. **Run Alembic migrations**
   ```powershell
   $env:FLASK_APP="run.py"; .\.venv\Scripts\flask.exe db upgrade
   ```
5. **Run the server & verify health**
   ```powershell
   .\.venv\Scripts\python.exe run.py
   # GET http://127.0.0.1:5000/api/v1/health
   ```
6. **Run full test suite (with PostgreSQL integration & restore drill)**
   ```powershell
   $env:RUN_PG_INTEGRATION_TESTS="1"
   .\.venv\Scripts\pytest.exe -v
   ```

---

## Mini Desktop App Mode (Windows Laptop)

You can run Study Planner as a standalone mini desktop app without manually starting a terminal:

1. **Install desktop dependencies** (Waitress WSGI + PyWebView)
   ```powershell
   .\.venv\Scripts\pip.exe install -r requirements-desktop.txt
   ```
2. **Launch the mini desktop app directly**
   ```powershell
   .\.venv\Scripts\pythonw.exe desktop_app.py
   ```
   - Starts local Docker PostgreSQL (`study_planner_postgres`) if stopped, runs `flask db upgrade`, serves the app via Waitress on `127.0.0.1:5175`, and opens a standalone **Study Planner** window (`%LOCALAPPDATA%\StudyPlanner\webview` persists login & IndexedDB offline state).
   - Prefer Edge/Chrome app-window mode? Run `.\.venv\Scripts\pythonw.exe desktop_app.py --mode browser-app`.
   - Point at a cloud-deployed instance instead? Run `.\.venv\Scripts\pythonw.exe desktop_app.py --remote-url https://your-app-url`.
3. **Create a Windows Desktop & Start Menu Shortcut ("Study Planner")**
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\scripts\install_desktop_shortcut.ps1
   ```
   Or open `http://127.0.0.1:5000` (or your cloud HTTPS URL) in Microsoft Edge / Google Chrome and click **"Install Study Planner"** in the address bar (`manifest.json` includes `192x192` and `512x512` PNG icons).

---

## Cloud Deployment Architecture (Stateless Compute + External DB & S3)

No user data or database state lives on the application container filesystem:
- **App Host (`Dockerfile`)**: Stateless Python 3.13 + Gunicorn (`wsgi:app`) running `flask db upgrade` automatically via `docker/entrypoint.sh`.
- **Managed PostgreSQL (`DATABASE_URL`)**: Recommended free tier without 30-day expiry: **Neon** (1 GB storage, 100 CU-hours/month, scale-to-zero) or **Supabase** (500 MB DB; keep daily backup cron active to prevent 7-day inactivity pause). Avoid Render Free PostgreSQL (strict 30-day deletion expiry).
- **Persistent Object Storage (`STORAGE_BACKEND=s3`)**: **Backblaze B2** (10 GB free private buckets without credit card) or **Cloudflare R2** (10 GB/month, zero egress, requires card). Set `S3_BUCKET_NAME`, `S3_ENDPOINT_URL`, `S3_REGION`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY`.
- **Lock Registration After First Sign-Up**: Set `ALLOW_REGISTRATION=false` in production once your personal owner account is registered.

---

## Encrypted Backups & Tested Restoration

### Automated Daily Backups
Configured in `.github/workflows/db-backup.yml` (runs daily at `20:30 UTC` / `02:00 IST` and on manual dispatch):
1. Dumps production PostgreSQL via `pg_dump --format=custom --no-owner --no-acl`.
2. Encrypts client-side using **AES-256-GCM + PBKDF2-HMAC-SHA256** (`scripts/backup_crypto.py`) and generates a `.sha256` checksum.
3. Uploads `.dump.enc` + `.sha256` to a separate backup S3 bucket (`BACKUP_S3_*`) and enforces **7 daily + 4 weekly + 3 monthly** retention pruning.

### Manual Backup & Restore Drill
```powershell
# Create encrypted backup locally
.\.venv\Scripts\python.exe scripts\backup_db.py --passphrase "your-strong-passphrase"

# Verify SHA-256, decrypt, restore into target DB, and verify row counts across all tables
.\.venv\Scripts\python.exe scripts\restore_db.py `
  --archive instance\backups\study_planner_YYYYMMDD_HHMMSSZ.dump.enc `
  --database-url postgresql://user:pass@host:5432/target_db `
  --passphrase "your-strong-passphrase" `
  --yes-restore --verify-rows
```
