# Self-Hosted Flagsmith Docker Setup Guide

FlagPilot connects to a genuine self-hosted **Flagsmith** stack running locally via Docker Compose ([docker-compose.yml](file:///d:/flagpilot/docker/docker-compose.yml)).

## Services Included

| Service | Image | Purpose | Local Port |
| --- | --- | --- | --- |
| `postgres` | `postgres:15.5-alpine` | Primary PostgreSQL database (`flagsmith`) | Internal `5432` |
| `migrate-db` | `docker.flagsmith.com/flagsmith/flagsmith:latest` | One-shot Django schema migration | — |
| `flagsmith` | `docker.flagsmith.com/flagsmith/flagsmith:latest` | Flagsmith Web UI, Management API & SDK API | `8000` |
| `flagsmith-task-processor` | `docker.flagsmith.com/flagsmith/flagsmith:latest` | Background Flagsmith task runner | `8001` |

## 1. Start the Docker Stack

Ensure Docker Desktop (with WSL2 on Windows) is running and port `8000` is available:

```powershell
cd docker
docker compose up -d
```

Check container health:

```powershell
docker compose ps
```

Wait until `flagsmith_postgres`, `docker-flagsmith-1`, and `docker-flagsmith-task-processor-1` show `Up` / `(healthy)` (usually 15–45 seconds on first boot after migrations complete). Verify the Flagsmith health probe:

```powershell
curl.exe http://localhost:8000/health
```

Expected: HTTP `200 OK`.

## 2. Create Your Initial Admin Account & API Token

1. Open **http://localhost:8000** in your browser.
2. Click **Get Started** to create your Flagsmith superuser account and initial Organisation.
3. For FlagPilot's server-side release execution (`POST /api/approvals/{id}/action` and rollback), create an Organisation API Key in Flagsmith:
   - **Organisation -> API Access -> Create Key**
   - Copy the generated token into `FLAGSMITH_API_TOKEN` inside `backend/.env` with `FLAGSMITH_API_AUTH_SCHEME=Api-Key`.

## 3. Seed Demo Project, Environments & Flags

Run the automated seed script from `backend/` using either your Flagsmith email/password or your Organisation API token:

```powershell
cd backend
.\.venv\Scripts\python.exe scripts/setup_flagsmith.py --email <your-email> --password <your-password> --write-env
```

Or if `FLAGSMITH_API_TOKEN` is already set in `backend/.env`:

```powershell
.\.venv\Scripts\python.exe scripts/setup_flagsmith.py --use-env-token --write-env
```

This idempotent script ensures:
- Project `FlagPilot Demo` exists
- Three environments exist: `Development`, `Staging`, `Production`
- Five sample flags with intentional parity and drift patterns exist (`new_checkout`, `dark_mode`, `ai_recommendations`, `beta_dashboard`, `payment_v2`)
- `FLAGSMITH_DEV_KEY`, `FLAGSMITH_STAGING_KEY`, `FLAGSMITH_PROD_KEY`, and `FLAGSMITH_PROJECT_ID` are written cleanly into `backend/.env`

## 4. Stopping or Resetting Flagsmith

- Stop containers (keeps PostgreSQL volume intact):
  ```powershell
  cd docker
  docker compose down
  ```
- Full clean reset (deletes PostgreSQL volume `pgdata` — you will need to recreate the Flagsmith account and re-seed):
  ```powershell
  cd docker
  docker compose down -v
  ```
