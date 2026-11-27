import json
import sys
import unittest
from pathlib import Path

import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from starlette.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.api import flags as flags_router_module
from app.database import Base, get_db
from app.main import app
from app.services.flagsmith import FlagsmithService


def _sample_sdk_flags(env_id: int, enabled_map: dict, value_map: dict):
    """Builds payloads strictly matching Flagsmith OpenAPI /api/v1/flags/ response schema."""
    return [
        {
            "id": 100 + idx,
            "feature": {
                "id": idx + 1,
                "name": name,
                "type": "STANDARD",
                "description": f"Flag {name}",
                "initial_value": value_map[name],
                "default_enabled": False,
            },
            "feature_state_value": value_map[name],
            "environment": env_id,
            "identity": None,
            "feature_segment": None,
            "enabled": enabled_map[name],
            "variant": None,
            "reason": None,
        }
        for idx, name in enumerate(
            ["new_checkout", "dark_mode", "ai_recommendations", "beta_dashboard", "payment_v2"]
        )
    ]


class FlagsmithAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_sdk_flags_normalization_and_no_secret_leakage(self):
        dev_secret = "dev_client_key_SECRET_VALUE"
        stg_secret = "stg_client_key_SECRET_VALUE"
        prd_secret = "prd_client_key_SECRET_VALUE"
        mgmt_secret = "org_mgmt_token_SECRET_VALUE"

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/health":
                return httpx.Response(200, json={"status": "ok"})
            if request.url.path == "/api/v1/projects/":
                self.assertEqual(request.headers.get("Authorization"), f"Api-Key {mgmt_secret}")
                return httpx.Response(200, json=[{"id": 10, "name": "FlagPilot Demo", "organisation": 1}])
            if request.url.path == "/api/v1/environments/":
                return httpx.Response(
                    200,
                    json={
                        "count": 3,
                        "results": [
                            {"id": 1, "name": "Development", "api_key": dev_secret, "use_v2_feature_versioning": False, "hide_sensitive_data": False},
                            {"id": 2, "name": "Staging", "api_key": stg_secret, "use_v2_feature_versioning": False, "hide_sensitive_data": False},
                            {"id": 3, "name": "Production", "api_key": prd_secret, "use_v2_feature_versioning": False, "hide_sensitive_data": False},
                        ],
                    },
                )
            if request.url.path == "/api/v1/projects/10/features/":
                return httpx.Response(
                    200,
                    json={
                        "count": 5,
                        "next": None,
                        "results": [
                            {"id": 1, "name": "new_checkout", "type": "STANDARD", "description": "Checkout v2", "is_archived": False, "is_server_key_only": False},
                            {"id": 2, "name": "dark_mode", "type": "STANDARD", "description": "Dark theme", "is_archived": False, "is_server_key_only": False},
                            {"id": 3, "name": "ai_recommendations", "type": "STANDARD", "description": "AI rec", "is_archived": False, "is_server_key_only": False},
                            {"id": 4, "name": "beta_dashboard", "type": "STANDARD", "description": "Beta dash", "is_archived": False, "is_server_key_only": False},
                            {"id": 5, "name": "payment_v2", "type": "STANDARD", "description": "Payment v2", "is_archived": False, "is_server_key_only": False},
                        ],
                    },
                )
            if request.url.path == "/api/v1/flags/":
                env_key = request.headers.get("X-Environment-Key")
                if env_key == dev_secret:
                    return httpx.Response(
                        200,
                        json=_sample_sdk_flags(
                            1,
                            {"new_checkout": True, "dark_mode": True, "ai_recommendations": True, "beta_dashboard": True, "payment_v2": True},
                            {"new_checkout": "v2", "dark_mode": "slate", "ai_recommendations": "pro", "beta_dashboard": "beta", "payment_v2": "stripe-v2"},
                        ),
                    )
                if env_key == stg_secret:
                    return httpx.Response(
                        200,
                        json=_sample_sdk_flags(
                            2,
                            {"new_checkout": True, "dark_mode": True, "ai_recommendations": True, "beta_dashboard": False, "payment_v2": True},
                            {"new_checkout": "v2", "dark_mode": "slate", "ai_recommendations": "fast", "beta_dashboard": "beta", "payment_v2": "stripe-v2"},
                        ),
                    )
                if env_key == prd_secret:
                    # Omit beta_dashboard in prod to verify CRITICAL_DRIFT detection
                    flags = _sample_sdk_flags(
                        3,
                        {"new_checkout": False, "dark_mode": True, "ai_recommendations": False, "beta_dashboard": False, "payment_v2": False},
                        {"new_checkout": "v1", "dark_mode": "slate", "ai_recommendations": "off", "beta_dashboard": "beta", "payment_v2": "stripe-v1"},
                    )
                    return httpx.Response(200, json=[f for f in flags if f["feature"]["name"] != "beta_dashboard"])
            return httpx.Response(404, json={"detail": "Not found"})

        service = FlagsmithService(
            api_base="http://flagsmith.test/api/v1",
            origin="http://flagsmith.test",
            dev_key=dev_secret,
            staging_key=stg_secret,
            prod_key=prd_secret,
            api_token=mgmt_secret,
            auth_scheme="Api-Key",
            project_id=10,
            transport=httpx.MockTransport(handler),
        )

        # Swap service & DB in-memory so unit tests never touch production flagpilot.db
        test_engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=test_engine)
        TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)

        def override_get_db():
            db = TestingSessionLocal()
            try:
                yield db
            finally:
                db.close()

        orig_service = flags_router_module.flagsmith_service
        flags_router_module.flagsmith_service = service
        app.dependency_overrides[get_db] = override_get_db
        try:
            client = TestClient(app)
            resp = client.get("/api/flags/compare")
            self.assertEqual(resp.status_code, 200)
            body = resp.json()

            # Verify zero secret leakage in serialized response
            serialized = json.dumps(body)
            for secret in [dev_secret, stg_secret, prd_secret, mgmt_secret]:
                self.assertNotIn(secret, serialized)

            self.assertTrue(body["flagsmith_health"]["reachable"])
            self.assertEqual(body["project"]["name"], "FlagPilot Demo")
            self.assertEqual(body["flags_detected_count"], 5)

            by_name = {item["flag_name"]: item for item in body["comparisons"]}
            self.assertEqual(by_name["dark_mode"]["drift_status"], "MATCH")
            self.assertEqual(by_name["new_checkout"]["drift_status"], "WARNING")
            self.assertEqual(by_name["beta_dashboard"]["drift_status"], "CRITICAL_DRIFT")
        finally:
            flags_router_module.flagsmith_service = orig_service
            app.dependency_overrides.clear()

    async def test_unreachable_flagsmith_is_reported_honestly(self):
        def failing_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("Connection refused", request=request)

        service = FlagsmithService(
            api_base="http://localhost:8000/api/v1",
            origin="http://localhost:8000",
            dev_key="dummy_key",
            transport=httpx.MockTransport(failing_handler),
        )
        snapshot = await service.gather_normalized_snapshot()
        self.assertFalse(snapshot["flagsmith_health"]["reachable"])
        self.assertIn("Connection refused", snapshot["flagsmith_health"]["error"])
        self.assertFalse(snapshot["env_results"]["development"]["reachable"])
        self.assertEqual(snapshot["env_results"]["development"]["flags"], [])


if __name__ == "__main__":
    unittest.main()
