"""
Deterministic Release Safety Engine.

Evaluates feature flag parity and proposed promotions using explicit, auditable,
100% deterministic rules. Never delegates safety decisions to an LLM and never
classifies missing or failed fetch data as safe.

Risk precedence:
  1. HIGH    — Production ON while Staging OFF.
  2. UNKNOWN — Failed or incomplete API fetch (cannot verify full parity).
  3. MEDIUM  — Production ON while Development OFF, missing flag in any
               environment, or any toggle/config value mismatch across envs.
  4. LOW     — All 3 environments fetched successfully and all compared states
               and configuration values are consistent.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from app.services.comparison_engine import ENV_LABELS, ENVIRONMENTS


def assess_flag_safety(
    flag_report: Dict[str, Any],
    comparison_report: Dict[str, Any],
    assessed_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Calculates deterministic release risk for a single feature flag across
    Development, Staging, and Production, returning triggered rules, plain-English
    explanations, source data, and timestamps.
    """
    now = assessed_at or datetime.now(timezone.utc)
    name = flag_report["flag_name"]
    states = flag_report["states"]
    env_sources = comparison_report["environment_sources"]
    incomplete_envs = comparison_report.get("incomplete_environments", [])

    dev = states["development"]
    stg = states["staging"]
    prd = states["production"]

    triggered_rules: List[Dict[str, Any]] = []
    explanations: List[str] = []

    prod_on_stg_off = (
        prd["present"]
        and prd["enabled"] is True
        and stg["present"]
        and stg["enabled"] is False
    )
    prod_on_dev_off = (
        prd["present"]
        and prd["enabled"] is True
        and dev["present"]
        and dev["enabled"] is False
    )

    # Rule 1: Production ON while Staging OFF -> HIGH
    if prod_on_stg_off:
        msg = (
            f"Production has '{name}' enabled (ON) while Staging has it disabled (OFF). "
            "Running an active Production feature that is disabled in Staging creates high release risk."
        )
        triggered_rules.append(
            {"rule_id": "PROD_ON_STAGING_OFF", "severity": "HIGH", "description": msg}
        )
        explanations.append(msg)

    # Rule 2: Failed or incomplete API fetch -> UNKNOWN (never safe)
    fetch_incomplete = len(incomplete_envs) > 0
    if fetch_incomplete:
        failed_details = ", ".join(
            f"{ENV_LABELS[e]} ({env_sources[e].get('error') or 'not configured'})"
            for e in incomplete_envs
        )
        msg = (
            f"Incomplete Flagsmith data for '{name}': unable to verify {failed_details}. "
            "Missing or failed API fetches cannot be classified as safe."
        )
        triggered_rules.append(
            {"rule_id": "FAILED_OR_INCOMPLETE_FETCH", "severity": "UNKNOWN", "description": msg}
        )
        explanations.append(msg)

    # Rule 3: Production ON while Development OFF -> MEDIUM
    if prod_on_dev_off:
        msg = (
            f"Production has '{name}' enabled (ON) while Development has it disabled (OFF), "
            "indicating configuration drift from local development."
        )
        triggered_rules.append(
            {"rule_id": "PROD_ON_DEV_OFF", "severity": "MEDIUM", "description": msg}
        )
        explanations.append(msg)

    # Rule 4: Missing flag in any fetched environment -> MEDIUM
    missing_in = flag_report.get("missing_in", [])
    if missing_in:
        missing_labels = ", ".join(ENV_LABELS[e] for e in missing_in)
        extra = (
            " Note: this flag is marked server-key-only in Flagsmith, so client-side environment keys omit it."
            if flag_report.get("is_server_key_only")
            else ""
        )
        msg = f"Flag '{name}' is missing in {missing_labels}.{extra}"
        triggered_rules.append(
            {"rule_id": "MISSING_FLAG_IN_ENVIRONMENT", "severity": "MEDIUM", "description": msg}
        )
        explanations.append(msg)

    # Rule 5: Other enabled/disabled or config value mismatches across present environments -> MEDIUM
    for diff in flag_report.get("differences", []):
        cat = diff["category"]
        if cat == "ENABLED_STATE":
            # Avoid duplicating exact message if only Prod ON vs Staging/Dev OFF was already explained
            present_envs = flag_report.get("present_in", [])
            other_mismatch = not (
                len(present_envs) >= 2
                and (prod_on_stg_off or prod_on_dev_off)
                and (not dev["present"] or dev["enabled"] == prd["enabled"] or prod_on_dev_off)
                and (not stg["present"] or stg["enabled"] == prd["enabled"] or prod_on_stg_off)
            )
            if other_mismatch or (stg["present"] and prd["present"] and stg["enabled"] != prd["enabled"] and not prod_on_stg_off):
                msg = diff["summary"]
                triggered_rules.append(
                    {"rule_id": "ENABLED_STATE_MISMATCH", "severity": "MEDIUM", "description": msg}
                )
                explanations.append(msg)
        elif cat == "CONFIG_VALUE":
            msg = diff["summary"]
            triggered_rules.append(
                {"rule_id": "CONFIG_VALUE_MISMATCH", "severity": "MEDIUM", "description": msg}
            )
            explanations.append(msg)

    # Determine final deterministic risk level
    if prod_on_stg_off:
        risk_level = "HIGH"
        drift_status = "CRITICAL_DRIFT"
        recommendation = "Production is ON while Staging is OFF. Verify in Staging or disable Production via Release Center."
    elif fetch_incomplete:
        risk_level = "UNKNOWN"
        drift_status = "UNKNOWN"
        recommendation = "Restore Flagsmith connectivity and keys for all three environments before releasing."
    elif any(r["severity"] == "MEDIUM" for r in triggered_rules):
        risk_level = "MEDIUM"
        drift_status = "CRITICAL_DRIFT" if "production" in missing_in else "WARNING"
        recommendation = "Resolve environment mismatch or submit a human-reviewed change request before release."
    else:
        risk_level = "LOW"
        drift_status = "MATCH"
        consistent_state = "ON" if prd["enabled"] else "OFF"
        consistent_val = prd.get("value")
        val_note = f" and configuration value {consistent_val!r}" if consistent_val is not None else ""
        msg = (
            f"All three environments (Development, Staging, Production) were fetched cleanly and agree on "
            f"enabled={consistent_state}{val_note}."
        )
        triggered_rules.append(
            {"rule_id": "ALL_VALUES_CONSISTENT", "severity": "LOW", "description": msg}
        )
        explanations.append(msg)
        recommendation = "All compared values across Development, Staging, and Production are consistent."

    return {
        "flag_name": name,
        "risk_level": risk_level,
        "drift_status": drift_status,
        "is_safe_to_release": risk_level == "LOW",
        "triggered_rules": triggered_rules,
        "plain_english_explanation": " ".join(explanations),
        "recommendation": recommendation,
        "assessed_at": now,
        "source_data": {
            "compared_at": comparison_report["compared_at"],
            "environments": {
                env_id: {
                    "present": states[env_id]["present"],
                    "enabled": states[env_id]["enabled"],
                    "value": states[env_id]["value"],
                    "fetch_ok": states[env_id]["fetch_ok"],
                    "fetched_at": states[env_id]["fetched_at"],
                    "error": states[env_id]["error"],
                }
                for env_id in ENVIRONMENTS
            },
        },
    }


def evaluate_snapshot_safety(
    comparison_report: Dict[str, Any],
    assessed_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Runs deterministic risk assessment over every flag in a comparison report and
    produces an overall release safety verdict.
    """
    now = assessed_at or datetime.now(timezone.utc)
    flag_assessments: Dict[str, Dict[str, Any]] = {}
    counts = {"HIGH": 0, "MEDIUM": 0, "LOW": 0, "UNKNOWN": 0}

    for report in comparison_report.get("flag_reports", []):
        assessment = assess_flag_safety(report, comparison_report, assessed_at=now)
        flag_assessments[report["flag_name"]] = assessment
        counts[assessment["risk_level"]] += 1

    fetch_complete = comparison_report.get("fetch_complete", False)
    incomplete_envs = comparison_report.get("incomplete_environments", [])
    total_flags = comparison_report.get("total_flags", 0)

    # Overall verdict — never classifies missing/empty/incomplete data as safe
    if counts["HIGH"] > 0:
        overall_risk = "HIGH"
        overall_explanation = (
            f"{counts['HIGH']} flag(s) are enabled in Production while disabled in Staging. "
            "Release is blocked pending remediation."
        )
    elif not fetch_complete or counts["UNKNOWN"] > 0:
        overall_risk = "UNKNOWN"
        missing_env_str = ", ".join(ENV_LABELS[e] for e in incomplete_envs)
        overall_explanation = (
            f"Environment fetch is incomplete ({missing_env_str}). "
            "Safety cannot be guaranteed when Flagsmith environment data is missing."
        )
    elif total_flags == 0:
        overall_risk = "UNKNOWN"
        overall_explanation = (
            "No feature flags were found across the connected environments. "
            "Empty datasets are not classified as safe."
        )
    elif counts["MEDIUM"] > 0:
        overall_risk = "MEDIUM"
        overall_explanation = (
            f"{counts['MEDIUM']} flag(s) have missing entries, configuration value differences, "
            "or non-critical state drift across environments."
        )
    else:
        overall_risk = "LOW"
        overall_explanation = (
            f"All {total_flags} flag(s) are present and consistent across Development, Staging, and Production."
        )

    return {
        "assessed_at": now,
        "overall_risk": overall_risk,
        "safe_to_release": overall_risk == "LOW",
        "plain_english_explanation": overall_explanation,
        "risk_counts": counts,
        "fetch_complete": fetch_complete,
        "incomplete_environments": incomplete_envs,
        "environment_sources": comparison_report.get("environment_sources", {}),
        "flag_assessments": flag_assessments,
    }


def assess_proposed_release(
    flag_name: str,
    source_env: str,
    target_env: str,
    proposed_enabled: bool,
    proposed_value: Optional[str],
    comparison_report: Dict[str, Any],
    assessed_at: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Simulates applying a proposed change onto the target environment and computes
    deterministic pre-release risk using the exact same rules.
    """
    now = assessed_at or datetime.now(timezone.utc)
    reports = comparison_report.get("flag_reports", [])
    existing = next((r for r in reports if r["flag_name"] == flag_name), None)

    if not comparison_report.get("fetch_complete", False):
        incomplete_str = ", ".join(
            ENV_LABELS[e] for e in comparison_report.get("incomplete_environments", [])
        )
        return {
            "flag_name": flag_name,
            "source_env": source_env,
            "target_env": target_env,
            "proposed_enabled": proposed_enabled,
            "proposed_value": proposed_value,
            "risk_level": "UNKNOWN",
            "is_safe_to_release": False,
            "triggered_rules": [
                {
                    "rule_id": "FAILED_OR_INCOMPLETE_FETCH",
                    "severity": "UNKNOWN",
                    "description": f"Incomplete Flagsmith fetch ({incomplete_str}); cannot verify release safety.",
                }
            ],
            "plain_english_explanation": (
                f"Cannot verify release safety for '{flag_name}' because Flagsmith data for {incomplete_str} "
                "is unavailable or failed to fetch."
            ),
            "assessed_at": now,
            "source_data": {
                "compared_at": comparison_report.get("compared_at"),
                "environment_sources": comparison_report.get("environment_sources", {}),
                "current_flag_states": existing["states"] if existing else None,
            },
        }

    if existing is None:
        return {
            "flag_name": flag_name,
            "source_env": source_env,
            "target_env": target_env,
            "proposed_enabled": proposed_enabled,
            "proposed_value": proposed_value,
            "risk_level": "MEDIUM",
            "is_safe_to_release": False,
            "triggered_rules": [
                {
                    "rule_id": "MISSING_FLAG_IN_ENVIRONMENT",
                    "severity": "MEDIUM",
                    "description": f"Flag '{flag_name}' does not exist in the fetched Flagsmith environments.",
                }
            ],
            "plain_english_explanation": (
                f"Flag '{flag_name}' was not found in Development, Staging, or Production. "
                "Missing flags carry MEDIUM risk and require verification."
            ),
            "assessed_at": now,
            "source_data": {
                "compared_at": comparison_report.get("compared_at"),
                "environment_sources": comparison_report.get("environment_sources", {}),
                "current_flag_states": None,
            },
        }

    # Build simulated post-release states to test resulting parity deterministically
    simulated_states = {env: dict(state) for env, state in existing["states"].items()}
    simulated_states[target_env] = {
        **simulated_states[target_env],
        "present": True,
        "enabled": bool(proposed_enabled),
        "value": proposed_value if proposed_value not in ("", None) else None,
    }

    # Recompute missing & diffs on simulated states
    missing_in = [e for e in ENVIRONMENTS if simulated_states[e]["fetch_ok"] and not simulated_states[e]["present"]]
    present_in = [e for e in ENVIRONMENTS if simulated_states[e]["present"]]
    differences: List[Dict[str, Any]] = []
    if missing_in:
        differences.append(
            {
                "category": "MISSING_FLAG",
                "environments": missing_in,
                "summary": f"Flag '{flag_name}' would still be missing in {', '.join(ENV_LABELS[e] for e in missing_in)}.",
                "details": {e: "absent" for e in missing_in},
            }
        )
    if len(present_in) >= 2:
        en_vals = {e: simulated_states[e]["enabled"] for e in present_in}
        if len(set(en_vals.values())) > 1:
            differences.append(
                {
                    "category": "ENABLED_STATE",
                    "environments": present_in,
                    "summary": "Enabled states would differ after release: "
                    + ", ".join(f"{ENV_LABELS[e]}={'ON' if en_vals[e] else 'OFF'}" for e in present_in),
                    "details": en_vals,
                }
            )
        cfg_vals = {e: simulated_states[e]["value"] for e in present_in}
        if len(set(cfg_vals.values())) > 1:
            differences.append(
                {
                    "category": "CONFIG_VALUE",
                    "environments": present_in,
                    "summary": "Configuration values would differ after release: "
                    + ", ".join(f"{ENV_LABELS[e]}={cfg_vals[e]!r}" for e in present_in),
                    "details": cfg_vals,
                }
            )

    simulated_report = {
        **existing,
        "states": simulated_states,
        "present_in": present_in,
        "missing_in": missing_in,
        "differences": differences,
    }
    post_assessment = assess_flag_safety(simulated_report, comparison_report, assessed_at=now)

    return {
        "flag_name": flag_name,
        "source_env": source_env,
        "target_env": target_env,
        "proposed_enabled": proposed_enabled,
        "proposed_value": proposed_value,
        "risk_level": post_assessment["risk_level"],
        "is_safe_to_release": post_assessment["is_safe_to_release"],
        "triggered_rules": post_assessment["triggered_rules"],
        "plain_english_explanation": post_assessment["plain_english_explanation"],
        "assessed_at": now,
        "source_data": {
            "compared_at": comparison_report.get("compared_at"),
            "current_flag_states": existing["states"],
            "simulated_post_release_states": simulated_states,
        },
    }
