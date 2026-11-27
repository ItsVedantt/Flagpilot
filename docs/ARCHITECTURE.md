# FlagPilot Architecture

FlagPilot is a cross-environment feature flag release control plane designed around a self-hosted **Flagsmith** instance. It separates read-only environment analysis, deterministic safety evaluation, explicit human approval, verified execution, conflict-safe rollback, and optional read-only AI explanations into isolated layers so credentials never reach the browser and unverified operations never look successful.

## System Topology

```mermaid
flowchart LR
    UI["React 19 + Vite UI<br/>(127.0.0.1:5173)"] -->|"Axios /api/* proxy<br/>Zero Flagsmith or AI secrets"| API["FastAPI Backend<br/>(127.0.0.1:8080)"]

    subgraph Backend["FlagPilot Backend Modules"]
        API --> Health["health.py<br/>GET /api/health"]
        API --> FlagsAPI["flags.py<br/>/api/flags/*"]
        API --> ApprovalsAPI["approvals.py<br/>/api/approvals/*"]
        API --> AdvisorAPI["advisor.py<br/>/api/advisor/*"]

        FlagsAPI --> Adapter["flagsmith.py<br/>FlagsmithService"]
        FlagsAPI --> Comp["comparison_engine.py<br/>Parity & Missing Flags"]
        FlagsAPI --> Safety["safety_engine.py<br/>Deterministic Risk Rules"]

        ApprovalsAPI --> Adapter
        ApprovalsAPI --> Safety
        ApprovalsAPI --> DB[("SQLite<br/>approval_requests & audit_logs")]

        AdvisorAPI --> Comp
        AdvisorAPI --> Safety
        AdvisorAPI --> DB
        AdvisorAPI --> AdvisorSvc["ai_advisor.py<br/>Read-Only Advisory + Fallback"]
    end

    Adapter -->|"X-Environment-Key + Api-Key<br/>Flags SDK & Management API"| FS["Self-Hosted Flagsmith<br/>(localhost:8000)"]
    FS --> PG[("PostgreSQL 15.5<br/>flagsmith DB")]
    FS --> TP["Flagsmith Task Processor<br/>(port 8001)"]

    AdvisorSvc -.->|"Optional HTTP (JSON only)<br/>Gemini / OpenAI / Anthropic"| LLM["External / Local LLM"]
```

## Layer Responsibilities

### 1. Frontend (`frontend/`)
- **Stack**: React 19, Vite 8, Tailwind CSS v4, Axios, Lucide Icons (`oxlint` for linting).
- **Views**:
  - `OverviewView`: Live KPI cards (total flags, Prod/Dev/Staging enabled counts, mismatches, pending approvals), environment health strip, mismatch spotlight, and recent audit activity.
  - `EnvironmentMatrixView`: Searchable, filterable cross-environment table (`Development`, `Staging`, `Production`, `Status`) with one-click promotion staging.
  - `ConfigurationDiffView`: Pairwise source-vs-target environment diff viewer showing toggle and config value mismatches.
  - `ReleaseCenterView`: Release request builder, live target vs proposed state preview, deterministic server-side risk check, approval/rejection dialogs with explicit Production confirmation, execution read-back display, and controlled rollback dialogs.
  - `AdvisorView`: Advisory-only view displaying environment difference narratives, risk explanations, interactive pre-release verification checklists, suggested actions, audit summaries, and the non-AI `deterministic_baseline`.
  - `AuditTimelineView`: Searchable, event-filtered chronological audit trail backed by SQLite.
  - `SettingsView`: Backend/Flagsmith health telemetry, boolean credential posture (`Configured` / `Not Configured` — zero secrets rendered), Flagsmith environment policy metadata, and setup commands.

### 2. Backend (`backend/`)
- **Entry & Database ([main.py](file:///d:/flagpilot/backend/app/main.py), [database.py](file:///d:/flagpilot/backend/app/database.py))**: Initializes SQLAlchemy tables and runs `ensure_sqlite_columns()` non-destructively at startup before serving routes under `/api`.
- **Flagsmith Adapter ([flagsmith.py](file:///d:/flagpilot/backend/app/services/flagsmith.py))**:
  - Evaluates live environment flags via Flagsmith's Flags SDK endpoint (`GET /api/v1/flags/` with `X-Environment-Key`).
  - Enriches project metadata, feature catalog descriptions, and v2 versioning flags via Management API (`GET /api/v1/projects/`, `/environments/`, `/projects/{id}/features/`).
  - Supports both Flagsmith **v1 featurestates** (`PATCH /api/v1/features/featurestates/{id}/`) and **v2 feature versioning** (`POST .../versions/` -> `PATCH .../featurestates/{id}/` -> `POST .../publish/`).
  - Scrubs raw environment keys and management tokens from exceptions before propagating errors or persisting audit logs.
- **Comparison Engine ([comparison_engine.py](file:///d:/flagpilot/backend/app/services/comparison_engine.py))**: Normalizes flag presence, enabled state, and stringified config values across `development`, `staging`, and `production`, isolating `missing_in`, `unverified_in`, and `fetch_complete`.
- **Deterministic Safety Engine ([safety_engine.py](file:///d:/flagpilot/backend/app/services/safety_engine.py))**:
  Evaluates current parity and simulated post-release states using deterministic precedence:
  1. `HIGH` — `PROD_ON_STAGING_OFF` (Production enabled while Staging disabled)
  2. `UNKNOWN` — `FAILED_OR_INCOMPLETE_FETCH` or empty snapshot (`safe_to_release=False`)
  3. `MEDIUM` — `PROD_ON_DEV_OFF`, `MISSING_FLAG_IN_ENVIRONMENT`, `ENABLED_STATE_MISMATCH`, `CONFIG_VALUE_MISMATCH`
  4. `LOW` — `ALL_VALUES_CONSISTENT` across all three fetched environments
- **Controlled Release & Rollback Workflow ([approvals.py](file:///d:/flagpilot/backend/app/api/approvals.py), [audit.py](file:///d:/flagpilot/backend/app/models/audit.py))**:
  1. `POST /api/approvals` captures the live target flag state (`previous_present`, `previous_enabled`, `previous_value`), calculates deterministic proposed risk, persists a `PENDING` `ApprovalRequest`, and records `APPROVAL_REQUESTED` in `audit_logs`.
  2. `POST /api/approvals/{id}/action` enforces `confirm_production=true` for Production updates (logging `PRODUCTION_CONFIRMATION_REQUIRED` and returning HTTP `400` if omitted), refreshes pre-change snapshot, mutates Flagsmith, **re-reads Flagsmith via `fetch_single_environment_flag`** to verify the exact target state matches, and only marks `APPLIED` after live confirmation. Failures persist `status='FAILED'`, store `execution_error`, log `RELEASE_EXECUTION_FAILED`, and return HTTP `502`.
  3. `POST /api/approvals/{id}/rollback` requires `confirm_rollback=true` (plus `confirm_production=true` for Production), re-reads live Flagsmith first to detect concurrent changes since the release (`409 Conflict` + `ROLLBACK_CONFLICT_DETECTED` if drifted), and restores + verifies the previous state (`ROLLED_BACK` + `RELEASE_ROLLED_BACK`).
- **Optional Read-Only AI Advisor ([ai_advisor.py](file:///d:/flagpilot/backend/app/services/ai_advisor.py), [advisor.py](file:///d:/flagpilot/backend/app/api/advisor.py))**:
  - Operates strictly on read-only normalized snapshots, deterministic safety assessments, and SQLite audit summaries.
  - Validates LLM outputs against retrieved flag names and rejects ungrounded claims.
  - Automatically falls back to deterministic `generate_rule_based_advice(...)` whenever `AI_API_KEY` is missing or an LLM request fails, while always attaching `deterministic_baseline`.

## Security & Secret Boundaries

| Control | Enforcement |
| --- | --- |
| Flagsmith SDK & Management Keys | Stored solely in `backend/.env`; never sent in API responses or frontend bundles |
| AI Provider Key (`AI_API_KEY`) | Read only in backend `Settings`; stripped/redacted from upstream error messages |
| Git Hygiene | `.gitignore` excludes `.env`, `**/.env`, `.env.*`, `*.db`, `*.sqlite3`, `.venv/`, `node_modules/` |
| Production Mutation Guard | Requires both `POST /api/approvals/{id}/action` approval and explicit `confirm_production=true` |
| Project Boundary Check | Backend validates `env_data["project"] == FLAGSMITH_PROJECT_ID` before Flagsmith writes |
| AI Non-Mutation Guard | `ai_advisor.py` has no write clients, approval routes, or DB write sessions |
