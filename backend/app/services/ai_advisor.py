import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.config import Settings, settings as default_settings
from app.services.comparison_engine import ENV_LABELS, ENVIRONMENTS

SYSTEM_PROMPT = """You are FlagPilot's read-only AI Release Advisor.

CRITICAL SAFETY & GROUNDING RULES:
1. You are STRICTLY ADVISORY. You CANNOT modify feature flags, bypass human approval, execute releases, or override deterministic safety verdicts.
2. ALL factual claims (flag names, enabled/disabled states, config values, risk ratings, triggered rule IDs, environment reachability, audit events, approval statuses) MUST come strictly from the JSON telemetry provided in the user message.
3. NEVER invent, extrapolate, or guess flag names, states, values, timestamps, or audit events.
4. If Flagsmith is unreachable, data is incomplete, zero flags exist, or zero audit events exist, explicitly say that the data is unavailable/incomplete.
5. Output ONLY a single valid JSON object (no markdown outside JSON) with these exact keys:
{
  "environment_differences_summary": "string - plain English explanation of differences across Development, Staging, and Production grounded in the retrieved flags",
  "risk_rating_explanation": "string - plain English explanation of why the current configuration and/or proposed release received its deterministic risk rating",
  "release_checklist": ["array of 3-7 concise actionable verification checklist strings tailored to the actual flags and environments"],
  "suggested_next_actions": ["array of 2-5 concise advisory next steps for developers/reviewers"],
  "audit_summary": "string - plain English summary of retrieved SQLite audit logs and approval requests, or explicit note if none exist",
  "referenced_flags": ["array of exact flag_name strings mentioned from the retrieved telemetry; empty array if none"]
}"""


def _serialize_dt(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc).isoformat()
        return value.isoformat()
    return str(value)


def _format_env_state(state: Optional[Dict[str, Any]]) -> str:
    if not state or not isinstance(state, dict):
        return "UNKNOWN (unavailable)"
    if state.get("error"):
        return f"ERROR ({state.get('error')})"
    present = state.get("present")
    if present is None:
        present = state.get("exists")
    if present is False:
        return "MISSING"
    enabled = state.get("enabled")
    if enabled is None:
        return "UNKNOWN"
    status_word = "ON" if enabled else "OFF"
    val = state.get("value")
    if val is not None and str(val) != "":
        return f"{status_word} (value={val!r})"
    return status_word


def _extract_known_flags(
    comparison_report: Dict[str, Any],
    safety_report: Dict[str, Any],
) -> List[str]:
    names: List[str] = []
    seen = set()
    for rep in comparison_report.get("flag_reports") or []:
        if isinstance(rep, dict):
            name = rep.get("flag_name") or rep.get("name")
            if name and name not in seen:
                seen.add(name)
                names.append(name)
    flag_assessments = safety_report.get("flag_assessments") or {}
    if isinstance(flag_assessments, dict):
        for name in flag_assessments.keys():
            if name and name not in seen:
                seen.add(name)
                names.append(name)
    return names


def _summarize_audit_record(row: Any) -> Dict[str, Any]:
    if isinstance(row, dict):
        return {
            "id": row.get("id"),
            "action": row.get("action"),
            "flag_name": row.get("flag_name"),
            "environment": row.get("environment"),
            "user": row.get("user"),
            "approval_result": row.get("approval_result"),
            "previous_state": row.get("previous_state"),
            "new_state": row.get("new_state"),
            "details": row.get("details"),
            "timestamp": _serialize_dt(row.get("timestamp")),
        }
    return {
        "id": getattr(row, "id", None),
        "action": getattr(row, "action", None),
        "flag_name": getattr(row, "flag_name", None),
        "environment": getattr(row, "environment", None),
        "user": getattr(row, "user", None),
        "approval_result": getattr(row, "approval_result", None),
        "previous_state": getattr(row, "previous_state", None),
        "new_state": getattr(row, "new_state", None),
        "details": getattr(row, "details", None),
        "timestamp": _serialize_dt(getattr(row, "timestamp", None)),
    }


def _summarize_approval_record(row: Any) -> Dict[str, Any]:
    if isinstance(row, dict):
        return {
            "id": row.get("id"),
            "flag_name": row.get("flag_name"),
            "source_env": row.get("source_env"),
            "target_env": row.get("target_env"),
            "proposed_enabled": row.get("proposed_enabled"),
            "proposed_value": row.get("proposed_value"),
            "requester": row.get("requester"),
            "status": row.get("status"),
            "risk_level": row.get("risk_level"),
            "created_at": _serialize_dt(row.get("created_at")),
            "executed_at": _serialize_dt(row.get("executed_at")),
            "execution_error": row.get("execution_error"),
            "rolled_back_at": _serialize_dt(row.get("rolled_back_at")),
        }
    return {
        "id": getattr(row, "id", None),
        "flag_name": getattr(row, "flag_name", None),
        "source_env": getattr(row, "source_env", None),
        "target_env": getattr(row, "target_env", None),
        "proposed_enabled": getattr(row, "proposed_enabled", None),
        "proposed_value": getattr(row, "proposed_value", None),
        "requester": getattr(row, "requester", None),
        "status": getattr(row, "status", None),
        "risk_level": getattr(row, "risk_level", None),
        "created_at": _serialize_dt(getattr(row, "created_at", None)),
        "executed_at": _serialize_dt(getattr(row, "executed_at", None)),
        "execution_error": getattr(row, "execution_error", None),
        "rolled_back_at": _serialize_dt(getattr(row, "rolled_back_at", None)),
    }


def build_grounded_context_bundle(
    comparison_report: Dict[str, Any],
    safety_report: Dict[str, Any],
    flagsmith_health: Optional[Dict[str, Any]] = None,
    audit_logs: Optional[List[Any]] = None,
    approvals: Optional[List[Any]] = None,
    flag_name: Optional[str] = None,
    source_env: Optional[str] = None,
    target_env: Optional[str] = None,
    proposed_enabled: Optional[bool] = None,
    proposed_value: Optional[str] = None,
    proposed_assessment: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Constructs a strictly read-only, sanitized context bundle from verified
    FlagPilot backend data for both deterministic and LLM advisory generation.
    """
    audit_items = [_summarize_audit_record(r) for r in (audit_logs or [])][:25]
    approval_items = [_summarize_approval_record(r) for r in (approvals or [])][:15]
    known_flags = _extract_known_flags(comparison_report, safety_report)
    flag_assessments = safety_report.get("flag_assessments") or {}
    reports_by_name = {
        (rep.get("flag_name") or rep.get("name")): rep
        for rep in (comparison_report.get("flag_reports") or [])
        if isinstance(rep, dict) and (rep.get("flag_name") or rep.get("name"))
    }

    flags_payload: List[Dict[str, Any]] = []
    for name in known_flags:
        rep = reports_by_name.get(name, {})
        ass = flag_assessments.get(name, {}) if isinstance(flag_assessments, dict) else {}
        src_envs = (ass.get("source_data") or {}).get("environments") or rep.get("environments") or {}
        env_summary = {env_key: _format_env_state(src_envs.get(env_key)) for env_key in ENVIRONMENTS}
        diffs = []
        for d in rep.get("differences") or []:
            if isinstance(d, dict):
                diffs.append(
                    d.get("description")
                    or d.get("summary")
                    or d.get("detail")
                    or d.get("category")
                    or str(d)
                )
        flags_payload.append(
            {
                "flag_name": name,
                "risk_level": ass.get("risk_level", "UNKNOWN"),
                "drift_status": ass.get("drift_status", "UNKNOWN"),
                "is_safe_to_release": bool(ass.get("is_safe_to_release", False)),
                "triggered_rules": [
                    {
                        "rule_id": r.get("rule_id"),
                        "severity": r.get("severity"),
                        "explanation": r.get("explanation"),
                    }
                    for r in (ass.get("triggered_rules") or [])
                    if isinstance(r, dict)
                ],
                "plain_english_explanation": ass.get("plain_english_explanation", ""),
                "environments": env_summary,
                "has_differences": bool(rep.get("has_differences", False)),
                "differences": diffs,
            }
        )

    health_reachable = bool((flagsmith_health or {}).get("reachable", True))
    incomplete_envs = list(comparison_report.get("incomplete_environments") or [])
    fetch_complete = bool(comparison_report.get("fetch_complete", False))

    focused_flag_data: Optional[Dict[str, Any]] = None
    if flag_name:
        matched = next((f for f in flags_payload if f["flag_name"] == flag_name), None)
        focused_flag_data = matched if matched else {"flag_name": flag_name, "found_in_snapshot": False}

    proposed_payload: Optional[Dict[str, Any]] = None
    if proposed_assessment:
        proposed_payload = {
            "flag_name": proposed_assessment.get("flag_name"),
            "source_env": proposed_assessment.get("source_env"),
            "target_env": proposed_assessment.get("target_env"),
            "proposed_enabled": proposed_assessment.get("proposed_enabled"),
            "proposed_value": proposed_assessment.get("proposed_value"),
            "risk_level": proposed_assessment.get("risk_level"),
            "is_safe_to_release": proposed_assessment.get("is_safe_to_release"),
            "triggered_rules": [
                {
                    "rule_id": r.get("rule_id"),
                    "severity": r.get("severity"),
                    "explanation": r.get("explanation"),
                }
                for r in (proposed_assessment.get("triggered_rules") or [])
                if isinstance(r, dict)
            ],
            "plain_english_explanation": proposed_assessment.get("plain_english_explanation"),
            "assessed_at": _serialize_dt(proposed_assessment.get("assessed_at")),
        }

    return {
        "data_availability": {
            "flagsmith_reachable": health_reachable,
            "fetch_complete": fetch_complete,
            "fetched_environments": list(comparison_report.get("fetched_environments") or []),
            "incomplete_environments": incomplete_envs,
            "total_flags": int(comparison_report.get("total_flags") or 0),
            "flags_with_differences": int(comparison_report.get("flags_with_differences") or 0),
            "missing_flag_count": int(comparison_report.get("missing_flag_count") or 0),
            "audit_events_count": len(audit_items),
            "approvals_count": len(approval_items),
            "snapshot_at": _serialize_dt(comparison_report.get("compared_at")),
        },
        "overall_safety": {
            "assessed_at": _serialize_dt(safety_report.get("assessed_at")),
            "overall_risk": safety_report.get("overall_risk", "UNKNOWN"),
            "safe_to_release": bool(safety_report.get("safe_to_release", False)),
            "plain_english_explanation": safety_report.get("plain_english_explanation", ""),
            "risk_counts": dict(safety_report.get("risk_counts") or {}),
        },
        "focus_request": {
            "flag_name": flag_name,
            "source_env": source_env,
            "target_env": target_env,
            "proposed_enabled": proposed_enabled,
            "proposed_value": proposed_value,
        },
        "focused_flag": focused_flag_data,
        "proposed_release": proposed_payload,
        "flags": flags_payload,
        "audit_events": audit_items,
        "approvals": approval_items,
    }


def generate_rule_based_advice(context_bundle: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deterministic rule-based Release Advisor that operates solely on retrieved
    FlagPilot telemetry. Used both as a fallback when no LLM API key/provider is
    available and as a baseline reference.
    """
    avail = context_bundle["data_availability"]
    overall = context_bundle["overall_safety"]
    flags: List[Dict[str, Any]] = context_bundle["flags"]
    focus_req = context_bundle["focus_request"]
    focused = context_bundle["focused_flag"]
    proposed = context_bundle["proposed_release"]
    audit_events: List[Dict[str, Any]] = context_bundle["audit_events"]
    approvals: List[Dict[str, Any]] = context_bundle["approvals"]

    reachable = avail["flagsmith_reachable"]
    fetch_complete = avail["fetch_complete"]
    incomplete_envs = avail["incomplete_environments"]
    total_flags = avail["total_flags"]
    diff_count = avail["flags_with_differences"]
    missing_count = avail["missing_flag_count"]

    referenced_flags: List[str] = []

    def _ref(name: Optional[str]) -> None:
        if name and any(f["flag_name"] == name for f in flags) and name not in referenced_flags:
            referenced_flags.append(name)

    # 1. Explain environment differences in plain English
    if not reachable and total_flags == 0:
        env_diff_summary = (
            "Flagsmith instance data is currently unavailable or unreachable, so live feature flag states "
            "across Development, Staging, and Production could not be retrieved."
        )
    elif total_flags == 0:
        env_diff_summary = (
            "No feature flags were returned from the configured Flagsmith environments. "
            "Environment differences cannot be evaluated until at least one feature flag is retrieved."
        )
    else:
        intro = (
            f"Evaluated {total_flags} retrieved feature flag(s): {diff_count} show differences across environments"
            f" and {missing_count} have missing environment definitions."
        )
        if not fetch_complete and incomplete_envs:
            missing_labels = ", ".join(ENV_LABELS.get(e, e) for e in incomplete_envs)
            intro += f" Telemetry is incomplete for {missing_labels}."

        details: List[str] = []
        if focused and focused.get("found_in_snapshot") is False:
            details.append(
                f"Requested flag '{focused['flag_name']}' was not found in the retrieved Flagsmith snapshot."
            )
        elif focused:
            _ref(focused["flag_name"])
            envs = focused["environments"]
            details.append(
                f"Focused flag '{focused['flag_name']}' currently reads Development={envs['development']}, "
                f"Staging={envs['staging']}, Production={envs['production']}."
            )
            if focused["differences"]:
                details.append(f"Detected differences: {'; '.join(focused['differences'])}.")

        drifted = [
            f
            for f in flags
            if f["has_differences"] and (not focused or f["flag_name"] != focused.get("flag_name"))
        ]
        for f in drifted[:4]:
            _ref(f["flag_name"])
            envs = f["environments"]
            details.append(
                f"'{f['flag_name']}' ({f['risk_level']}): Dev={envs['development']}, "
                f"Staging={envs['staging']}, Prod={envs['production']}."
            )
        if not drifted and diff_count == 0 and fetch_complete:
            for f in flags[:3]:
                _ref(f["flag_name"])
            details.append("All compared flags currently match across Development, Staging, and Production.")

        env_diff_summary = " ".join([intro] + details)

    # 2. Explain why a particular configuration received a risk rating
    risk_parts: List[str] = [
        f"Deterministic safety engine rates overall posture as {overall['overall_risk']} "
        f"(safe_to_release={overall['safe_to_release']}). {overall['plain_english_explanation']}"
    ]
    if focused and focused.get("found_in_snapshot") is not False:
        _ref(focused["flag_name"])
        rules_str = ", ".join(
            r.get("rule_id") for r in focused.get("triggered_rules", []) if r.get("rule_id")
        )
        risk_parts.append(
            f"For '{focused['flag_name']}', current snapshot risk is {focused['risk_level']}"
            + (f" (triggered rule(s): {rules_str})" if rules_str else "")
            + f": {focused['plain_english_explanation']}"
        )
    if proposed:
        _ref(proposed.get("flag_name"))
        p_rules = ", ".join(
            r.get("rule_id") for r in proposed.get("triggered_rules", []) if r.get("rule_id")
        )
        target_label = ENV_LABELS.get(proposed.get("target_env") or "", proposed.get("target_env") or "")
        state_word = "ON" if proposed.get("proposed_enabled") else "OFF"
        risk_parts.append(
            f"Simulated release of '{proposed.get('flag_name')}' -> {target_label} ({state_word}, "
            f"value={proposed.get('proposed_value')!r}) is rated {proposed.get('risk_level')} "
            + (f"[{p_rules}]" if p_rules else "")
            + f": {proposed.get('plain_english_explanation')}"
        )
    risk_rating_explanation = " ".join(risk_parts)

    # 3. Generate a context-aware release checklist
    checklist: List[str] = []
    if not reachable or not fetch_complete:
        incomplete_names = ", ".join(ENV_LABELS.get(e, e) for e in incomplete_envs) or "Flagsmith environments"
        checklist.append(f"Restore complete read connectivity for {incomplete_names} before releasing.")
    if focus_req.get("flag_name"):
        if focused and focused.get("found_in_snapshot") is False:
            checklist.append(f"Verify flag '{focus_req['flag_name']}' exists in Flagsmith before staging an approval.")
        else:
            checklist.append(
                f"Confirm existing state of '{focus_req['flag_name']}' in Environment Matrix and Configuration Diff."
            )
    high_flags = [f for f in flags if f["risk_level"] == "HIGH"]
    if high_flags:
        _ref(high_flags[0]["flag_name"])
        checklist.append(
            f"Resolve HIGH-risk Staging bypass on '{high_flags[0]['flag_name']}' (Production ON while Staging OFF) or confirm emergency rollback state."
        )
    medium_flags = [f for f in flags if f["risk_level"] == "MEDIUM"]
    if medium_flags:
        _ref(medium_flags[0]["flag_name"])
        checklist.append(
            f"Reconcile missing environment state or config value drift on '{medium_flags[0]['flag_name']}'."
        )
    if focus_req.get("target_env") == "production" or (proposed and proposed.get("target_env") == "production"):
        checklist.append(
            "Verify Staging behavior matches the proposed Production change before requesting human approval."
        )
        checklist.append(
            "Submit request through Release Center and record explicit human approval with Production confirmation."
        )
    else:
        checklist.append("Stage any flag update through Release Center so explicit human approval is logged in SQLite.")
    checklist.append("Verify Flagsmith read-back state and confirm rollback eligibility in Audit Logs after execution.")

    # 4. Suggest possible next actions
    next_actions: List[str] = []
    if not reachable or not fetch_complete:
        next_actions.append(
            "Open Settings -> Backend Credential Status to check Flagsmith reachability and missing environment keys."
        )
    pending_approvals = [a for a in approvals if a.get("status") == "PENDING"]
    if pending_approvals:
        first_pending = pending_approvals[0]
        _ref(first_pending.get("flag_name"))
        next_actions.append(
            f"Review {len(pending_approvals)} pending approval request(s) in Release Center (latest: '{first_pending.get('flag_name')}' -> {first_pending.get('target_env')})."
        )
    for f in high_flags[:2]:
        _ref(f["flag_name"])
        next_actions.append(
            f"Stage a Staging alignment or Production rollback preview for HIGH-risk flag '{f['flag_name']}' in Release Center."
        )
    if proposed and proposed.get("is_safe_to_release"):
        next_actions.append(
            f"Proposed change for '{proposed.get('flag_name')}' assessed LOW risk; you can stage it for human approval in Release Center."
        )
    elif proposed and not proposed.get("is_safe_to_release"):
        next_actions.append(
            f"Address {proposed.get('risk_level')} risk findings before seeking human approval for '{proposed.get('flag_name')}'."
        )
    if not next_actions:
        if flags:
            _ref(flags[0]["flag_name"])
            next_actions.append(
                f"Compare Development -> Staging -> Production in Configuration Diff or simulate a change for '{flags[0]['flag_name']}'."
            )
        else:
            next_actions.append("Seed or create feature flags in Flagsmith, then refresh the Release Advisor analysis.")

    # 5. Summarize audit events
    if not audit_events and not approvals:
        audit_summary = (
            "No audit events or release approval records are currently stored in FlagPilot's SQLite database."
        )
    else:
        action_counts: Dict[str, int] = {}
        for ev in audit_events:
            act = ev.get("action") or "UNKNOWN"
            action_counts[act] = action_counts.get(act, 0) + 1
        counts_desc = ", ".join(f"{k}: {v}" for k, v in sorted(action_counts.items()))
        latest = audit_events[0] if audit_events else None
        if latest:
            _ref(latest.get("flag_name"))
            latest_desc = (
                f"Most recent event at {latest.get('timestamp')}: {latest.get('action')} "
                f"on '{latest.get('flag_name') or 'workspace'}' ({latest.get('environment') or 'n/a'}) "
                f"by {latest.get('user') or 'system'} [result: {latest.get('approval_result') or 'n/a'}]."
            )
        else:
            latest_desc = ""
        failed_approvals = [a for a in approvals if a.get("execution_error") or a.get("status") == "FAILED"]
        status_note = (
            f" Approvals tracked: {len(approvals)} total ({len(pending_approvals)} PENDING, {len(failed_approvals)} FAILED)."
            if approvals
            else ""
        )
        audit_summary = f"Retrieved {len(audit_events)} audit event(s) ({counts_desc}). {latest_desc}{status_note}".strip()

    return {
        "environment_differences_summary": env_diff_summary,
        "risk_rating_explanation": risk_rating_explanation,
        "release_checklist": checklist,
        "suggested_next_actions": next_actions,
        "audit_summary": audit_summary,
        "referenced_flags": referenced_flags,
    }


def _strip_json_fences(raw_text: str) -> str:
    cleaned = raw_text.strip()
    fence = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", cleaned, re.IGNORECASE)
    if fence:
        return fence.group(1).strip()
    return cleaned


def _validate_llm_payload(
    raw_text: str,
    known_flags: List[str],
    data_availability: Dict[str, Any],
) -> Dict[str, Any]:
    parsed = json.loads(_strip_json_fences(raw_text))
    if not isinstance(parsed, dict):
        raise ValueError("LLM response must be a JSON object.")

    required_strings = [
        "environment_differences_summary",
        "risk_rating_explanation",
        "audit_summary",
    ]
    for key in required_strings:
        val = parsed.get(key)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"LLM response missing non-empty string field '{key}'.")

    required_lists = ["release_checklist", "suggested_next_actions"]
    for key in required_lists:
        val = parsed.get(key)
        if not isinstance(val, list) or not val or not all(isinstance(x, str) and x.strip() for x in val):
            raise ValueError(f"LLM response missing non-empty string list '{key}'.")

    refs = parsed.get("referenced_flags", [])
    if not isinstance(refs, list) or not all(isinstance(x, str) for x in refs):
        raise ValueError("LLM response field 'referenced_flags' must be a list of strings.")

    known_set = set(known_flags)
    unknown_refs = [name for name in refs if name not in known_set]
    if unknown_refs:
        raise ValueError(
            f"LLM output rejected because it referenced ungrounded flag(s): {', '.join(unknown_refs)}"
        )

    if (not data_availability.get("flagsmith_reachable") and data_availability.get("total_flags", 0) == 0) and refs:
        raise ValueError("LLM referenced flags even though Flagsmith data was unavailable.")

    return {
        "environment_differences_summary": parsed["environment_differences_summary"].strip(),
        "risk_rating_explanation": parsed["risk_rating_explanation"].strip(),
        "release_checklist": [item.strip() for item in parsed["release_checklist"][:10]],
        "suggested_next_actions": [item.strip() for item in parsed["suggested_next_actions"][:8]],
        "audit_summary": parsed["audit_summary"].strip(),
        "referenced_flags": list(dict.fromkeys(refs)),
    }


def _sanitize_error(exc: Exception, secret: str) -> str:
    msg = f"{type(exc).__name__}: {str(exc)}"
    if secret:
        msg = msg.replace(secret, "[REDACTED]")
    return msg[:300]


class AIAdvisorService:
    """
    Read-only advisory Release Advisor with configurable LLM provider support
    and guaranteed deterministic rule-based fallback.
    """

    def __init__(
        self,
        settings_obj: Optional[Settings] = None,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.settings = settings_obj or default_settings
        self.transport = transport

    def get_status(self) -> Dict[str, Any]:
        active_provider = self.settings.resolved_ai_provider
        llm_active = active_provider != "rule_based"
        return {
            "configured_provider": self.settings.configured_ai_provider,
            "active_provider": active_provider,
            "active_mode": "llm" if llm_active else "rule_based_fallback",
            "llm_api_key_configured": self.settings.ai_api_key_configured,
            "model": self.settings.resolved_ai_model,
            "base_url_configured": self.settings.ai_base_url_configured,
            "advisory_only": True,
            "can_modify_flags": False,
            "can_bypass_approval": False,
        }

    def _build_client(self) -> httpx.AsyncClient:
        kwargs: Dict[str, Any] = {
            "timeout": float(self.settings.AI_TIMEOUT_SECONDS or 15.0),
        }
        if self.transport is not None:
            kwargs["transport"] = self.transport
        return httpx.AsyncClient(**kwargs)

    async def _invoke_llm(
        self,
        provider: str,
        model: str,
        api_key: str,
        base_url: str,
        context_bundle: Dict[str, Any],
    ) -> str:
        user_prompt = (
            "Analyze ONLY the retrieved FlagPilot snapshot and audit records below. "
            "Do not invent any flag state or claim missing data is safe.\n\n"
            f"RETRIEVED_CONTEXT_JSON:\n{json.dumps(context_bundle, indent=2)}"
        )

        async with self._build_client() as client:
            if provider == "gemini":
                origin = (base_url or "https://generativelanguage.googleapis.com").rstrip("/")
                url = f"{origin}/v1beta/models/{model}:generateContent"
                headers = {
                    "Content-Type": "application/json",
                    "x-goog-api-key": api_key,
                }
                payload = {
                    "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {
                        "temperature": 0.1,
                        "responseMimeType": "application/json",
                    },
                }
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                body = resp.json()
                candidates = body.get("candidates") or []
                if not candidates:
                    raise ValueError("Gemini API returned zero candidates.")
                parts = (candidates[0].get("content") or {}).get("parts") or []
                texts = [p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text")]
                if not texts:
                    raise ValueError("Gemini API response contained no text parts.")
                return "\n".join(texts)

            if provider in ("openai", "openai_compatible"):
                api_root = (base_url or "https://api.openai.com/v1").rstrip("/")
                url = api_root if api_root.endswith("/chat/completions") else f"{api_root}/chat/completions"
                headers = {"Content-Type": "application/json"}
                if api_key:
                    headers["Authorization"] = f"Bearer {api_key}"
                payload = {
                    "model": model,
                    "temperature": 0.1,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt},
                    ],
                }
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                body = resp.json()
                choices = body.get("choices") or []
                if not choices:
                    raise ValueError("LLM chat completions returned zero choices.")
                content = (choices[0].get("message") or {}).get("content")
                if not isinstance(content, str) or not content.strip():
                    raise ValueError("LLM chat completions returned empty message content.")
                return content

            if provider == "anthropic":
                api_root = (base_url or "https://api.anthropic.com").rstrip("/")
                url = f"{api_root}/v1/messages"
                headers = {
                    "Content-Type": "application/json",
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                }
                payload = {
                    "model": model,
                    "max_tokens": 1400,
                    "temperature": 0.1,
                    "system": SYSTEM_PROMPT,
                    "messages": [{"role": "user", "content": user_prompt}],
                }
                resp = await client.post(url, headers=headers, json=payload)
                resp.raise_for_status()
                body = resp.json()
                blocks = body.get("content") or []
                texts = [b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text"]
                if not texts:
                    raise ValueError("Anthropic API response contained no text blocks.")
                return "\n".join(texts)

            raise ValueError(f"Unsupported AI provider '{provider}'.")

    async def analyze(
        self,
        comparison_report: Dict[str, Any],
        safety_report: Dict[str, Any],
        flagsmith_health: Optional[Dict[str, Any]] = None,
        audit_logs: Optional[List[Any]] = None,
        approvals: Optional[List[Any]] = None,
        flag_name: Optional[str] = None,
        source_env: Optional[str] = None,
        target_env: Optional[str] = None,
        proposed_enabled: Optional[bool] = None,
        proposed_value: Optional[str] = None,
        proposed_assessment: Optional[Dict[str, Any]] = None,
        prefer_fallback: bool = False,
    ) -> Dict[str, Any]:
        generated_at = datetime.now(timezone.utc)
        context_bundle = build_grounded_context_bundle(
            comparison_report=comparison_report,
            safety_report=safety_report,
            flagsmith_health=flagsmith_health,
            audit_logs=audit_logs,
            approvals=approvals,
            flag_name=flag_name,
            source_env=source_env,
            target_env=target_env,
            proposed_enabled=proposed_enabled,
            proposed_value=proposed_value,
            proposed_assessment=proposed_assessment,
        )

        # Deterministic baseline is ALWAYS computed and returned so non-AI insight
        # remains intact regardless of LLM availability.
        baseline_analysis = generate_rule_based_advice(context_bundle)
        known_flags = [f["flag_name"] for f in context_bundle["flags"]]

        provider = self.settings.resolved_ai_provider
        model = self.settings.resolved_ai_model
        api_key = self.settings.ai_api_key_value
        base_url = (self.settings.AI_BASE_URL or "").strip()

        mode = "rule_based_fallback"
        used_provider = "rule_based"
        used_model: Optional[str] = "deterministic-rule-advisor-v1"
        fallback_reason: Optional[str] = None
        final_analysis = baseline_analysis

        if prefer_fallback:
            fallback_reason = "Deterministic rule-based advisor explicitly requested."
        elif provider == "rule_based":
            if self.settings.configured_ai_provider == "rule_based":
                fallback_reason = "Configured AI_PROVIDER is set to rule_based."
            else:
                fallback_reason = (
                    "No AI_API_KEY configured on the backend; using deterministic rule-based advisor fallback."
                )
        else:
            try:
                raw_text = await self._invoke_llm(
                    provider=provider,
                    model=model,
                    api_key=api_key,
                    base_url=base_url,
                    context_bundle=context_bundle,
                )
                final_analysis = _validate_llm_payload(
                    raw_text=raw_text,
                    known_flags=known_flags,
                    data_availability=context_bundle["data_availability"],
                )
                mode = "llm"
                used_provider = provider
                used_model = model
            except Exception as exc:
                fallback_reason = (
                    f"LLM provider '{provider}' failed or returned ungrounded output; "
                    f"fell back to rule-based advisor ({_sanitize_error(exc, api_key)})."
                )
                final_analysis = baseline_analysis

        deterministic_baseline = {
            "assessed_at": safety_report.get("assessed_at") or generated_at,
            "overall_risk": safety_report.get("overall_risk", "UNKNOWN"),
            "safe_to_release": bool(safety_report.get("safe_to_release", False)),
            "plain_english_explanation": safety_report.get("plain_english_explanation", ""),
            "risk_counts": dict(safety_report.get("risk_counts") or {}),
            "focused_flag_assessment": context_bundle["focused_flag"],
            "proposed_release_assessment": context_bundle["proposed_release"],
            "rule_based_advice": baseline_analysis,
        }

        return {
            "generated_at": generated_at,
            "mode": mode,
            "provider": used_provider,
            "model": used_model,
            "fallback_reason": fallback_reason,
            "advisory_only": True,
            "safety_guarantees": {
                "advisory_only": True,
                "can_modify_flags": False,
                "can_bypass_approval": False,
                "grounded_in_retrieved_data": True,
                "deterministic_verdict_authoritative": True,
            },
            "data_availability": context_bundle["data_availability"],
            "analysis": final_analysis,
            "deterministic_baseline": deterministic_baseline,
        }


ai_advisor_service = AIAdvisorService()
