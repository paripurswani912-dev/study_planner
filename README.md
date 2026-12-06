# Study Planner

Personal, cloud-connected Study Management System (PWA) built incrementally with Python, Flask, PostgreSQL, and Alembic.

## Phase 0 Setup (Local Development)

1. **Create environment file**
   ```powershell
   Copy-Item .env.example .env
   ```
2. **Start local PostgreSQL** (via Docker Compose or local PostgreSQL installation)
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
   .\.venv\Scripts\flask.exe --app run.py db upgrade
   ```
5. **Run the server & verify health**
   ```powershell
   .\.venv\Scripts\python.exe run.py
   # GET http://127.0.0.1:5000/api/v1/health
   ```
6. **Run tests**
   ```powershell
   .\.venv\Scripts\pytest.exe
   ```
