# Sentinel AI

Independent, evidence-based AI code review and software intelligence platform.

See [sentinel_ai_master_blueprint.md](sentinel_ai_master_blueprint.md) for the complete PRD, architecture, 12 intelligence engines, database schema, security model, and phased roadmap.

## Project Structure

- `frontend/` — Next.js (App Router), TypeScript, Tailwind CSS, shadcn/ui-style primitives
- `backend/` — FastAPI API gateway, auth/RBAC, DB models & Alembic migrations, repositories, reviews, findings, analytics
- `engines/` — Static, AST, security, quality, testing, verification, and visualization engines (expanded in Stages 2–5)
- `ai/` — LLM router, injection-hardened prompts, retrieval, and 8 logical review agents (expanded in Stages 3–5)
- `integrations/` — GitHub/GitLab/CI adapters (expanded in Stage 6)
- `infrastructure/` — Dockerfiles (`api`, `worker`, `frontend`, `sandbox`) and PostgreSQL `pgvector`/RLS init scripts
- `tests/` — Unit, integration, and benchmark suites

## Configuration

Copy `.env.example` to `.env` and update `JWT_SECRET_KEY` and `DATABASE_URL` before running:

```powershell
Copy-Item .env.example .env
```

## Running Locally (Development)

### 1. Backend (FastAPI)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload --port 8000
```

API docs are available at `http://localhost:8000/docs` and health check at `http://localhost:8000/api/v1/health`.

### 2. Frontend (Next.js)

```powershell
cd frontend
npm.cmd install
npm.cmd run dev
```

Open `http://localhost:3000`.

### 3. Full Stack via Docker Compose (PostgreSQL + pgvector + Redis + Celery + API + Frontend)

```powershell
docker compose up --build
```

## Running Tests & Linting

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m ruff check backend tests
cd frontend; npm.cmd run typecheck; npm.cmd run build
```

## License

Licensed under the [Apache License, Version 2.0](LICENSE). Copyright 2026 keshavkumar1729110-hue.
