"""
Flagsmith Setup & Sample Flag Seeding Script (Official Flagsmith REST API v1)

Prerequisites:
1. Run Flagsmith locally via Docker Compose:
     cd docker && docker compose up -d
2. Open http://localhost:8000 and register your initial admin account + organisation
   (or pass an existing Organisation API Token via FLAGSMITH_API_TOKEN in backend/.env).

Usage:
  python scripts/setup_flagsmith.py --email admin@example.com --password yourpass
  # OR using FLAGSMITH_API_TOKEN already set in backend/.env:
  python scripts/setup_flagsmith.py --use-env-token
  # Add --write-env to update backend/.env with the discovered environment keys.
"""

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
import httpx
from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")

SAMPLE_FLAGS = [
    {
        "name": "new_checkout",
        "description": "Redesigned multi-step checkout flow",
        "default_enabled": False,
        "initial_value": "v2",
        "states": {
            "development": {"enabled": True, "value": "v2"},
            "staging": {"enabled": True, "value": "v2"},
            "production": {"enabled": False, "value": "v1"},
        },
    },
    {
        "name": "dark_mode",
        "description": "Global dark theme toggle across FlagPilot & client UI",
        "default_enabled": True,
        "initial_value": "slate",
        "states": {
            "development": {"enabled": True, "value": "slate"},
            "staging": {"enabled": True, "value": "slate"},
            "production": {"enabled": True, "value": "slate"},
        },
    },
    {
        "name": "ai_recommendations",
        "description": "AI-powered feature release suggestions",
        "default_enabled": False,
        "initial_value": "model-fast",
        "states": {
            "development": {"enabled": True, "value": "model-pro"},
            "staging": {"enabled": True, "value": "model-fast"},
            "production": {"enabled": False, "value": "off"},
        },
    },
    {
        "name": "beta_dashboard",
        "description": "Early-access analytics widgets",
        "default_enabled": False,
        "initial_value": "beta",
        "states": {
            "development": {"enabled": True, "value": "beta"},
            "staging": {"enabled": False, "value": "beta"},
            "production": {"enabled": False, "value": "beta"},
        },
    },
    {
        "name": "payment_v2",
        "description": "Next-generation payment gateway processor",
        "default_enabled": False,
        "initial_value": "stripe-v2",
        "states": {
            "development": {"enabled": True, "value": "stripe-v2"},
            "staging": {"enabled": True, "value": "stripe-v2"},
            "production": {"enabled": False, "value": "stripe-v1"},
        },
    },
]


def _extract_results(payload: Any) -> List[Dict[str, Any]]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get("results"), list):
        return payload["results"]
    return []


def check_health(origin: str) -> None:
    health_url = f"{origin}/health"
    try:
        resp = httpx.get(health_url, timeout=5.0)
        if resp.status_code >= 400:
            raise RuntimeError(f"Flagsmith health returned HTTP {resp.status_code}")
        print(f"[OK] Flagsmith reachable at {health_url} (HTTP {resp.status_code})")
    except Exception as exc:
        print(f"[ERROR] Flagsmith is not reachable at {health_url}: {exc}")
        print("Ensure Docker Desktop is running and start Flagsmith via: cd docker && docker compose up -d")
        sys.exit(1)


def authenticate(api_base: str, email: Optional[str], password: Optional[str], use_env_token: bool) -> Dict[str, str]:
    if use_env_token:
        token = (os.getenv("FLAGSMITH_API_TOKEN") or "").strip()
        scheme = (os.getenv("FLAGSMITH_API_AUTH_SCHEME") or "Api-Key").strip()
        if not token:
            print("[ERROR] FLAGSMITH_API_TOKEN is empty in backend/.env")
            sys.exit(1)
        return {"Authorization": f"{scheme} {token}", "Accept": "application/json"}

    if not email or not password:
        print("[ERROR] Provide --email and --password, or use --use-env-token")
        sys.exit(1)

    resp = httpx.post(
        f"{api_base}/auth/login/",
        json={"email": email, "password": password},
        timeout=10.0,
    )
    if resp.status_code != 200:
        print(f"[ERROR] Login failed ({resp.status_code}): {resp.text}")
        sys.exit(1)
    token = resp.json().get("key")
    if not token:
        print("[ERROR] Login response did not contain a session key.")
        sys.exit(1)
    print("[OK] Logged into Flagsmith Management API")
    return {"Authorization": f"Token {token}", "Accept": "application/json"}


def ensure_organisation(client: httpx.Client, api_base: str, org_name: str) -> Dict[str, Any]:
    orgs = _extract_results(client.get(f"{api_base}/organisations/").json())
    if orgs:
        print(f"[OK] Using existing organisation: {orgs[0]['name']} (id={orgs[0]['id']})")
        return orgs[0]
    resp = client.post(f"{api_base}/organisations/", json={"name": org_name})
    resp.raise_for_status()
    org = resp.json()
    print(f"[CREATED] Organisation: {org['name']} (id={org['id']})")
    return org


def ensure_project(client: httpx.Client, api_base: str, org_id: int, project_name: str) -> Dict[str, Any]:
    projects = _extract_results(client.get(f"{api_base}/projects/").json())
    existing = next((p for p in projects if p["name"].lower() == project_name.lower()), None)
    if existing:
        print(f"[OK] Using existing project: {existing['name']} (id={existing['id']})")
        return existing
    resp = client.post(f"{api_base}/projects/", json={"name": project_name, "organisation": org_id})
    resp.raise_for_status()
    proj = resp.json()
    print(f"[CREATED] Project: {proj['name']} (id={proj['id']})")
    return proj


def ensure_environments(client: httpx.Client, api_base: str, project_id: int) -> Dict[str, Dict[str, Any]]:
    envs = _extract_results(client.get(f"{api_base}/environments/", params={"project": project_id}).json())
    by_name = {e["name"].strip().lower(): e for e in envs}
    result: Dict[str, Dict[str, Any]] = {}
    for target in ["Development", "Staging", "Production"]:
        key = target.lower()
        if key in by_name:
            print(f"[OK] Using existing environment: {by_name[key]['name']}")
            result[key] = by_name[key]
        else:
            resp = client.post(f"{api_base}/environments/", json={"name": target, "project": project_id})
            resp.raise_for_status()
            created = resp.json()
            print(f"[CREATED] Environment: {created['name']}")
            result[key] = created
    return result


def _feature_state_value_payload(val: str) -> Dict[str, Any]:
    return {"type": "unicode", "string_value": val, "integer_value": None, "boolean_value": None}


def ensure_flags_and_states(
    client: httpx.Client,
    api_base: str,
    project_id: int,
    envs: Dict[str, Dict[str, Any]],
) -> None:
    existing_features = _extract_results(
        client.get(f"{api_base}/projects/{project_id}/features/", params={"page_size": 100}).json()
    )
    feature_map = {f["name"]: f for f in existing_features}

    for spec in SAMPLE_FLAGS:
        fname = spec["name"]
        if fname in feature_map:
            feat = feature_map[fname]
            print(f"[OK] Feature exists: {fname} (id={feat['id']})")
        else:
            resp = client.post(
                f"{api_base}/projects/{project_id}/features/",
                json={
                    "name": fname,
                    "description": spec["description"],
                    "default_enabled": spec["default_enabled"],
                    "initial_value": spec["initial_value"],
                    "type": "STANDARD",
                },
            )
            resp.raise_for_status()
            feat = resp.json()
            print(f"[CREATED] Feature: {fname} (id={feat['id']})")

        for env_key_name, env_obj in envs.items():
            desired = spec["states"][env_key_name]
            env_api_key = env_obj["api_key"]
            if env_obj.get("use_v2_feature_versioning"):
                # V2 feature versioning workflow (Flagsmith OpenAPI v1)
                draft_resp = client.post(
                    f"{api_base}/environments/{env_obj['id']}/features/{feat['id']}/versions/",
                    json={},
                )
                draft_resp.raise_for_status()
                version_uuid = draft_resp.json()["uuid"]
                fs_list = _extract_results(
                    client.get(
                        f"{api_base}/environments/{env_obj['id']}/features/{feat['id']}/versions/{version_uuid}/featurestates/"
                    ).json()
                )
                base_fs = next((fs for fs in fs_list if fs.get("feature_segment") is None), None)
                if base_fs:
                    patch_resp = client.patch(
                        f"{api_base}/environments/{env_obj['id']}/features/{feat['id']}/versions/{version_uuid}/featurestates/{base_fs['id']}/",
                        json={
                            "enabled": desired["enabled"],
                            "feature_state_value": _feature_state_value_payload(desired["value"]),
                        },
                    )
                    patch_resp.raise_for_status()
                    pub_resp = client.post(
                        f"{api_base}/environments/{env_obj['id']}/features/{feat['id']}/versions/{version_uuid}/publish/"
                    )
                    pub_resp.raise_for_status()
            else:
                # Standard v1 environment featurestate update
                fs_list = _extract_results(
                    client.get(
                        f"{api_base}/environments/{env_api_key}/featurestates/",
                        params={"feature": feat["id"]},
                    ).json()
                )
                base_fs = next(
                    (fs for fs in fs_list if fs.get("identity") is None and fs.get("feature_segment") is None),
                    None,
                )
                if base_fs:
                    patch_resp = client.patch(
                        f"{api_base}/features/featurestates/{base_fs['id']}/",
                        json={
                            "environment": env_obj["id"],
                            "feature": feat["id"],
                            "enabled": desired["enabled"],
                            "feature_state_value": _feature_state_value_payload(desired["value"]),
                        },
                    )
                    patch_resp.raise_for_status()
        print(f"     Synced states for {fname} across dev/staging/prod")


def main() -> None:
    parser = argparse.ArgumentParser(description="Bootstrap Flagsmith project, environments, and sample flags.")
    parser.add_argument("--email", help="Flagsmith superuser email")
    parser.add_argument("--password", help="Flagsmith superuser password")
    parser.add_argument("--use-env-token", action="store_true", help="Use FLAGSMITH_API_TOKEN from backend/.env")
    parser.add_argument("--org", default="FlagPilot Org", help="Organisation name if none exists")
    parser.add_argument("--project", default="FlagPilot Demo", help="Project name")
    parser.add_argument("--write-env", action="store_true", help="Update FLAGSMITH_*_KEY in backend/.env")
    args = parser.parse_args()

    api_base = os.getenv("FLAGSMITH_API_URL", "http://localhost:8000/api/v1").rstrip("/")
    origin = api_base.rsplit("/api/v1", 1)[0]

    check_health(origin)
    headers = authenticate(api_base, args.email, args.password, args.use_env_token)

    with httpx.Client(headers=headers, timeout=15.0) as client:
        org = ensure_organisation(client, api_base, args.org)
        proj = ensure_project(client, api_base, org["id"], args.project)
        envs = ensure_environments(client, api_base, proj["id"])
        ensure_flags_and_states(client, api_base, proj["id"], envs)

    print("\n=== Environment Keys Discovered ===")
    print(f"FLAGSMITH_DEV_KEY={envs['development']['api_key']}")
    print(f"FLAGSMITH_STAGING_KEY={envs['staging']['api_key']}")
    print(f"FLAGSMITH_PROD_KEY={envs['production']['api_key']}")

    if args.write_env:
        env_path = BACKEND_DIR / ".env"
        lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
        updates = {
            "FLAGSMITH_DEV_KEY": envs["development"]["api_key"],
            "FLAGSMITH_STAGING_KEY": envs["staging"]["api_key"],
            "FLAGSMITH_PROD_KEY": envs["production"]["api_key"],
            "FLAGSMITH_PROJECT_ID": str(proj["id"]),
        }
        updated_lines = []
        seen = set()
        for line in lines:
            key = line.split("=", 1)[0].strip() if "=" in line and not line.lstrip().startswith("#") else None
            if key in updates:
                updated_lines.append(f"{key}={updates[key]}")
                seen.add(key)
            else:
                updated_lines.append(line)
        for k, v in updates.items():
            if k not in seen:
                updated_lines.append(f"{k}={v}")
        env_path.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")
        print(f"\n[OK] Updated {env_path}")


if __name__ == "__main__":
    main()
