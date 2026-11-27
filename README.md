# FlagPilot

**Release Safety & Cross-Environment Control Center for Self-Hosted Flagsmith**

FlagPilot connects to a self-hosted **Flagsmith** instance via Docker Compose, compares feature flags across **Development**, **Staging**, and **Production**, evaluates deterministic release risk rules, gates mutations behind explicit human approval and Production confirmation, verifies updates via live Flagsmith read-back, tracks rollback-safe state snapshots in SQLite, and provides an optional read-only AI Release Advisor with a deterministic rule-based fallback.

---

## Key Capabilities

- **Cross-Environment Matrix & Diff**: Inspects live flags from Flagsmith's Flags SDK API (`GET /api/v1/flags/`) enriched with Management API metadata, detecting toggle mismatches, config value drift, and missing flags per environment.
- **Deterministic Safety Engine**: Evaluates parity and simulated changes without delegating safety decisions to an LLM:
  - `HIGH`: Production **ON** while Staging **OFF** (`PROD_ON_STAGING_OFF`)
  - `UNKNOWN`: Unreachable or incomplete Flagsmith fetch or empty flag dataset (`FAILED_OR_INCOMPLETE_FETCH` — never classified as safe)
  - `MEDIUM`: Production **ON** while Development **OFF**, missing flag in any environment, or toggle/value drift
  - `LOW`: All three environments fetched cleanly with matching enabled state and configuration value (`ALL_VALUES_CONSISTENT`)
- **Controlled Approval, Execution & Rollback**: Requires human review (`PENDING` -> `APPROVED`/`REJECTED`), blocks Production changes lacking `confirm_production=true`, writes via Flagsmith v1 `featurestates` or v2 `feature_versioning`, re-reads Flagsmith before marking `APPLIED`, detects concurrent changes (`409 Conflict`) before rollback, and logs all events in SQLite (`approval_requests`, `audit_logs`).
- **Optional Read-Only AI Release Advisor**: Explains differences, risk ratings, pre-release checklists, next steps, and audit trails using a configurable LLM (`gemini`, `openai`, `anthropic`, `openai_compatible`, or `rule_based`), automatically falling back to deterministic rules when no `AI_API_KEY` is configured or when an LLM call fails/returns ungrounded flags.
- **Server-Side Secret Isolation**: All Flagsmith environment keys, Management API tokens, and `AI_API_KEY` remain strictly inside `backend/.env` and are redacted from error payloads.

---

## How FlagPilot Uses Flagsmith

FlagPilot wraps a **self-hosted Flagsmith** stack (`docker/docker-compose.yml` running PostgreSQL 15.5, migrations, API/UI on port `8000`, and task processor on port `8001`) using two server-side Flagsmith API layers in [flagsmith.py](backend/app/services/flagsmith.py):

1. **Flags SDK API (`X-Environment-Key`)**:
   - `GET /api/v1/flags/` is queried concurrently per environment (`Development`, `Staging`, `Production`) to retrieve actual runtime toggle states and feature values without exposing client keys to the frontend.
   - Immediately after any approved mutation or rollback, FlagPilot re-queries `GET /api/v1/flags/` to independently verify Flagsmith persisted the requested state before marking a release `APPLIED` or `ROLLED_BACK`.
2. **Management API (`Authorization: Api-Key <FLAGSMITH_API_TOKEN>` / `Token`)**:
   - `GET /api/v1/projects/`, `GET /api/v1/environments/?project={id}`, `GET /api/v1/environments/{api_key}/`, and `GET /api/v1/projects/{id}/features/` enrich environment policies (`use_v2_feature_versioning`, `minimum_change_request_approvals`) and feature metadata (`description`, `is_server_key_only`).
   - Approved mutations validate the target environment belongs to the configured `FLAGSMITH_PROJECT_ID`, then execute through **v1 Feature States** (`GET /api/v1/environments/{key}/featurestates/` -> `PATCH /api/v1/features/featurestates/{id}/`) or **v2 Feature Versioning** (`POST .../versions/` -> `PATCH .../versions/{uuid}/featurestates/{id}/` -> `POST .../versions/{uuid}/publish/`).
3. **Bootstrap Seeder ([setup_flagsmith.py](backend/scripts/setup_flagsmith.py))**:
   - Automates idempotent setup of the `FlagPilot Demo` project, `Development`/`Staging`/`Production` environments, and 5 flags (`new_checkout`, `dark_mode`, `ai_recommendations`, `beta_dashboard`, `payment_v2`), writing discovered keys into `backend/.env`.

---

## Documentation

- [Architecture Documentation](docs/ARCHITECTURE.md)
- [Self-Hosted Flagsmith Docker Setup](docs/DOCKER_SETUP.md)
- [15-Point QA & Verification Report](docs/TEST_REPORT.md)
- [Judge-Facing Project Brief](docs/JUDGE_BRIEF.md)
- [Demo Recording Script](docs/DEMO_SCRIPT.md)
- Environment templates: [`.env.example`](.env.example), [`backend/.env.example`](backend/.env.example), [`frontend/.env.example`](frontend/.env.example)

---

## Screenshots

| Overview Dashboard | Environment Matrix |
| :---: | :---: |
| ![Overview Dashboard](docs/screenshots/overview.png) | ![Environment Matrix](docs/screenshots/environment-matrix.png) |

| Configuration Diff | Release Center |
| :---: | :---: |
| ![Configuration Diff](docs/screenshots/configuration-diff.png) | ![Release Center](docs/screenshots/release-center.png) |

| Release Advisor | Audit Logs |
| :---: | :---: |
| ![Release Advisor](docs/screenshots/release-advisor.png) | ![Audit Logs](docs/screenshots/audit-logs.png) |

| Settings & Credential Status |
| :---: |
| ![Settings Credential Status](docs/screenshots/settings.png) |

---

## Installation & Quick Start

### Prerequisites
- **Docker Desktop / Docker Engine** with Docker Compose
- **Python 3.11+** (tested on Python 3.13)
- **Node.js 20+** and `npm`

### 1. Configure Environment Files

Copy the templates before running anything (`.gitignore` prevents `.env` files and `.db` files from being committed):

**PowerShell (Windows):**
```powershell
Copy-Item backend\.env.example backend\.env
Copy-Item frontend\.env.example frontend\.env
```

**macOS / Linux:**
```bash
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env
```

### 2. Start Self-Hosted Flagsmith (Docker Compose)

```powershell
cd docker
docker compose up -d
docker compose ps
```

Verify Flagsmith responds on port `8000`:
1. Open **http://localhost:8000** and create your initial Flagsmith admin account and Organisation.
2. In Flagsmith, navigate to **Organisation -> API Access**, create an Organisation API Key, and paste it into `FLAGSMITH_API_TOKEN` inside `backend/.env` (with `FLAGSMITH_API_AUTH_SCHEME=Api-Key`).

See [docs/DOCKER_SETUP.md](docs/DOCKER_SETUP.md) for container details and reset commands.

### 3. Install & Start the Backend (Port 8080)

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Seed the demo project (`FlagPilot Demo`), environments (`Development`, `Staging`, `Production`), and 5 sample flags (`new_checkout`, `dark_mode`, `ai_recommendations`, `beta_dashboard`, `payment_v2`), writing the discovered environment keys into `backend/.env`:

```powershell
python scripts/setup_flagsmith.py --email <your-flagsmith-email> --password <your-flagsmith-password> --write-env
# Or using FLAGSMITH_API_TOKEN already set in backend/.env:
python scripts/setup_flagsmith.py --use-env-token --write-env
```

Start the FastAPI server (auto-creates `backend/flagpilot.db` SQLite tables on startup):

```powershell
uvicorn app.main:app --host 127.0.0.1 --port 8080
```

- Health Check: **http://127.0.0.1:8080/api/health**
- Interactive OpenAPI Docs: **http://127.0.0.1:8080/docs**

### 4. Install & Start the Frontend (Port 5173)

In a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open **http://127.0.0.1:5173** in your browser (`frontend/vite.config.js` proxies `/api/*` directly to `http://127.0.0.1:8080`).

> **Tip**: Using `http://127.0.0.1:5173` avoids Windows IPv6 `[::1]:5173` port collisions if another local service binds `localhost:5173`.

### 5. Optional AI Release Advisor Setup

By default (`AI_API_KEY=` blank in `backend/.env`), the **Release Advisor** runs in deterministic `rule_based_fallback` mode with zero external API keys required. To enable an optional external LLM, configure in `backend/.env` and restart `uvicorn`:

```env
AI_PROVIDER=gemini        # auto | gemini | openai | anthropic | openai_compatible | rule_based
AI_API_KEY=<your-key>     # server-side only; never exposed to frontend
AI_MODEL=                 # optional override (defaults: gemini-2.5-flash, gpt-4o-mini, claude-3-5-haiku-latest)
AI_BASE_URL=              # optional custom endpoint (e.g., local Ollama/vLLM OpenAI-compatible URL)
```

---

## Running Automated Verification

### Backend Unit & Integration Suite (21 Tests)

```powershell
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Covers Flagsmith adapter normalization, secret non-leakage, comparison/missing-flag/safety precedence rules, v1/v2 write + verification + conflict-safe rollback workflows, and AI Release Advisor grounding & fallback behavior.

### Frontend Lint & Production Build

```powershell
cd frontend
npm run lint
npm run build
```
