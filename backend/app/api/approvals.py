from datetime import datetime, timezone
import json
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.audit import ApprovalRequest, AuditLog
from app.schemas.flags import (
    ApprovalAction,
    ApprovalCreate,
    ApprovalResponse,
    AuditLogResponse,
    RollbackRequest,
)
from app.services.comparison_engine import build_environment_comparison
from app.services.flagsmith import FlagsmithAdapterError
from app.services.flagsmith import flagsmith_service as default_flagsmith_service
from app.services.safety_engine import assess_proposed_release

router = APIRouter(prefix="/approvals", tags=["Approvals & Audit"])

# Module-level service reference (allows dependency swapping in automated tests)
flagsmith_service = default_flagsmith_service


def _serialize_state(present: Optional[bool], enabled: Optional[bool], value: Optional[str]) -> str:
    return json.dumps(
        {
            "present": present,
            "enabled": enabled,
            "value": value if value not in ("", None) else None,
        }
    )


def _normalize_optional_value(val: Optional[str]) -> Optional[str]:
    if val is None or val == "":
        return None
    return str(val)


@router.get("", response_model=List[ApprovalResponse])
def list_approvals(db: Session = Depends(get_db)):
    """Returns all approval/release requests ordered by creation time (newest first)."""
    return db.query(ApprovalRequest).order_by(desc(ApprovalRequest.created_at)).all()


@router.post("", response_model=ApprovalResponse, status_code=201)
async def create_approval_request(payload: ApprovalCreate, db: Session = Depends(get_db)):
    """
    Submits a controlled release change request:
    - Captures the current live target flag state (when reachable)
    - Runs deterministic risk assessment
    - Persists previous & proposed state and writes an audit log entry
    """
    proposed_val = _normalize_optional_value(payload.proposed_value)

    snapshot = await flagsmith_service.gather_normalized_snapshot()
    comparison_report = build_environment_comparison(snapshot)
    risk_assessment = assess_proposed_release(
        flag_name=payload.flag_name,
        source_env=payload.source_env,
        target_env=payload.target_env,
        proposed_enabled=payload.proposed_enabled,
        proposed_value=proposed_val,
        comparison_report=comparison_report,
    )

    # Extract real existing state in target environment (if fetched cleanly)
    target_state: Dict[str, Any] = {}
    existing_report = next(
        (r for r in comparison_report.get("flag_reports", []) if r["flag_name"] == payload.flag_name),
        None,
    )
    if existing_report:
        target_state = existing_report["states"].get(payload.target_env, {})

    fetch_ok = bool(target_state.get("fetch_ok", False))
    prev_present: Optional[bool] = target_state.get("present") if fetch_ok else None
    prev_enabled: Optional[bool] = target_state.get("enabled") if (fetch_ok and prev_present) else None
    prev_value: Optional[str] = target_state.get("value") if (fetch_ok and prev_present) else None

    req = ApprovalRequest(
        flag_name=payload.flag_name,
        source_env=payload.source_env,
        target_env=payload.target_env,
        proposed_enabled=payload.proposed_enabled,
        proposed_value=proposed_val,
        requester=payload.requester,
        status="PENDING",
        reason=payload.reason,
        previous_present=prev_present,
        previous_enabled=prev_enabled,
        previous_value=prev_value,
        risk_level=risk_assessment["risk_level"],
        risk_summary=risk_assessment["plain_english_explanation"],
    )
    db.add(req)
    db.commit()
    db.refresh(req)

    log_entry = AuditLog(
        action="APPROVAL_REQUESTED",
        details=(
            f"Request #{req.id}: '{req.flag_name}' in {req.target_env} "
            f"({req.source_env} -> {req.target_env}), risk={req.risk_level}. Reason: {req.reason}"
        ),
        user=req.requester,
        environment=req.target_env,
        flag_name=req.flag_name,
        approval_result="PENDING",
        previous_state=_serialize_state(prev_present, prev_enabled, prev_value),
        new_state=_serialize_state(True, req.proposed_enabled, req.proposed_value),
    )
    db.add(log_entry)
    db.commit()

    return req


@router.post("/{request_id}/action", response_model=ApprovalResponse)
async def review_approval_request(
    request_id: int,
    payload: ApprovalAction,
    db: Session = Depends(get_db),
):
    """
    Human-in-the-loop safety gate & verified Flagsmith execution:
    - Production changes require explicit confirm_production=True.
    - REJECT records rejection without touching Flagsmith.
    - APPROVE records approval, executes update via Flagsmith API, re-reads
      the live flag from Flagsmith to confirm, and only marks APPLIED once verified.
    """
    req = db.query(ApprovalRequest).filter(ApprovalRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Approval request not found")

    if req.status != "PENDING":
        raise HTTPException(
            status_code=400,
            detail=f"Cannot review request #{req.id} with status '{req.status}'",
        )

    action_upper = payload.action.upper()
    if action_upper not in ("APPROVE", "REJECT"):
        raise HTTPException(status_code=400, detail="Action must be 'APPROVE' or 'REJECT'")

    # Security guard: Production mutations require explicit confirmation
    if action_upper == "APPROVE" and req.target_env == "production" and not payload.confirm_production:
        db.add(
            AuditLog(
                action="PRODUCTION_CONFIRMATION_REQUIRED",
                details=f"Blocked unconfirmed Production approval on Request #{req.id} ('{req.flag_name}').",
                user=payload.reviewer,
                environment=req.target_env,
                flag_name=req.flag_name,
                approval_result="BLOCKED",
                previous_state=_serialize_state(req.previous_present, req.previous_enabled, req.previous_value),
                new_state=_serialize_state(True, req.proposed_enabled, req.proposed_value),
            )
        )
        db.commit()
        raise HTTPException(
            status_code=400,
            detail="Production changes require explicit confirmation (confirm_production=true).",
        )

    now = datetime.now(timezone.utc)
    req.reviewed_by = payload.reviewer
    req.reviewed_at = now
    req.notes = payload.notes

    if action_upper == "REJECT":
        req.status = "REJECTED"
        db.add(
            AuditLog(
                action="APPROVAL_REJECTED",
                details=f"Request #{req.id} for '{req.flag_name}' ({req.target_env}) rejected by {payload.reviewer}. Notes: {payload.notes or 'None'}",
                user=payload.reviewer,
                environment=req.target_env,
                flag_name=req.flag_name,
                approval_result="REJECTED",
                previous_state=_serialize_state(req.previous_present, req.previous_enabled, req.previous_value),
                new_state=_serialize_state(True, req.proposed_enabled, req.proposed_value),
            )
        )
        db.commit()
        db.refresh(req)
        return req

    # Record explicit human approval prior to execution
    req.status = "APPROVED"
    db.add(
        AuditLog(
            action="APPROVAL_APPROVED",
            details=f"Request #{req.id} for '{req.flag_name}' ({req.target_env}) approved by {payload.reviewer}. Executing update in Flagsmith.",
            user=payload.reviewer,
            environment=req.target_env,
            flag_name=req.flag_name,
            approval_result="APPROVED",
            previous_state=_serialize_state(req.previous_present, req.previous_enabled, req.previous_value),
            new_state=_serialize_state(True, req.proposed_enabled, req.proposed_value),
        )
    )
    db.commit()

    # Refresh live pre-execution snapshot in Flagsmith (captures accurate rollback state)
    try:
        live_before = await flagsmith_service.fetch_single_environment_flag(req.target_env, req.flag_name)
        req.previous_present = live_before["present"]
        req.previous_enabled = live_before["enabled"]
        req.previous_value = live_before["value"]
    except FlagsmithAdapterError:
        pass

    prev_json = _serialize_state(req.previous_present, req.previous_enabled, req.previous_value)
    target_json = _serialize_state(True, req.proposed_enabled, req.proposed_value)

    # Execute through Flagsmith API and verify via immediate read-back
    try:
        verification = await flagsmith_service.update_and_verify_flag_state(
            env_id=req.target_env,
            flag_name=req.flag_name,
            enabled=req.proposed_enabled,
            value=req.proposed_value,
        )
        req.status = "APPLIED"
        req.verified_enabled = verification["enabled"]
        req.verified_value = verification["value"]
        req.executed_at = verification["verified_at"]
        req.execution_error = None

        db.add(
            AuditLog(
                action="RELEASE_APPLIED",
                details=(
                    f"Request #{req.id} executed & verified in Flagsmith ({req.target_env}): "
                    f"'{req.flag_name}' is now enabled={verification['enabled']}, value={verification['value']!r}."
                ),
                user=payload.reviewer,
                environment=req.target_env,
                flag_name=req.flag_name,
                approval_result="APPLIED",
                previous_state=prev_json,
                new_state=_serialize_state(True, verification["enabled"], verification["value"]),
            )
        )
        db.commit()
        db.refresh(req)
        return req

    except FlagsmithAdapterError as exc:
        req.status = "FAILED"
        req.executed_at = datetime.now(timezone.utc)
        req.execution_error = str(exc)

        db.add(
            AuditLog(
                action="RELEASE_EXECUTION_FAILED",
                details=f"Request #{req.id} failed Flagsmith execution/verification ({req.target_env}): {str(exc)}",
                user=payload.reviewer,
                environment=req.target_env,
                flag_name=req.flag_name,
                approval_result="FAILED",
                previous_state=prev_json,
                new_state=target_json,
            )
        )
        db.commit()
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc))


@router.post("/{request_id}/rollback", response_model=ApprovalResponse)
async def rollback_release(
    request_id: int,
    payload: RollbackRequest,
    db: Session = Depends(get_db),
):
    """
    Controlled rollback for an APPLIED release:
    - Requires explicit rollback confirmation (and production confirmation if applicable).
    - Reads current live Flagsmith state and blocks if concurrent changes occurred.
    - Restores previous state and verifies via immediate read-back before marking ROLLED_BACK.
    """
    req = db.query(ApprovalRequest).filter(ApprovalRequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Release request not found")

    if req.status != "APPLIED":
        raise HTTPException(
            status_code=400,
            detail=f"Only APPLIED releases can be rolled back (current status: '{req.status}').",
        )

    if not payload.confirm_rollback:
        raise HTTPException(
            status_code=400,
            detail="Explicit confirmation is required before rollback (confirm_rollback=true).",
        )

    if req.target_env == "production" and not payload.confirm_production:
        raise HTTPException(
            status_code=400,
            detail="Production rollback requires explicit production confirmation (confirm_production=true).",
        )

    if not req.previous_present or req.previous_enabled is None:
        raise HTTPException(
            status_code=400,
            detail="Cannot roll back: flag state prior to this release was absent or unverified.",
        )

    # Concurrent modification detection: read current Flagsmith state before writing
    try:
        live = await flagsmith_service.fetch_single_environment_flag(req.target_env, req.flag_name)
    except FlagsmithAdapterError as exc:
        db.add(
            AuditLog(
                action="ROLLBACK_FAILED",
                details=f"Rollback pre-check failed for Request #{req.id} ({req.target_env}): {str(exc)}",
                user=payload.actor,
                environment=req.target_env,
                flag_name=req.flag_name,
                approval_result="FAILED",
                previous_state=_serialize_state(True, req.verified_enabled, req.verified_value),
                new_state=_serialize_state(True, req.previous_enabled, req.previous_value),
            )
        )
        db.commit()
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc))

    live_val = _normalize_optional_value(live.get("value"))
    expected_val = _normalize_optional_value(req.verified_value)

    if (
        not live.get("present")
        or bool(live.get("enabled")) != bool(req.verified_enabled)
        or live_val != expected_val
    ):
        conflict_msg = (
            f"Concurrent modification detected in Flagsmith ({req.target_env}) for '{req.flag_name}'. "
            f"FlagPilot applied (enabled={req.verified_enabled}, value={expected_val!r}), "
            f"but live Flagsmith state is now (present={live.get('present')}, enabled={live.get('enabled')}, value={live_val!r}). "
            "Rollback aborted to avoid overwriting concurrent changes."
        )
        db.add(
            AuditLog(
                action="ROLLBACK_CONFLICT_DETECTED",
                details=conflict_msg,
                user=payload.actor,
                environment=req.target_env,
                flag_name=req.flag_name,
                approval_result="CONFLICT_BLOCKED",
                previous_state=_serialize_state(True, req.verified_enabled, expected_val),
                new_state=_serialize_state(live.get("present"), live.get("enabled"), live_val),
            )
        )
        db.commit()
        raise HTTPException(status_code=409, detail=conflict_msg)

    applied_json = _serialize_state(True, req.verified_enabled, expected_val)
    restore_json = _serialize_state(True, req.previous_enabled, req.previous_value)

    try:
        verification = await flagsmith_service.update_and_verify_flag_state(
            env_id=req.target_env,
            flag_name=req.flag_name,
            enabled=req.previous_enabled,
            value=req.previous_value,
        )
        req.status = "ROLLED_BACK"
        req.rolled_back_by = payload.actor
        req.rolled_back_at = verification["verified_at"]
        req.rollback_notes = payload.notes

        db.add(
            AuditLog(
                action="RELEASE_ROLLED_BACK",
                details=(
                    f"Request #{req.id} rolled back & verified in Flagsmith ({req.target_env}): "
                    f"'{req.flag_name}' restored to enabled={verification['enabled']}, value={verification['value']!r}."
                ),
                user=payload.actor,
                environment=req.target_env,
                flag_name=req.flag_name,
                approval_result="ROLLED_BACK",
                previous_state=applied_json,
                new_state=_serialize_state(True, verification["enabled"], verification["value"]),
            )
        )
        db.commit()
        db.refresh(req)
        return req

    except FlagsmithAdapterError as exc:
        db.add(
            AuditLog(
                action="ROLLBACK_FAILED",
                details=f"Rollback execution failed for Request #{req.id} ({req.target_env}): {str(exc)}",
                user=payload.actor,
                environment=req.target_env,
                flag_name=req.flag_name,
                approval_result="FAILED",
                previous_state=applied_json,
                new_state=restore_json,
            )
        )
        db.commit()
        raise HTTPException(status_code=exc.status_code or 502, detail=str(exc))


@router.get("/audit-logs", response_model=List[AuditLogResponse])
def list_audit_logs(db: Session = Depends(get_db)):
    """Returns the immutable audit trail of actions taken in FlagPilot."""
    return db.query(AuditLog).order_by(desc(AuditLog.timestamp)).limit(100).all()
