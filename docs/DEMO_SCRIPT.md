# FlagPilot Demo Recording Script (~3 Minutes)

## Setup Before Pressing Record
1. Ensure Docker Flagsmith is healthy (`http://localhost:8000/health` -> `200`).
2. Ensure FastAPI backend (`127.0.0.1:8080`) and Vite frontend (`127.0.0.1:5173`) are running.
3. Open two browser tabs:
   - Tab 1: FlagPilot (`http://127.0.0.1:5173`)
   - Tab 2: Self-hosted Flagsmith Dashboard (`http://localhost:8000`) showing `FlagPilot Demo`

---

## Scene 1: Overview & Live Telemetry (0:00 – 0:35)
- **On Screen**: FlagPilot **Overview** view.
- **Narration**:
  > "This is FlagPilot, a release safety control plane built on top of a real self-hosted Flagsmith instance. Everything on screen is live telemetry pulled through our FastAPI backend—no secrets ever touch the browser."
- **Actions**: Point out the **Flagsmith 8000** / **API Online** header badges, real KPI counts (`Total Flags: 5`, `Enabled in Prod`, `Environment Mismatches: 4`), and the 3 online environment cards (`Development`, `Staging`, `Production`).

## Scene 2: Environment Matrix & Configuration Diff (0:35 – 1:10)
- **On Screen**: Click **Environment Matrix**, filter by drift status, then click **Configuration Diff**.
- **Narration**:
  > "In Environment Matrix, we inspect every flag side by side. Notice `ai_recommendations` has mismatched model config values across Dev and Staging, and `beta_dashboard` is enabled only in Development. In Configuration Diff, comparing Staging against Production isolates real toggle and payload drift."
- **Actions**: Click **Promote to Production** on `new_checkout` (`Staging: ON / v2` vs `Production: OFF / v1`).

## Scene 3: Deterministic Safety Gate, Human Approval & Live Flagsmith Verification (1:10 – 2:05)
- **On Screen**: **Release Center** (prefilled with `new_checkout`).
- **Narration**:
  > "Before anything changes in Flagsmith, FlagPilot shows the live target state, the proposed state, and runs our deterministic safety engine. Notice promoting `new_checkout` from Staging (`v2`, ON) to match all three environments rates LOW risk. If we tried enabling `beta_dashboard` in Production while Staging is OFF, the engine blocks it as HIGH risk."
- **Actions**:
  1. Click **Check Server Risk** to display the deterministic server verdict.
  2. Enter a release justification and click **Submit for Human Approval**.
  3. On the `PENDING` request, click **Approve & Execute**, point out the mandatory **Production confirmation checkbox**, check it, and confirm.
  4. Show the status turn **`APPLIED`** only after FlagPilot re-read Flagsmith to verify `enabled=true`, `value='v2'`.
  5. Switch briefly to Tab 2 (Flagsmith UI on port `8000`), refresh Production flags, and show `new_checkout` is genuinely toggled **ON (`v2`)** inside Flagsmith.

## Scene 4: Controlled Rollback & Immutable Audit Logs (2:05 – 2:40)
- **On Screen**: Back in FlagPilot **Release Center** -> click **Rollback** on the applied request, confirm, then click **Audit Logs**.
- **Narration**:
  > "FlagPilot tracks every pre-release state in SQLite. When I click Rollback, it first verifies live Flagsmith hasn't drifted concurrently, restores `new_checkout` in Production back to `OFF / v1`, and logs both the change and verification in Audit Logs."
- **Actions**: Open **Audit Logs** to show the chronological timeline (`APPROVAL_REQUESTED`, `APPROVAL_APPROVED`, `RELEASE_APPLIED`, `RELEASE_ROLLED_BACK`).

## Scene 5: Read-Only AI Release Advisor & Rule-Based Fallback (2:40 – 3:10)
- **On Screen**: Click **Release Advisor**, then briefly **Settings**.
- **Narration**:
  > "Finally, FlagPilot includes an optional read-only AI Release Advisor. With no API key configured, it seamlessly uses a deterministic rule-based advisor grounded strictly in our live flags and SQLite audit events—and never bypasses approvals or overrides our deterministic safety baseline."
