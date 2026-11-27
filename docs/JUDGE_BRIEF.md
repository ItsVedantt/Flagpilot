# FlagPilot — Judge Brief

## Problem

Feature flags make deployments safer, yet self-hosted feature-flag teams still run into dangerous multi-environment drift: a flag is turned **ON** in Production while **OFF** in Staging, configuration values silently diverge across environments, and manual dashboard toggles happen without peer review, post-write verification, or rollback conflict detection.

## What FlagPilot Does

FlagPilot is a **release safety & governance control plane** built directly around a real self-hosted **Flagsmith** deployment (`docker-compose`):

1. **Cross-Environment Comparison (`Development` vs `Staging` vs `Production`)**: Pulls live runtime evaluations from Flagsmith's Flags SDK API and metadata from the Management API, normalizing toggle states, config values, and missing environment definitions.
2. **100% Deterministic Release Safety Engine**: Evaluates every flag and proposed release with transparent rule precedence (`HIGH` on Staging bypass, `UNKNOWN` on unreachable/incomplete fetches—never treating missing data as safe—`MEDIUM` on drift or missing flags, `LOW` when all three environments agree).
3. **Human-in-the-Loop Release Execution & Verified Read-Back**: Developers stage a release preview with live before/after state. Production changes explicitly require a Production confirmation flag (`confirm_production=true`). FlagPilot executes via Flagsmith's Management API (supporting both v1 `featurestates` and v2 `feature_versioning`) and **immediately re-reads Flagsmith** before reporting `APPLIED`.
4. **Conflict-Safe Controlled Rollback**: Restores the exact pre-release state only after human confirmation and checking live Flagsmith first (`409 Conflict` if an external concurrent modification occurred).
5. **Immutable SQLite Audit Trail + Strict Secret Isolation**: Logs every inspection, blocked unconfirmed Production attempt, approval, rejection, failure, and rollback with actor, timestamp, and before/after JSON snapshots. All Flagsmith keys stay strictly inside `backend/.env`.
6. **Optional Read-Only AI Release Advisor**: Summarizes real differences, risk rationales, checklists, next steps, and audit logs using a configurable LLM provider—with strict flag-grounding validation and an automatic deterministic rule-based fallback when no `AI_API_KEY` is configured.
