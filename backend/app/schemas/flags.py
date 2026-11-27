from datetime import datetime, timezone
import re
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

EnvironmentLiteral = Literal["development", "staging", "production"]
FLAG_NAME_PATTERN = re.compile(r"^[A-Za-z0-9_.\-]+$")


class FlagsmithHealthInfo(BaseModel):
    reachable: bool = False
    url: str
    status_code: Optional[int] = None
    error: Optional[str] = None
    checked_at: Optional[datetime] = None


class HealthResponse(BaseModel):
    status: str = "healthy"
    version: str = "1.0.0"
    timestamp: datetime
    database: str = "connected"
    flagsmith_configured: bool = False
    management_token_configured: bool = False
    environments_configured: Dict[str, bool] = Field(default_factory=dict)
    flagsmith_instance: Optional[FlagsmithHealthInfo] = None


class ApprovalCreate(BaseModel):
    flag_name: str = Field(min_length=1, max_length=128)
    source_env: EnvironmentLiteral
    target_env: EnvironmentLiteral
    proposed_enabled: bool
    proposed_value: Optional[str] = Field(default=None, max_length=2000)
    requester: str = Field(default="Developer", min_length=1, max_length=64)
    reason: str = Field(min_length=3, max_length=1000)

    @field_validator("flag_name")
    @classmethod
    def _validate_flag_name(cls, v: str) -> str:
        clean = v.strip()
        if not clean or not FLAG_NAME_PATTERN.match(clean):
            raise ValueError(
                "flag_name must contain only letters, numbers, underscores, hyphens, or dots."
            )
        return clean

    @field_validator("requester", "reason")
    @classmethod
    def _strip_required_text(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("Field cannot be blank.")
        return clean


class ApprovalAction(BaseModel):
    action: Literal["APPROVE", "REJECT", "approve", "reject"]
    reviewer: str = Field(default="Release Manager", min_length=1, max_length=64)
    notes: Optional[str] = Field(default=None, max_length=1000)
    confirm_production: bool = False

    @field_validator("reviewer")
    @classmethod
    def _strip_reviewer(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("reviewer cannot be blank.")
        return clean


class RollbackRequest(BaseModel):
    actor: str = Field(default="Release Manager", min_length=1, max_length=64)
    notes: Optional[str] = Field(default=None, max_length=1000)
    confirm_rollback: bool = False
    confirm_production: bool = False

    @field_validator("actor")
    @classmethod
    def _strip_actor(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("actor cannot be blank.")
        return clean


class ApprovalResponse(BaseModel):
    id: int
    flag_name: str
    source_env: str
    target_env: str
    proposed_enabled: bool
    proposed_value: Optional[str] = None
    requester: str
    status: str
    reason: str
    created_at: datetime
    previous_present: Optional[bool] = None
    previous_enabled: Optional[bool] = None
    previous_value: Optional[str] = None
    risk_level: Optional[str] = None
    risk_summary: Optional[str] = None
    reviewed_by: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    notes: Optional[str] = None
    verified_enabled: Optional[bool] = None
    verified_value: Optional[str] = None
    executed_at: Optional[datetime] = None
    execution_error: Optional[str] = None
    rolled_back_by: Optional[str] = None
    rolled_back_at: Optional[datetime] = None
    rollback_notes: Optional[str] = None

    @field_validator("created_at", "reviewed_at", "executed_at", "rolled_back_at", mode="after")
    @classmethod
    def _ensure_utc_datetimes(cls, v: Optional[datetime]) -> Optional[datetime]:
        if v is not None and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v

    class Config:
        from_attributes = True


class AuditLogResponse(BaseModel):
    id: int
    action: str
    details: str
    user: str
    timestamp: datetime
    environment: Optional[str] = None
    flag_name: Optional[str] = None
    approval_result: Optional[str] = None
    previous_state: Optional[str] = None
    new_state: Optional[str] = None

    @field_validator("timestamp", mode="after")
    @classmethod
    def _ensure_utc_timestamp(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v

    class Config:
        from_attributes = True


class EnvironmentInfo(BaseModel):
    id: str
    name: str
    configured: bool
    reachable: bool = False
    flag_count: int = 0
    description: str
    source: str = "not_configured"
    fetched_at: Optional[datetime] = None
    flagsmith_env_id: Optional[int] = None
    use_v2_feature_versioning: Optional[bool] = None
    hide_sensitive_data: Optional[bool] = None
    minimum_change_request_approvals: Optional[int] = None
    error: Optional[str] = None


class EnvironmentFlagState(BaseModel):
    present: bool = False
    fetch_ok: bool = True
    enabled: Optional[bool] = None
    value: Optional[str] = None
    variant: Optional[str] = None
    reason: Optional[str] = None
    fetched_at: Optional[datetime] = None
    error: Optional[str] = None


class TriggeredRule(BaseModel):
    rule_id: str
    severity: str  # "HIGH", "MEDIUM", "LOW", "UNKNOWN"
    description: str


class FlagDifferenceItem(BaseModel):
    category: str  # "MISSING_FLAG", "ENABLED_STATE", "CONFIG_VALUE", "FETCH_INCOMPLETE"
    environments: List[str] = Field(default_factory=list)
    summary: str
    details: Dict[str, Any] = Field(default_factory=dict)


class FlagRiskAssessment(BaseModel):
    flag_name: str
    risk_level: str  # "HIGH", "MEDIUM", "LOW", "UNKNOWN"
    drift_status: str  # "MATCH", "WARNING", "CRITICAL_DRIFT", "UNKNOWN"
    is_safe_to_release: bool
    triggered_rules: List[TriggeredRule] = Field(default_factory=list)
    plain_english_explanation: str
    recommendation: str
    assessed_at: datetime
    source_data: Dict[str, Any] = Field(default_factory=dict)


class FlagComparisonItem(BaseModel):
    flag_name: str
    feature_id: Optional[int] = None
    feature_type: str = "STANDARD"
    description: Optional[str] = None
    is_server_key_only: Optional[bool] = None
    environments: Dict[str, EnvironmentFlagState] = Field(default_factory=dict)
    dev_enabled: Optional[bool] = None
    staging_enabled: Optional[bool] = None
    prod_enabled: Optional[bool] = None
    dev_value: Optional[str] = None
    staging_value: Optional[str] = None
    prod_value: Optional[str] = None
    present_in: List[str] = Field(default_factory=list)
    missing_in: List[str] = Field(default_factory=list)
    unverified_in: List[str] = Field(default_factory=list)
    differences: List[FlagDifferenceItem] = Field(default_factory=list)
    drift_status: str
    risk_level: str = "UNKNOWN"
    drift_reasons: List[str] = Field(default_factory=list)
    recommendation: str
    risk_assessment: Optional[FlagRiskAssessment] = None


class FlagComparisonSummary(BaseModel):
    matched: int = 0
    warning: int = 0
    critical_drift: int = 0
    unknown: int = 0


class OverallSafetyVerdict(BaseModel):
    assessed_at: datetime
    overall_risk: str
    safe_to_release: bool
    plain_english_explanation: str
    risk_counts: Dict[str, int] = Field(default_factory=dict)
    fetch_complete: bool = False
    incomplete_environments: List[str] = Field(default_factory=list)


class FlagComparisonResponse(BaseModel):
    assessed_at: datetime
    flagsmith_health: FlagsmithHealthInfo
    auth_mode: Dict[str, Any] = Field(default_factory=dict)
    project: Optional[Dict[str, Any]] = None
    environment_status: Dict[str, Any] = Field(default_factory=dict)
    environments: List[EnvironmentInfo] = Field(default_factory=list)
    flags_detected_count: int = 0
    summary: FlagComparisonSummary = Field(default_factory=FlagComparisonSummary)
    overall_safety: Optional[OverallSafetyVerdict] = None
    difference_report: Dict[str, Any] = Field(default_factory=dict)
    comparisons: List[FlagComparisonItem] = Field(default_factory=list)


class SafetyReportResponse(BaseModel):
    assessed_at: datetime
    overall_risk: str
    safe_to_release: bool
    plain_english_explanation: str
    risk_counts: Dict[str, int] = Field(default_factory=dict)
    fetch_complete: bool
    fetched_environments: List[str] = Field(default_factory=list)
    incomplete_environments: List[str] = Field(default_factory=list)
    environment_sources: Dict[str, Any] = Field(default_factory=dict)
    total_flags: int = 0
    flags_with_differences: int = 0
    missing_flag_count: int = 0
    flag_assessments: List[FlagRiskAssessment] = Field(default_factory=list)
    flag_differences: List[Dict[str, Any]] = Field(default_factory=list)


class ReleaseAssessRequest(BaseModel):
    flag_name: str = Field(min_length=1, max_length=128)
    source_env: EnvironmentLiteral
    target_env: EnvironmentLiteral
    proposed_enabled: bool
    proposed_value: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("flag_name")
    @classmethod
    def _validate_flag(cls, v: str) -> str:
        clean = v.strip()
        if not clean or not FLAG_NAME_PATTERN.match(clean):
            raise ValueError("Invalid flag_name format.")
        return clean


class ReleaseAssessResponse(BaseModel):
    flag_name: str
    source_env: str
    target_env: str
    proposed_enabled: bool
    proposed_value: Optional[str] = None
    risk_level: str
    is_safe_to_release: bool
    triggered_rules: List[TriggeredRule] = Field(default_factory=list)
    plain_english_explanation: str
    assessed_at: datetime
    source_data: Dict[str, Any] = Field(default_factory=dict)


class AdvisorStatusResponse(BaseModel):
    configured_provider: str
    active_provider: str
    active_mode: Literal["llm", "rule_based_fallback"]
    llm_api_key_configured: bool
    model: str
    base_url_configured: bool
    advisory_only: bool = True
    can_modify_flags: bool = False
    can_bypass_approval: bool = False


class AdvisorAnalyzeRequest(BaseModel):
    flag_name: Optional[str] = Field(default=None, max_length=128)
    source_env: Optional[EnvironmentLiteral] = None
    target_env: Optional[EnvironmentLiteral] = None
    proposed_enabled: Optional[bool] = None
    proposed_value: Optional[str] = Field(default=None, max_length=2000)
    prefer_fallback: bool = False

    @field_validator("flag_name")
    @classmethod
    def _validate_optional_flag(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        clean = v.strip()
        if not clean:
            return None
        if not FLAG_NAME_PATTERN.match(clean):
            raise ValueError("Invalid flag_name format.")
        return clean


class AdvisorNarrativeOutput(BaseModel):
    environment_differences_summary: str
    risk_rating_explanation: str
    release_checklist: List[str] = Field(default_factory=list)
    suggested_next_actions: List[str] = Field(default_factory=list)
    audit_summary: str
    referenced_flags: List[str] = Field(default_factory=list)


class AdvisorDataAvailability(BaseModel):
    flagsmith_reachable: bool
    fetch_complete: bool
    fetched_environments: List[str] = Field(default_factory=list)
    incomplete_environments: List[str] = Field(default_factory=list)
    total_flags: int = 0
    flags_with_differences: int = 0
    missing_flag_count: int = 0
    audit_events_count: int = 0
    approvals_count: int = 0
    snapshot_at: Optional[datetime] = None


class AdvisorSafetyGuarantees(BaseModel):
    advisory_only: bool = True
    can_modify_flags: bool = False
    can_bypass_approval: bool = False
    grounded_in_retrieved_data: bool = True
    deterministic_verdict_authoritative: bool = True


class AdvisorDeterministicBaseline(BaseModel):
    assessed_at: Optional[datetime] = None
    overall_risk: str
    safe_to_release: bool
    plain_english_explanation: str
    risk_counts: Dict[str, int] = Field(default_factory=dict)
    focused_flag_assessment: Optional[Dict[str, Any]] = None
    proposed_release_assessment: Optional[Dict[str, Any]] = None
    rule_based_advice: AdvisorNarrativeOutput


class AdvisorAnalyzeResponse(BaseModel):
    generated_at: datetime
    mode: Literal["llm", "rule_based_fallback"]
    provider: str
    model: Optional[str] = None
    fallback_reason: Optional[str] = None
    advisory_only: bool = True
    safety_guarantees: AdvisorSafetyGuarantees
    data_availability: AdvisorDataAvailability
    analysis: AdvisorNarrativeOutput
    deterministic_baseline: AdvisorDeterministicBaseline
