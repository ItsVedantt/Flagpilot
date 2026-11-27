# FlagPilot QA Audit & Test Report

**Audit Date**: 2026-11-27  
**Workspace**: `d:\flagpilot`  
**Audit Scope**: End-to-end backend, Flagsmith Docker integration, React frontend, security/secret isolation, error handling, AI Release Advisor safety, and installation documentation.

---

## Executive Summary

| Verification Track | Result | Evidence |
| --- | --- | --- |
| Backend Automated Suite (`unittest`) | **PASS (21 / 21)** | `backend/.venv/Scripts/python.exe -m unittest discover -s tests -v` (`Ran 21 tests in 0.712s`) |
| Python Dependency Integrity (`pip check`) | **PASS** | `No broken requirements found.` |
| Frontend Linter (`oxlint`) | **PASS (0 warnings, 0 errors)** | `18` files checked with `104` rules in `255ms` |
| Frontend Production Build (`vite build`) | **PASS** | Built `dist/assets/index-BzS0zs2h.js` (`398.24 kB`) cleanly in `708ms` |
| Live Integration Matrix (`#01` – `#14`) | **PASS (14 / 14 after fix)** | `#01` initially failed cleanup in temp harness (`WinError 32`), fixed and verified via isolated `uvicorn :18081`; `#02`–`#14` all passed live against Docker Flagsmith `:8000`, FastAPI `:8080`, and SQLite |
| Browser Runtime Inspection (`1280x800`) | **PASS (7 / 7 views)** | All 7 views (**Overview**, **Environment Matrix**, **Configuration Diff**, **Release Center**, **Release Advisor**, **Audit Logs**, **Settings**) verified live on `http://127.0.0.1:5173` with zero console/HTTP 500 errors and captured to `docs/screenshots/`. *(An earlier subagent hit `429 RESOURCE_EXHAUSTED` mid-sequence; completed in a fresh browser subagent after quota reset.)* |

---

## Defects Identified & Fixed During Audit

1. **Initial UI Load Timeout (>15,000ms) on Overview & Sync**:
   - *Symptom Observed*: During browser verification of `Overview`, `GET /api/flags/environments` (`8,382ms`) and `GET /api/flags/compare` (`6,620ms`) ran simultaneously and hit Axios's `15000ms` timeout, displaying empty KPIs alongside a backend timeout error.
   - *Root Cause*: `App.jsx` called both `getEnvironments()` and `compareFlags()`, running the full Flagsmith sweep twice concurrently, while `FlagsmithService.gather_normalized_snapshot()` issued sequential unpooled `httpx.AsyncClient` requests.
   - *Fix Applied*: Pooled HTTPX requests concurrently via `asyncio.gather()` and one shared `httpx.AsyncClient` in [flagsmith.py](file:///d:/flagpilot/backend/app/services/flagsmith.py), eliminated the duplicate `getEnvironments()` call in [App.jsx](file:///d:/flagpilot/frontend/src/App.jsx) (using `compareRes.value.environments`), and raised `apiClient` timeout to `30000ms` in [api.js](file:///d:/flagpilot/frontend/src/services/api.js).
   - *Post-Fix Benchmark*: `GET /api/flags/compare` dropped from `6,620ms` (+ `8,382ms` competing) to **`1,322.5 ms`** (`200 OK`, `5` flags), and `Overview` rendered cleanly with zero timeouts.
2. **Silent Partial API Failures in `App.jsx`**:
   - *Root Cause*: `loadWorkspaceData()` only triggered `ErrorBanner` when **all** settled promises failed (`allFailed`), hiding individual HTTP 500 or timeout failures behind empty tables.
   - *Fix Applied*: [App.jsx](file:///d:/flagpilot/frontend/src/App.jsx) now checks every settled endpoint (`health`, `compare`, `approvals`, `audit-logs`) and renders `ErrorBanner` listing any failed API call.
3. **Validation Feedback Hidden Behind Modal Backdrop in `ReleaseCenterView.jsx`**:
   - *Root Cause*: Unchecked Production / Rollback confirmation errors called `setFeedback(...)` on the main page underneath native `<dialog>.showModal()`.
   - *Fix Applied*: Added in-modal `reviewDialogError` and `rollbackDialogError` alerts (`role="alert"`) inside `<ConfirmDialog>` in [ReleaseCenterView.jsx](file:///d:/flagpilot/frontend/src/components/views/ReleaseCenterView.jsx).
4. **Client Preview vs. Server Deterministic Risk Mismatch**:
   - *Root Cause*: Client-side `assessReleaseRisk()` in `flagUtils.js` hardcoded `HIGH` for any Production target and returned `MEDIUM` instead of `UNKNOWN` when Flagsmith was unreachable.
   - *Fix Applied*: Updated `assessReleaseRisk()` in [flagUtils.js](file:///d:/flagpilot/frontend/src/utils/flagUtils.js) to mirror [safety_engine.py](file:///d:/flagpilot/backend/app/services/safety_engine.py) precedence (`HIGH` > `UNKNOWN` > `MEDIUM` > `LOW`), and extended `FlagsmithOfflineBanner` in [StateBanner.jsx](file:///d:/flagpilot/frontend/src/components/ui/StateBanner.jsx) to surface partial/incomplete environment fetches.
5. **SQLite Naive UTC Timestamp Offset Bug (`"5 hours ago"` on Fresh Events)**:
   - *Symptom Observed*: `overview.png` showed freshly created `FLAG_DIFF_INSPECTION` events as `"5 hours ago"` / `"6 hours ago"`.
   - *Root Cause*: SQLite strips `tzinfo` from stored UTC `DateTime` columns, so FastAPI serialized naive ISO strings without `Z`, causing `new Date()` in the browser to interpret UTC timestamps as local time (`UTC+05:30`).
   - *Fix Applied*: Added Pydantic `@field_validator(..., mode="after")` UTC attachment on `ApprovalResponse` and `AuditLogResponse` in [flags.py](file:///d:/flagpilot/backend/app/schemas/flags.py). Verified live: `created_at` (`2026-11-27T10:33:25.663272Z`) and `timestamp` (`2026-11-27T10:42:32.813620Z`).
6. **Potential Environment Key Leakage in Error Strings & Wrong Feature State Guard**:
   - *Fix Applied*: Added `_sanitize_error()` scrubbing all Flagsmith env keys and `api_token` from exception strings and added explicit `feature == feature_id` check on v1 `featurestates` lookup in [flagsmith.py](file:///d:/flagpilot/backend/app/services/flagsmith.py).
7. **Mock Test Fixture Contamination from Local `.env` & `.gitignore` Gaps**:
   - *Fix Applied*: Passed explicit `project_id=10` in [test_flagsmith_adapter.py](file:///d:/flagpilot/backend/tests/test_flagsmith_adapter.py) and tightened [.gitignore](file:///d:/flagpilot/.gitignore) (`**/.env`, `.env.*`, `*.db`, `!.env.example` exceptions). Also replaced hardcoded `d:\flagpilot` paths in [SettingsView.jsx](file:///d:/flagpilot/frontend/src/components/views/SettingsView.jsx) and [README.md](file:///d:/flagpilot/README.md) with repo-relative paths.

---

## 15-Point Audit Matrix

| # | Test Area | Status | Observed Evidence |
| --- | --- | --- | --- |
| 1 | Fresh application startup | **PASS** | Initial temp-file cleanup hit `[WinError 32]` on Windows SQLite handle; verified by launching isolated `uvicorn app.main:app --port 18081` against a brand-new empty SQLite DB: auto-created `['approval_requests', 'audit_logs']`, `/api/health` -> `200 healthy`, `/api/approvals` -> `[]`, `/api/approvals/audit-logs` -> `[]`, `/api/advisor/status` -> `200`. |
| 2 | Self-hosted Flagsmith startup | **PASS** | `docker compose ps` showed `flagsmith_postgres`, `docker-flagsmith-1`, and `docker-flagsmith-task-processor-1` `(healthy)`; `GET http://localhost:8000/health` returned `200`. *(Note: Docker Desktop was observed stopped later at 16:27 when background keepalive task exited; backend reported unreachable state cleanly.)* |
| 3 | Backend connection | **PASS** | `GET http://127.0.0.1:8080/api/health` returned `200`, `status="healthy"`, `database="connected"`, `environments_configured` all `true`, `flagsmith_instance.reachable=true`. |
| 4 | Actual feature flag retrieval | **PASS** | `GET /api/flags/environments` & `GET /api/flags/compare` returned `200`, project `"FlagPilot Demo"`, and all 5 live Flagsmith flags: `ai_recommendations`, `beta_dashboard`, `dark_mode`, `new_checkout`, `payment_v2`. |
| 5 | Environment comparison | **PASS** | Live comparison reported `matched=1` (`dark_mode`), `warning=4` (`new_checkout`, `ai_recommendations`, `beta_dashboard`, `payment_v2`), `critical_drift=0`. Verified interactively in `Environment Matrix` and `Configuration Diff`. |
| 6 | Missing flag detection | **PASS** | Verified via unit tests (`test_missing_flag_in_any_environment_is_medium_risk_and_never_safe`) and QA harness (`MISSING_FLAG_IN_ENVIRONMENT` -> `MEDIUM`, `CRITICAL_DRIFT`, `is_safe_to_release=False`). |
| 7 | Risk assessment | **PASS** | `GET /api/flags/safety-report` returned `MEDIUM`; `POST /api/flags/assess-release` returned `LOW` for `new_checkout` (`staging` -> `production` ON/`v2`) and `HIGH` (`PROD_ON_STAGING_OFF`) for `beta_dashboard` (`development` -> `production` ON). `POST /api/advisor/analyze` returned `rule_based_fallback` (`advisory_only=true`, `can_modify_flags=false`). |
| 8 | Approval workflow | **PASS** | `POST /api/approvals` created `#1` (`PENDING`, captured `previous_enabled=False`, `previous_value='v1'`). `APPROVE` without `confirm_production=true` was blocked with HTTP `400` and logged `PRODUCTION_CONFIRMATION_REQUIRED`. Rejection tested on `#2` (`REJECTED`). |
| 9 | Actual Flagsmith flag update | **PASS** | `POST /api/approvals/1/action` (`APPROVE`, `confirm_production=true`) updated Flagsmith via Management API (`v1` `featurestates`) and transitioned `#1` to `APPLIED`. |
| 10 | Post-update verification | **PASS** | Backend read-back and an independent direct `GET http://localhost:8000/api/v1/flags/` with `X-Environment-Key` confirmed `new_checkout` in Production had `enabled=True, feature_state_value='v2'`. Failed read-back simulation tested in `test_release_fails_if_flagsmith_read_back_does_not_confirm`. |
| 11 | Rollback | **PASS** | `POST /api/approvals/1/rollback` (`confirm_rollback=true`, `confirm_production=true`) restored `#1` to `ROLLED_BACK`; direct `GET http://localhost:8000/api/v1/flags/` confirmed `enabled=False, feature_state_value='v1'`. Concurrent drift conflict (`409 Conflict`) verified in `test_rollback_detects_concurrent_changes_and_blocks_overwrite`. |
| 12 | Audit history | **PASS** | `GET /api/approvals/audit-logs` returned `48` chronological SQLite events covering `APPROVAL_REQUESTED`, `PRODUCTION_CONFIRMATION_REQUIRED`, `APPROVAL_APPROVED`, `RELEASE_APPLIED`, `RELEASE_ROLLED_BACK`, `APPROVAL_REJECTED`, and `FLAG_DIFF_INSPECTION`. |
| 13 | Error handling | **PASS** | Verified `422` on invalid `flag_name`, `404` on unknown approval ID, `502` + `status="FAILED"` on Flagsmith failure, `UNKNOWN` (`safe_to_release=False`) on unreachable/empty/incomplete environments, and explicit frontend `ErrorBanner` surfacing partial API errors. |
| 14 | Secret protection | **PASS** | Zero raw Flagsmith keys (`dev`, `stg`, `prod`, `api_token`) or `AI_API_KEY` appeared across `10` live API payloads or automated tests; `.gitignore` ignores all `.env*` (except `.env.example`) and `*.db` files. |
| 15 | README installation instructions | **PASS (inspected & verified)** | Replaced incomplete 65-line README with full setup steps matching `docker/docker-compose.yml`, `backend/requirements.txt`, `scripts/setup_flagsmith.py`, `.env.example` files, `uvicorn`, `npm install`, `oxlint`, `vite build`, and `unittest`. |

---

## Automated Unit & Integration Test Log (`backend/tests`)

Executed command:
```powershell
cd d:\flagpilot\backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
Result: **`Ran 21 tests in 0.712s — OK`** across:
- `tests/test_ai_advisor.py` (5 tests)
- `tests/test_comparison_and_safety.py` (9 tests)
- `tests/test_flagsmith_adapter.py` (2 tests)
- `tests/test_release_workflow.py` (5 tests)
*(Mocked HTTPX transports and in-memory SQLite; zero skipped assertions.)*
