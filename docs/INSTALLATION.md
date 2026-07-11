# Installation Guide

## Prerequisites

- Python 3.10+ (developed/tested on 3.12.5)
- No external database, message queue, or cloud account needed -- SQLite is
  file-based and ships with Python; the tool never calls a real AWS/Azure
  API.

## 1. Backend API

```bash
cd backend
python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

What happens on first run:
- `app/database.py` creates `backend/cost_optimizer.db` if it doesn't exist.
- The app's `lifespan` startup hook runs `alembic upgrade head`
  programmatically -- all four tables and their indexes are created
  automatically. There is no separate manual migration step.
- Structured logs start streaming to stdout and to `backend/logs/app.log`.

Verify it's up:

```bash
curl http://localhost:8000/api/health
# {"status": "healthy"}
```

Interactive API docs (auto-generated, always in sync with the code):
http://localhost:8000/docs

## 2. Dashboard

In a **second terminal** (the API must already be running):

```bash
cd dashboard
python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
streamlit run streamlit_app.py
```

Opens at http://localhost:8501 and talks to the API at
`http://localhost:8000` by default. To point it at a different API host
(e.g. a remote deployment), set `COST_OPTIMIZER_API` before launching:

```bash
COST_OPTIMIZER_API=http://your-api-host:8000 streamlit run streamlit_app.py
```

## 3. Run the automated tests

```bash
cd backend
.venv\Scripts\activate          # if not already active
pip install -r requirements-dev.txt
pytest -v
```

Expect `109 passed`. See [../README.md](../README.md#testing) for what the
suite covers.

## 4. Try it immediately

```bash
curl -F "file=@backend/sample_data/aws_billing_sample.csv" http://localhost:8000/api/ingest/aws
```

Then open http://localhost:8501 -- the dashboard should show 20 scanned
resources, 12 orphaned, ~$306/mo estimated savings. See
[USAGE.md](USAGE.md) for the full walkthrough.

## Optional configuration

Every tunable knob is an environment variable with a sane default -- set
them before launching `uvicorn` if you need to change them. Full reference:
[../README.md#configuration](../README.md#configuration). The two most
likely to matter for a fresh install:

| Env var | Default | When you'd change it |
|---|---|---|
| `COST_OPT_DB_PATH` | `backend/cost_optimizer.db` | Point at a different SQLite file |
| `COST_OPT_API_KEY` | unset (no auth) | Require an `X-API-Key` header on ingest/reset/status-change |

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| Dashboard shows "API unreachable" | Backend isn't running, or `COST_OPTIMIZER_API` points at the wrong host/port |
| `alembic upgrade head` errors on startup | Delete `backend/cost_optimizer.db*` (WAL/SHM files too) and restart -- this recreates a fresh DB from migrations. Only do this if you don't need the existing data. |
| `ModuleNotFoundError` on startup | The venv wasn't activated, or `pip install -r requirements.txt` wasn't run in that venv |
| Port 8000 or 8501 already in use | Another instance is already running, or pass `--port <other>` to `uvicorn`/`streamlit run --server.port <other>` |
| Upload returns 413 | File exceeds `COST_OPT_MAX_UPLOAD_SIZE_MB` (default 25MB) -- raise the env var or split the file |
