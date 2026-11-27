from typing import List
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.database import get_db
from app.models.audit import AuditLog
from app.schemas.flags import (
    EnvironmentFlagState,
    EnvironmentInfo,
    FlagComparisonItem,
    FlagComparisonResponse,
    FlagComparisonSummary,
    FlagDifferenceItem,
    FlagRiskAssessment,
    FlagsmithHealthInfo,
    OverallSafetyVerdict,
    ReleaseAssessRequest,
    ReleaseAssessResponse,
    SafetyReportResponse,
)
from app.services.comparison_engine import ENVIRONMENTS, build_environment_comparison
from app.services.flagsmith import flagsmith_service
from app.services.safety_engine import assess_proposed_release, evaluate_snapshot_safety

router = APIRouter(prefix="/flags", tags=["Flags"])


@router.get("/environments", response_model=List[EnvironmentInfo])
async def get_environments():
    """
    Returns normalized metadata and connection status for Development, Staging,
    and Production without exposing Flagsmith API keys or tokens.
    """
    snapshot = await flagsmith_service.gather_normalized_snapshot()
    return [EnvironmentInfo(**env) for env in snapshot["environments"]]


@router.get("/compare", response_model=FlagComparisonResponse)
async def compare_flags(db: Session = Depends(get_db)):
    """
    Fetches real feature flags across configured Flagsmith environments, runs the
    deterministic Environment Comparison & Release Safety Engine, logs the
    inspection in SQLite, and returns normalized comparison + risk data.
    """
    snapshot = await flagsmith_service.gather_normalized_snapshot()
    comparison_report = build_environment_comparison(snapshot)
    safety_report = evaluate_snapshot_safety(comparison_report, assessed_at=comparison_report["compared_at"])

    env_results = snapshot["env_results"]
    reachable_envs = comparison_report["fetched_environments"]

    # Record inspection in SQLite audit trail
    log_entry = AuditLog(
        action="FLAG_DIFF_INSPECTION",
        details=(
            f"Inspected Flagsmith environments (reachable: {', '.join(reachable_envs) or 'none'}; "
            f"overall risk: {safety_report['overall_risk']})"
        ),
        user="FlagPilot System",
    )
    db.add(log_entry)
    db.commit()

    comparisons: List[FlagComparisonItem] = []
    matched_count = 0
    warning_count = 0
    critical_count = 0
    unknown_count = 0

    for report in comparison_report["flag_reports"]:
        name = report["flag_name"]
        assessment = safety_report["flag_assessments"][name]
        drift_status = assessment["drift_status"]

        if drift_status == "CRITICAL_DRIFT":
            critical_count += 1
        elif drift_status == "WARNING":
            warning_count += 1
        elif drift_status == "UNKNOWN":
            unknown_count += 1
        else:
            matched_count += 1

        states = report["states"]
        dev = states["development"]
        stg = states["staging"]
        prd = states["production"]

        comparisons.append(
            FlagComparisonItem(
                flag_name=name,
                feature_id=report.get("feature_id"),
                feature_type=report.get("feature_type", "STANDARD"),
                description=report.get("description"),
                is_server_key_only=report.get("is_server_key_only"),
                environments={
                    env_id: EnvironmentFlagState(**states[env_id])
                    for env_id in ENVIRONMENTS
                },
                dev_enabled=dev["enabled"] if dev["present"] else None,
                staging_enabled=stg["enabled"] if stg["present"] else None,
                prod_enabled=prd["enabled"] if prd["present"] else None,
                dev_value=dev["value"] if dev["present"] else None,
                staging_value=stg["value"] if stg["present"] else None,
                prod_value=prd["value"] if prd["present"] else None,
                present_in=report["present_in"],
                missing_in=report["missing_in"],
                unverified_in=report["unverified_in"],
                differences=[FlagDifferenceItem(**d) for d in report["differences"]],
                drift_status=drift_status,
                risk_level=assessment["risk_level"],
                drift_reasons=[r["description"] for r in assessment["triggered_rules"]]
                if assessment["risk_level"] != "LOW"
                else [],
                recommendation=assessment["recommendation"],
                risk_assessment=FlagRiskAssessment(**assessment),
            )
        )

    return FlagComparisonResponse(
        assessed_at=safety_report["assessed_at"],
        flagsmith_health=FlagsmithHealthInfo(**snapshot["flagsmith_health"]),
        auth_mode=snapshot["auth_mode"],
        project=snapshot["project"],
        environment_status={
            env: {
                "configured": info["configured"],
                "reachable": info["reachable"],
                "flag_count": len(info["flags"]),
                "source": info["source"],
                "fetched_at": info["fetched_at"],
                "error": info["error"],
            }
            for env, info in env_results.items()
        },
        environments=[EnvironmentInfo(**env) for env in snapshot["environments"]],
        flags_detected_count=len(comparisons),
        summary=FlagComparisonSummary(
            matched=matched_count,
            warning=warning_count,
            critical_drift=critical_count,
            unknown=unknown_count,
        ),
        overall_safety=OverallSafetyVerdict(
            assessed_at=safety_report["assessed_at"],
            overall_risk=safety_report["overall_risk"],
            safe_to_release=safety_report["safe_to_release"],
            plain_english_explanation=safety_report["plain_english_explanation"],
            risk_counts=safety_report["risk_counts"],
            fetch_complete=safety_report["fetch_complete"],
            incomplete_environments=safety_report["incomplete_environments"],
        ),
        difference_report={
            "compared_at": comparison_report["compared_at"],
            "fetch_complete": comparison_report["fetch_complete"],
            "fetched_environments": comparison_report["fetched_environments"],
            "incomplete_environments": comparison_report["incomplete_environments"],
            "total_flags": comparison_report["total_flags"],
            "flags_with_differences": comparison_report["flags_with_differences"],
            "missing_flag_count": comparison_report["missing_flag_count"],
        },
        comparisons=comparisons,
    )


@router.get("/safety-report", response_model=SafetyReportResponse)
async def get_safety_report():
    """
    Generates a complete structured Difference Report and Deterministic Release
    Safety Assessment across Development, Staging, and Production with full
    source snapshots and timestamps.
    """
    snapshot = await flagsmith_service.gather_normalized_snapshot()
    comparison_report = build_environment_comparison(snapshot)
    safety_report = evaluate_snapshot_safety(comparison_report, assessed_at=comparison_report["compared_at"])

    assessments = [
        FlagRiskAssessment(**safety_report["flag_assessments"][report["flag_name"]])
        for report in comparison_report["flag_reports"]
    ]

    return SafetyReportResponse(
        assessed_at=safety_report["assessed_at"],
        overall_risk=safety_report["overall_risk"],
        safe_to_release=safety_report["safe_to_release"],
        plain_english_explanation=safety_report["plain_english_explanation"],
        risk_counts=safety_report["risk_counts"],
        fetch_complete=comparison_report["fetch_complete"],
        fetched_environments=comparison_report["fetched_environments"],
        incomplete_environments=comparison_report["incomplete_environments"],
        environment_sources=comparison_report["environment_sources"],
        total_flags=comparison_report["total_flags"],
        flags_with_differences=comparison_report["flags_with_differences"],
        missing_flag_count=comparison_report["missing_flag_count"],
        flag_assessments=assessments,
        flag_differences=comparison_report["flag_reports"],
    )


@router.post("/assess-release", response_model=ReleaseAssessResponse)
async def assess_release(payload: ReleaseAssessRequest):
    """
    Deterministically assesses a proposed flag promotion/change against real
    Flagsmith environment data before approval.
    """
    if payload.target_env not in ENVIRONMENTS or payload.source_env not in ENVIRONMENTS:
        raise HTTPException(
            status_code=400,
            detail="source_env and target_env must be one of: development, staging, production",
        )

    snapshot = await flagsmith_service.gather_normalized_snapshot()
    comparison_report = build_environment_comparison(snapshot)
    result = assess_proposed_release(
        flag_name=payload.flag_name.strip(),
        source_env=payload.source_env,
        target_env=payload.target_env,
        proposed_enabled=payload.proposed_enabled,
        proposed_value=payload.proposed_value,
        comparison_report=comparison_report,
    )
    return ReleaseAssessResponse(**result)
