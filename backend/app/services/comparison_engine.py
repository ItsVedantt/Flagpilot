"""
Environment Comparison & Difference Report Engine.

Pure, deterministic comparison logic operating across Development, Staging,
and Production snapshots gathered from Flagsmith.
"""

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

ENVIRONMENTS = ("development", "staging", "production")

ENV_LABELS = {
    "development": "Development",
    "staging": "Staging",
    "production": "Production",
}


def _normalize_config_value(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value)
    return text if text != "" else None


def build_environment_comparison(snapshot: Dict[str, Any]) -> Dict[str, Any]:
    """
    Compares Development, Staging, and Production feature flags and generates a
    structured difference report with source metadata and timestamps.
    """
    compared_at = datetime.now(timezone.utc)
    env_results: Dict[str, Dict[str, Any]] = snapshot.get("env_results", {})
    catalog: Dict[str, Dict[str, Any]] = snapshot.get("feature_catalog_by_name", {})

    # Determine fetch completeness across all three required environments
    fetched_environments: List[str] = []
    incomplete_environments: List[str] = []
    env_sources: Dict[str, Dict[str, Any]] = {}

    for env_id in ENVIRONMENTS:
        info = env_results.get(env_id, {})
        configured = bool(info.get("configured", False))
        reachable = bool(info.get("reachable", False))
        error = info.get("error")
        fetched_at = info.get("fetched_at") or snapshot.get("snapshot_at") or compared_at

        if configured and reachable and not error:
            fetched_environments.append(env_id)
        else:
            incomplete_environments.append(env_id)

        env_sources[env_id] = {
            "environment": env_id,
            "label": ENV_LABELS[env_id],
            "configured": configured,
            "reachable": reachable,
            "flag_count": len(info.get("flags", [])),
            "source": info.get("source", "not_configured"),
            "error": error,
            "fetched_at": fetched_at,
        }

    fetch_complete = len(incomplete_environments) == 0

    # Index discovered flags per environment
    all_flag_names = set(catalog.keys())
    env_flag_maps: Dict[str, Dict[str, Dict[str, Any]]] = {env_id: {} for env_id in ENVIRONMENTS}

    for env_id in ENVIRONMENTS:
        for flag in env_results.get(env_id, {}).get("flags", []):
            name = flag.get("name")
            if name:
                all_flag_names.add(name)
                env_flag_maps[env_id][name] = flag

    flag_reports: List[Dict[str, Any]] = []

    for name in sorted(all_flag_names):
        cat = catalog.get(name, {})
        if cat.get("is_archived"):
            continue

        states_by_env: Dict[str, Dict[str, Any]] = {}
        present_in: List[str] = []
        missing_in: List[str] = []
        unverified_in: List[str] = []

        for env_id in ENVIRONMENTS:
            entry = env_flag_maps[env_id].get(name)
            env_meta = env_sources[env_id]
            env_fetch_ok = env_meta["configured"] and env_meta["reachable"] and not env_meta["error"]

            if not env_fetch_ok:
                unverified_in.append(env_id)
                states_by_env[env_id] = {
                    "present": False,
                    "fetch_ok": False,
                    "enabled": None,
                    "value": None,
                    "variant": None,
                    "reason": None,
                    "fetched_at": env_meta["fetched_at"],
                    "error": env_meta["error"] or "Environment not configured",
                }
            elif entry is None:
                missing_in.append(env_id)
                states_by_env[env_id] = {
                    "present": False,
                    "fetch_ok": True,
                    "enabled": None,
                    "value": None,
                    "variant": None,
                    "reason": None,
                    "fetched_at": env_meta["fetched_at"],
                    "error": None,
                }
            else:
                present_in.append(env_id)
                states_by_env[env_id] = {
                    "present": True,
                    "fetch_ok": True,
                    "enabled": bool(entry.get("enabled", False)),
                    "value": _normalize_config_value(entry.get("value")),
                    "variant": entry.get("variant"),
                    "reason": entry.get("reason"),
                    "fetched_at": env_meta["fetched_at"],
                    "error": None,
                }

        # Generate structured differences for this flag
        differences: List[Dict[str, Any]] = []

        if unverified_in:
            unverified_labels = ", ".join(ENV_LABELS[e] for e in unverified_in)
            differences.append(
                {
                    "category": "FETCH_INCOMPLETE",
                    "environments": unverified_in,
                    "summary": f"Could not verify state in {unverified_labels} due to missing or failed API fetch.",
                    "details": {
                        env_id: env_sources[env_id]["error"] or "Environment API key not configured"
                        for env_id in unverified_in
                    },
                }
            )

        if missing_in:
            missing_labels = ", ".join(ENV_LABELS[e] for e in missing_in)
            differences.append(
                {
                    "category": "MISSING_FLAG",
                    "environments": missing_in,
                    "summary": f"Flag '{name}' is missing in {missing_labels}.",
                    "details": {env_id: "absent" for env_id in missing_in},
                }
            )

        # Compare enabled states across environments where the flag is present
        if len(present_in) >= 2:
            enabled_values = {env_id: states_by_env[env_id]["enabled"] for env_id in present_in}
            if len(set(enabled_values.values())) > 1:
                state_desc = ", ".join(
                    f"{ENV_LABELS[e]}={'ON' if enabled_values[e] else 'OFF'}" for e in present_in
                )
                differences.append(
                    {
                        "category": "ENABLED_STATE",
                        "environments": present_in,
                        "summary": f"Enabled state differs across environments ({state_desc}).",
                        "details": enabled_values,
                    }
                )

            # Compare configuration values when present/supported
            config_values = {env_id: states_by_env[env_id]["value"] for env_id in present_in}
            if len(set(config_values.values())) > 1:
                val_desc = ", ".join(
                    f"{ENV_LABELS[e]}={config_values[e]!r}" for e in present_in
                )
                differences.append(
                    {
                        "category": "CONFIG_VALUE",
                        "environments": present_in,
                        "summary": f"Configuration value differs across environments ({val_desc}).",
                        "details": config_values,
                    }
                )

        sample_entry = next(
            (env_flag_maps[e].get(name) for e in ENVIRONMENTS if env_flag_maps[e].get(name)),
            {},
        )

        flag_reports.append(
            {
                "flag_name": name,
                "feature_id": cat.get("id") or sample_entry.get("feature_id"),
                "feature_type": cat.get("type") or sample_entry.get("type") or "STANDARD",
                "description": cat.get("description") or sample_entry.get("description"),
                "is_server_key_only": cat.get("is_server_key_only"),
                "states": states_by_env,
                "present_in": present_in,
                "missing_in": missing_in,
                "unverified_in": unverified_in,
                "differences": differences,
                "has_differences": len(differences) > 0,
            }
        )

    return {
        "compared_at": compared_at,
        "fetch_complete": fetch_complete,
        "fetched_environments": fetched_environments,
        "incomplete_environments": incomplete_environments,
        "environment_sources": env_sources,
        "total_flags": len(flag_reports),
        "flags_with_differences": sum(1 for r in flag_reports if r["has_differences"]),
        "missing_flag_count": sum(1 for r in flag_reports if len(r["missing_in"]) > 0),
        "flag_reports": flag_reports,
    }
