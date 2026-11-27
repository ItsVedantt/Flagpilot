import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

import httpx
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.api import flags as flags_router_module
from app.main import app
from app.services.comparison_engine import build_environment_comparison
from app.services.flagsmith import FlagsmithService
from app.services.safety_engine import (
    assess_flag_safety,
    assess_proposed_release,
    evaluate_snapshot_safety,
)


def _make_snapshot(
    dev_flags=None,
    stg_flags=None,
    prd_flags=None,
    dev_ok=True,
    stg_ok=True,
    prd_ok=True,
    dev_error=None,
    stg_error=None,
    prd_error=None,
):
    now = datetime(2026, 11, 27, 8, 0, 0, tzinfo=timezone.utc)
    return {
        "snapshot_at": now,
        "flagsmith_health": {"reachable": True, "url": "http://localhost:8000/health"},
        "feature_catalog_by_name": {},
        "env_results": {
            "development": {
                "configured": True,
                "reachable": dev_ok,
                "flags": dev_flags or [],
                "error": dev_error,
                "source": "flags_api" if dev_ok else "error",
                "fetched_at": now,
            },
            "staging": {
                "configured": True,
                "reachable": stg_ok,
                "flags": stg_flags or [],
                "error": stg_error,
                "source": "flags_api" if stg_ok else "error",
                "fetched_at": now,
            },
            "production": {
                "configured": True,
                "reachable": prd_ok,
                "flags": prd_flags or [],
                "error": prd_error,
                "source": "flags_api" if prd_ok else "error",
                "fetched_at": now,
            },
        },
    }


def _flag(name, enabled, value=None, feature_id=1):
    return {
        "feature_id": feature_id,
        "name": name,
        "type": "STANDARD",
        "description": f"Test flag {name}",
        "enabled": enabled,
        "value": value,
        "variant": None,
        "reason": None,
    }


class ComparisonAndSafetyEngineTests(unittest.TestCase):
    def test_prod_on_while_staging_off_is_high_risk(self):
        snapshot = _make_snapshot(
            dev_flags=[_flag("payment_v2", True, "v2")],
            stg_flags=[_flag("payment_v2", False, "v2")],
            prd_flags=[_flag("payment_v2", True, "v2")],
        )
        comp = build_environment_comparison(snapshot)
        safety = evaluate_snapshot_safety(comp)

        item = safety["flag_assessments"]["payment_v2"]
        self.assertEqual(item["risk_level"], "HIGH")
        self.assertFalse(item["is_safe_to_release"])
        self.assertEqual(safety["overall_risk"], "HIGH")
        self.assertFalse(safety["safe_to_release"])
        rule_ids = [r["rule_id"] for r in item["triggered_rules"]]
        self.assertIn("PROD_ON_STAGING_OFF", rule_ids)
        self.assertIn("enabled (ON)", item["plain_english_explanation"])
        self.assertIn("Staging has it disabled (OFF)", item["plain_english_explanation"])
        self.assertIn("assessed_at", item)
        self.assertIn("environments", item["source_data"])
        self.assertIsNotNone(item["source_data"]["environments"]["production"]["fetched_at"])

    def test_prod_on_while_dev_off_is_medium_risk(self):
        snapshot = _make_snapshot(
            dev_flags=[_flag("dark_mode", False, "slate")],
            stg_flags=[_flag("dark_mode", True, "slate")],
            prd_flags=[_flag("dark_mode", True, "slate")],
        )
        comp = build_environment_comparison(snapshot)
        safety = evaluate_snapshot_safety(comp)

        item = safety["flag_assessments"]["dark_mode"]
        self.assertEqual(item["risk_level"], "MEDIUM")
        self.assertFalse(item["is_safe_to_release"])
        rule_ids = [r["rule_id"] for r in item["triggered_rules"]]
        self.assertIn("PROD_ON_DEV_OFF", rule_ids)
        self.assertIn("Development has it disabled (OFF)", item["plain_english_explanation"])

    def test_missing_flag_in_any_environment_is_medium_risk_and_never_safe(self):
        snapshot = _make_snapshot(
            dev_flags=[_flag("beta_dashboard", True), _flag("new_checkout", True)],
            stg_flags=[_flag("beta_dashboard", True)],  # new_checkout missing in staging
            prd_flags=[_flag("new_checkout", True)],    # beta_dashboard missing in production
        )
        comp = build_environment_comparison(snapshot)
        safety = evaluate_snapshot_safety(comp)

        beta = safety["flag_assessments"]["beta_dashboard"]
        self.assertEqual(beta["risk_level"], "MEDIUM")
        self.assertFalse(beta["is_safe_to_release"])
        self.assertIn("MISSING_FLAG_IN_ENVIRONMENT", [r["rule_id"] for r in beta["triggered_rules"]])
        self.assertIn("Production", beta["plain_english_explanation"])

        checkout = safety["flag_assessments"]["new_checkout"]
        self.assertEqual(checkout["risk_level"], "MEDIUM")
        self.assertFalse(checkout["is_safe_to_release"])
        self.assertIn("Staging", checkout["plain_english_explanation"])

    def test_configuration_value_mismatch_is_medium_risk_not_low(self):
        snapshot = _make_snapshot(
            dev_flags=[_flag("ai_recommendations", True, "model-pro")],
            stg_flags=[_flag("ai_recommendations", True, "model-fast")],
            prd_flags=[_flag("ai_recommendations", True, "model-fast")],
        )
        comp = build_environment_comparison(snapshot)
        report = comp["flag_reports"][0]
        self.assertTrue(report["has_differences"])
        self.assertIn("CONFIG_VALUE", [d["category"] for d in report["differences"]])

        safety = evaluate_snapshot_safety(comp)
        item = safety["flag_assessments"]["ai_recommendations"]
        self.assertEqual(item["risk_level"], "MEDIUM")
        self.assertFalse(item["is_safe_to_release"])
        self.assertIn("CONFIG_VALUE_MISMATCH", [r["rule_id"] for r in item["triggered_rules"]])

    def test_all_compared_values_consistent_is_low_risk(self):
        snapshot = _make_snapshot(
            dev_flags=[_flag("dark_mode", True, "slate")],
            stg_flags=[_flag("dark_mode", True, "slate")],
            prd_flags=[_flag("dark_mode", True, "slate")],
        )
        comp = build_environment_comparison(snapshot)
        safety = evaluate_snapshot_safety(comp)

        item = safety["flag_assessments"]["dark_mode"]
        self.assertEqual(item["risk_level"], "LOW")
        self.assertEqual(item["drift_status"], "MATCH")
        self.assertTrue(item["is_safe_to_release"])
        self.assertEqual(safety["overall_risk"], "LOW")
        self.assertTrue(safety["safe_to_release"])
        self.assertEqual([r["rule_id"] for r in item["triggered_rules"]], ["ALL_VALUES_CONSISTENT"])

    def test_incomplete_or_failed_api_fetch_is_unknown_never_safe(self):
        # Even though staging and production match, development fetch failed!
        snapshot = _make_snapshot(
            dev_flags=[],
            stg_flags=[_flag("dark_mode", True, "slate")],
            prd_flags=[_flag("dark_mode", True, "slate")],
            dev_ok=False,
            dev_error="Flagsmith HTTP 503",
        )
        comp = build_environment_comparison(snapshot)
        self.assertFalse(comp["fetch_complete"])
        self.assertEqual(comp["incomplete_environments"], ["development"])

        safety = evaluate_snapshot_safety(comp)
        item = safety["flag_assessments"]["dark_mode"]
        self.assertEqual(item["risk_level"], "UNKNOWN")
        self.assertEqual(item["drift_status"], "UNKNOWN")
        self.assertFalse(item["is_safe_to_release"])
        self.assertEqual(safety["overall_risk"], "UNKNOWN")
        self.assertFalse(safety["safe_to_release"])
        self.assertIn("FAILED_OR_INCOMPLETE_FETCH", [r["rule_id"] for r in item["triggered_rules"]])

    def test_empty_dataset_is_unknown_never_safe(self):
        snapshot = _make_snapshot(dev_flags=[], stg_flags=[], prd_flags=[])
        comp = build_environment_comparison(snapshot)
        safety = evaluate_snapshot_safety(comp)
        self.assertEqual(safety["overall_risk"], "UNKNOWN")
        self.assertFalse(safety["safe_to_release"])

    def test_proposed_release_simulation_is_deterministic(self):
        snapshot = _make_snapshot(
            dev_flags=[_flag("new_checkout", True, "v2")],
            stg_flags=[_flag("new_checkout", True, "v2")],
            prd_flags=[_flag("new_checkout", False, "v1")],
        )
        comp = build_environment_comparison(snapshot)

        # Promoting Staging (ON, v2) to Production makes all 3 envs consistent -> LOW
        safe_promo = assess_proposed_release(
            flag_name="new_checkout",
            source_env="staging",
            target_env="production",
            proposed_enabled=True,
            proposed_value="v2",
            comparison_report=comp,
        )
        self.assertEqual(safe_promo["risk_level"], "LOW")
        self.assertTrue(safe_promo["is_safe_to_release"])

        # Attempting to turn Production ON when Staging is OFF
        snapshot_stg_off = _make_snapshot(
            dev_flags=[_flag("new_checkout", True, "v2")],
            stg_flags=[_flag("new_checkout", False, "v2")],
            prd_flags=[_flag("new_checkout", False, "v2")],
        )
        comp_stg_off = build_environment_comparison(snapshot_stg_off)
        risky_promo = assess_proposed_release(
            flag_name="new_checkout",
            source_env="development",
            target_env="production",
            proposed_enabled=True,
            proposed_value="v2",
            comparison_report=comp_stg_off,
        )
        self.assertEqual(risky_promo["risk_level"], "HIGH")
        self.assertFalse(risky_promo["is_safe_to_release"])

    def test_safety_report_and_assess_release_endpoints(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/health":
                return httpx.Response(200, json={"status": "ok"})
            if request.url.path == "/api/v1/flags/":
                k = request.headers.get("X-Environment-Key")
                if k == "dev":
                    return httpx.Response(
                        200,
                        json=[{"feature": {"id": 1, "name": "new_checkout", "type": "STANDARD"}, "enabled": True, "feature_state_value": "v2"}],
                    )
                if k == "stg":
                    return httpx.Response(
                        200,
                        json=[{"feature": {"id": 1, "name": "new_checkout", "type": "STANDARD"}, "enabled": False, "feature_state_value": "v2"}],
                    )
                if k == "prd":
                    return httpx.Response(
                        200,
                        json=[{"feature": {"id": 1, "name": "new_checkout", "type": "STANDARD"}, "enabled": True, "feature_state_value": "v2"}],
                    )
            return httpx.Response(404)

        orig = flags_router_module.flagsmith_service
        flags_router_module.flagsmith_service = FlagsmithService(
            api_base="http://flagsmith.test/api/v1",
            origin="http://flagsmith.test",
            dev_key="dev",
            staging_key="stg",
            prod_key="prd",
            transport=httpx.MockTransport(handler),
        )
        try:
            client = TestClient(app)
            resp = client.get("/api/flags/safety-report")
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data["overall_risk"], "HIGH")
            self.assertFalse(data["safe_to_release"])
            self.assertTrue(data["fetch_complete"])
            self.assertEqual(data["flag_assessments"][0]["risk_level"], "HIGH")
            self.assertIn("assessed_at", data)

            assess_resp = client.post(
                "/api/flags/assess-release",
                json={
                    "flag_name": "new_checkout",
                    "source_env": "staging",
                    "target_env": "production",
                    "proposed_enabled": False,
                    "proposed_value": "v2",
                },
            )
            self.assertEqual(assess_resp.status_code, 200)
            assess_data = assess_resp.json()
            self.assertEqual(assess_data["risk_level"], "MEDIUM")
            self.assertFalse(assess_data["is_safe_to_release"])
        finally:
            flags_router_module.flagsmith_service = orig


if __name__ == "__main__":
    unittest.main()
