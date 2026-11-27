import json
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.api import advisor as advisor_router_module
from app.config import Settings
from app.database import Base, get_db
from app.main import app
from app.models.audit import ApprovalRequest, AuditLog
from app.services.ai_advisor import AIAdvisorService
from app.services.flagsmith import FlagsmithService


def _flagsmith_handler_factory(requests_log, reachable=True, missing_prod=False):
    def handler(request: httpx.Request) -> httpx.Response:
        requests_log.append((request.method, request.url.path))
        if not reachable:
            return httpx.Response(503, json={"detail": "Service unavailable"})
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path == "/api/v1/flags/":
            key = request.headers.get("X-Environment-Key")
            if key == "dev":
                return httpx.Response(
                    200,
                    json=[
                        {
                            "feature": {"id": 1, "name": "payment_v2", "type": "STANDARD"},
                            "enabled": True,
                            "feature_state_value": "v2",
                        },
                        {
                            "feature": {"id": 2, "name": "new_checkout", "type": "STANDARD"},
                            "enabled": True,
                            "feature_state_value": "enabled",
                        },
                    ],
                )
            if key == "stg":
                return httpx.Response(
                    200,
                    json=[
                        {
                            "feature": {"id": 1, "name": "payment_v2", "type": "STANDARD"},
                            "enabled": False,
                            "feature_state_value": "v1",
                        },
                        {
                            "feature": {"id": 2, "name": "new_checkout", "type": "STANDARD"},
                            "enabled": True,
                            "feature_state_value": "enabled",
                        },
                    ],
                )
            if key == "prd":
                items = [
                    {
                        "feature": {"id": 1, "name": "payment_v2", "type": "STANDARD"},
                        "enabled": True,
                        "feature_state_value": "v2",
                    }
                ]
                if not missing_prod:
                    items.append(
                        {
                            "feature": {"id": 2, "name": "new_checkout", "type": "STANDARD"},
                            "enabled": False,
                            "feature_state_value": "disabled",
                        }
                    )
                return httpx.Response(200, json=items)
        return httpx.Response(404)

    return handler


class AIAdvisorTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        self.TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        Base.metadata.create_all(bind=self.engine)

        def override_get_db():
            db = self.TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        self._orig_db_override = app.dependency_overrides.get(get_db)
        self._orig_flagsmith = advisor_router_module.flagsmith_service
        self._orig_advisor = advisor_router_module.ai_advisor_service
        app.dependency_overrides[get_db] = override_get_db

    def tearDown(self):
        if self._orig_db_override is not None:
            app.dependency_overrides[get_db] = self._orig_db_override
        else:
            app.dependency_overrides.pop(get_db, None)
        advisor_router_module.flagsmith_service = self._orig_flagsmith
        advisor_router_module.ai_advisor_service = self._orig_advisor
        Base.metadata.drop_all(bind=self.engine)
        self.engine.dispose()

    def _seed_audit_records(self):
        db = self.TestingSessionLocal()
        try:
            db.add(
                ApprovalRequest(
                    flag_name="new_checkout",
                    source_env="staging",
                    target_env="production",
                    proposed_enabled=True,
                    proposed_value="enabled",
                    requester="alice",
                    status="PENDING",
                    reason="Promote tested checkout flow",
                    risk_level="LOW",
                    risk_summary="Consistent across dev and staging",
                )
            )
            db.add(
                AuditLog(
                    action="RELEASE_EXECUTED",
                    flag_name="payment_v2",
                    environment="development",
                    user="bob",
                    approval_result="APPROVED",
                    previous_state="OFF (value='v1')",
                    new_state="ON (value='v2')",
                    details="Verified Flagsmith state after update.",
                    timestamp=datetime(2026, 11, 27, 9, 30, 0, tzinfo=timezone.utc),
                )
            )
            db.commit()
        finally:
            db.close()

    def test_missing_api_key_uses_functional_rule_based_fallback_and_read_only(self):
        self._seed_audit_records()
        requests_log = []
        advisor_router_module.flagsmith_service = FlagsmithService(
            api_base="http://flagsmith.test/api/v1",
            origin="http://flagsmith.test",
            dev_key="dev",
            staging_key="stg",
            prod_key="prd",
            transport=httpx.MockTransport(_flagsmith_handler_factory(requests_log)),
        )
        cfg = Settings(AI_PROVIDER="auto", AI_API_KEY="", AI_MODEL="", AI_BASE_URL="")
        advisor_router_module.ai_advisor_service = AIAdvisorService(settings_obj=cfg)

        client = TestClient(app)
        status_resp = client.get("/api/advisor/status")
        self.assertEqual(status_resp.status_code, 200)
        st = status_resp.json()
        self.assertEqual(st["active_mode"], "rule_based_fallback")
        self.assertFalse(st["llm_api_key_configured"])
        self.assertTrue(st["advisory_only"])
        self.assertFalse(st["can_modify_flags"])
        self.assertFalse(st["can_bypass_approval"])

        resp = client.post(
            "/api/advisor/analyze",
            json={
                "flag_name": "payment_v2",
                "source_env": "staging",
                "target_env": "production",
                "proposed_enabled": True,
                "proposed_value": "v2",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        self.assertEqual(data["mode"], "rule_based_fallback")
        self.assertEqual(data["provider"], "rule_based")
        self.assertTrue(data["advisory_only"])
        self.assertFalse(data["safety_guarantees"]["can_modify_flags"])
        self.assertFalse(data["safety_guarantees"]["can_bypass_approval"])
        self.assertEqual(data["deterministic_baseline"]["overall_risk"], "HIGH")
        self.assertFalse(data["deterministic_baseline"]["safe_to_release"])

        analysis = data["analysis"]
        self.assertIn("payment_v2", analysis["referenced_flags"])
        self.assertIn("payment_v2", analysis["environment_differences_summary"])
        self.assertIn("HIGH", analysis["risk_rating_explanation"])
        self.assertGreaterEqual(len(analysis["release_checklist"]), 3)
        self.assertGreaterEqual(len(analysis["suggested_next_actions"]), 1)
        self.assertIn("RELEASE_EXECUTED", analysis["audit_summary"])
        self.assertIn("PENDING", analysis["audit_summary"])

        # Confirm strictly read-only interaction with Flagsmith (no POST/PUT/PATCH)
        self.assertTrue(all(method == "GET" for method, _ in requests_log))

    def test_gemini_provider_success_grounded_and_secret_not_leaked(self):
        self._seed_audit_records()
        requests_log = []
        advisor_router_module.flagsmith_service = FlagsmithService(
            api_base="http://flagsmith.test/api/v1",
            origin="http://flagsmith.test",
            dev_key="dev",
            staging_key="stg",
            prod_key="prd",
            transport=httpx.MockTransport(_flagsmith_handler_factory(requests_log)),
        )

        secret_key = "AIzaTestSuperSecretKey999"
        seen_headers = {}

        def llm_handler(request: httpx.Request) -> httpx.Response:
            seen_headers["x-goog-api-key"] = request.headers.get("x-goog-api-key")
            seen_headers["path"] = request.url.path
            grounded_json = {
                "environment_differences_summary": "payment_v2 is ON in Development and Production, while Staging is OFF. new_checkout is ON in Development and Staging, OFF in Production.",
                "risk_rating_explanation": "Overall posture is HIGH because payment_v2 triggers PROD_ON_STAGING_OFF.",
                "release_checklist": [
                    "Align payment_v2 in Staging with Production or stage a rollback.",
                    "Submit human approval in Release Center for new_checkout.",
                    "Verify Flagsmith read-back state after execution.",
                ],
                "suggested_next_actions": [
                    "Investigate Staging drift on payment_v2 before enabling new features.",
                    "Review PENDING approval for new_checkout.",
                ],
                "audit_summary": "1 audit event recorded (RELEASE_EXECUTED by bob on payment_v2) and 1 PENDING approval for new_checkout.",
                "referenced_flags": ["payment_v2", "new_checkout"],
            }
            return httpx.Response(
                200,
                json={
                    "candidates": [
                        {"content": {"parts": [{"text": json.dumps(grounded_json)}]}}
                    ]
                },
            )

        cfg = Settings(AI_PROVIDER="auto", AI_API_KEY=secret_key, AI_MODEL="gemini-2.5-flash")
        advisor_router_module.ai_advisor_service = AIAdvisorService(
            settings_obj=cfg,
            transport=httpx.MockTransport(llm_handler),
        )

        client = TestClient(app)
        status_data = client.get("/api/advisor/status").json()
        self.assertEqual(status_data["active_provider"], "gemini")
        self.assertEqual(status_data["active_mode"], "llm")
        self.assertTrue(status_data["llm_api_key_configured"])
        self.assertNotIn(secret_key, json.dumps(status_data))

        resp = client.post("/api/advisor/analyze", json={"flag_name": "payment_v2"})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["mode"], "llm")
        self.assertEqual(body["provider"], "gemini")
        self.assertEqual(seen_headers["x-goog-api-key"], secret_key)
        self.assertIn("/v1beta/models/gemini-2.5-flash:generateContent", seen_headers["path"])
        self.assertNotIn(secret_key, json.dumps(body))
        self.assertEqual(body["deterministic_baseline"]["overall_risk"], "HIGH")
        self.assertEqual(set(body["analysis"]["referenced_flags"]), {"payment_v2", "new_checkout"})

    def test_hallucinated_flag_is_rejected_and_falls_back_cleanly(self):
        requests_log = []
        advisor_router_module.flagsmith_service = FlagsmithService(
            api_base="http://flagsmith.test/api/v1",
            origin="http://flagsmith.test",
            dev_key="dev",
            staging_key="stg",
            prod_key="prd",
            transport=httpx.MockTransport(_flagsmith_handler_factory(requests_log)),
        )

        def hallucinating_handler(request: httpx.Request) -> httpx.Response:
            bad_json = {
                "environment_differences_summary": "invented_ghost_flag is enabled everywhere.",
                "risk_rating_explanation": "All safe.",
                "release_checklist": ["Deploy immediately."],
                "suggested_next_actions": ["Approve without checking."],
                "audit_summary": "Clean audit.",
                "referenced_flags": ["invented_ghost_flag"],
            }
            return httpx.Response(
                200,
                json={"choices": [{"message": {"content": json.dumps(bad_json)}}]},
            )

        cfg = Settings(AI_PROVIDER="openai", AI_API_KEY="sk-test-123", AI_MODEL="gpt-4o-mini")
        advisor_router_module.ai_advisor_service = AIAdvisorService(
            settings_obj=cfg,
            transport=httpx.MockTransport(hallucinating_handler),
        )

        client = TestClient(app)
        resp = client.post("/api/advisor/analyze", json={})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["mode"], "rule_based_fallback")
        self.assertIn("ungrounded flag(s): invented_ghost_flag", body["fallback_reason"])
        self.assertNotIn("invented_ghost_flag", body["analysis"]["referenced_flags"])
        self.assertEqual(body["deterministic_baseline"]["overall_risk"], "HIGH")

    def test_llm_http_failure_falls_back_without_leaking_key(self):
        requests_log = []
        advisor_router_module.flagsmith_service = FlagsmithService(
            api_base="http://flagsmith.test/api/v1",
            origin="http://flagsmith.test",
            dev_key="dev",
            staging_key="stg",
            prod_key="prd",
            transport=httpx.MockTransport(_flagsmith_handler_factory(requests_log)),
        )

        secret_key = "sk-secret-value-do-not-leak"

        def failing_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(f"Upstream error while authenticating with {secret_key}", request=request)

        cfg = Settings(AI_PROVIDER="openai", AI_API_KEY=secret_key)
        advisor_router_module.ai_advisor_service = AIAdvisorService(
            settings_obj=cfg,
            transport=httpx.MockTransport(failing_handler),
        )

        client = TestClient(app)
        resp = client.post("/api/advisor/analyze", json={"prefer_fallback": False})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["mode"], "rule_based_fallback")
        self.assertNotIn(secret_key, json.dumps(body))
        self.assertIn("[REDACTED]", body["fallback_reason"])

    def test_unavailable_flagsmith_and_empty_audit_reports_honestly(self):
        requests_log = []
        advisor_router_module.flagsmith_service = FlagsmithService(
            api_base="http://flagsmith.test/api/v1",
            origin="http://flagsmith.test",
            dev_key="dev",
            staging_key="stg",
            prod_key="prd",
            transport=httpx.MockTransport(_flagsmith_handler_factory(requests_log, reachable=False)),
        )
        cfg = Settings(AI_PROVIDER="rule_based", AI_API_KEY="")
        advisor_router_module.ai_advisor_service = AIAdvisorService(settings_obj=cfg)

        client = TestClient(app)
        resp = client.post("/api/advisor/analyze", json={"flag_name": "missing_flag"})
        self.assertEqual(resp.status_code, 200)
        body = resp.json()

        self.assertFalse(body["data_availability"]["flagsmith_reachable"])
        self.assertFalse(body["data_availability"]["fetch_complete"])
        self.assertEqual(body["data_availability"]["total_flags"], 0)
        self.assertEqual(body["data_availability"]["audit_events_count"], 0)
        self.assertEqual(body["deterministic_baseline"]["overall_risk"], "UNKNOWN")
        self.assertFalse(body["deterministic_baseline"]["safe_to_release"])
        self.assertEqual(body["analysis"]["referenced_flags"], [])
        self.assertIn("unavailable", body["analysis"]["environment_differences_summary"].lower())
        self.assertIn("no audit events", body["analysis"]["audit_summary"].lower())


if __name__ == "__main__":
    unittest.main()
