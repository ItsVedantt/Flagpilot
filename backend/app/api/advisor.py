from typing import Optional
from fastapi import APIRouter, Depends
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.audit import ApprovalRequest, AuditLog
from app.schemas.flags import (
    AdvisorAnalyzeRequest,
    AdvisorAnalyzeResponse,
    AdvisorStatusResponse,
)
from app.services.ai_advisor import ai_advisor_service
from app.services.comparison_engine import build_environment_comparison
from app.services.flagsmith import flagsmith_service
from app.services.safety_engine import assess_proposed_release, evaluate_snapshot_safety

router = APIRouter(prefix="/advisor", tags=["AI Release Advisor"])


@router.get("/status", response_model=AdvisorStatusResponse)
def get_advisor_status():
    """
    Returns non-secret AI Release Advisor configuration status.
    Never exposes raw API keys and always affirms read-only advisory guarantees.
    """
    return ai_advisor_service.get_status()


@router.post("/analyze", response_model=AdvisorAnalyzeResponse)
async def analyze_release_posture(
    payload: Optional[AdvisorAnalyzeRequest] = None,
    db: Session = Depends(get_db),
):
    """
    Retrieves real Flagsmith comparison telemetry, deterministic safety verdicts,
    and SQLite audit/approval history, then returns structured advisory guidance.
    Falls back cleanly to deterministic rule-based guidance whenever an LLM key is
    absent, fails, or produces ungrounded output.
    """
    req = payload or AdvisorAnalyzeRequest()

    snapshot = await flagsmith_service.gather_normalized_snapshot()
    comparison_report = build_environment_comparison(snapshot)
    safety_report = evaluate_snapshot_safety(comparison_report)

    proposed_assessment = None
    if req.flag_name and req.target_env is not None and req.proposed_enabled is not None:
        source_env = req.source_env or "staging"
        proposed_assessment = assess_proposed_release(
            flag_name=req.flag_name,
            source_env=source_env,
            target_env=req.target_env,
            proposed_enabled=req.proposed_enabled,
            proposed_value=req.proposed_value,
            comparison_report=comparison_report,
        )

    recent_logs = db.query(AuditLog).order_by(desc(AuditLog.timestamp)).limit(25).all()
    recent_approvals = db.query(ApprovalRequest).order_by(desc(ApprovalRequest.created_at)).limit(15).all()

    return await ai_advisor_service.analyze(
        comparison_report=comparison_report,
        safety_report=safety_report,
        flagsmith_health=snapshot.get("flagsmith_health"),
        audit_logs=recent_logs,
        approvals=recent_approvals,
        flag_name=req.flag_name,
        source_env=req.source_env,
        target_env=req.target_env,
        proposed_enabled=req.proposed_enabled,
        proposed_value=req.proposed_value,
        proposed_assessment=proposed_assessment,
        prefer_fallback=req.prefer_fallback,
    )
