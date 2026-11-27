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

from app.api import approvals as approvals_router_module
from app.api import flags as flags_router_module
from app.database import Base, get_db
from app.main import app
from app.services.flagsmith import FlagsmithService


class StatefulFlagsmithTransport(httpx.AsyncBaseTransport):
    """
    Stateful in-memory Flagsmith API simulator grounded in official OpenAPI v1 paths.
    Used exclusively by automated workflow tests to test real read -> write -> verify -> rollback flows.
    """

    def __init__(self, use_v2=False, stale_read_after_write=False, prod_project_id=10):
        self.use_v2 = use_v2
        self.stale_read_after_write = stale_read_after_write
        self.prod_project_id = prod_project_id
        self.state = {
            "dev_key": {"enabled": True, "value": "v2"},
            "stg_key": {"enabled": True, "value": "v2"},
            "prd_key": {"enabled": False, "value": "v1"},
        }
        self.draft_pending = None
        self.requests_log = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.requests_log.append((request.method, path))

        if path == "/health":
            return httpx.Response(200, json={"status": "ok"})

        if path == "/api/v1/flags/":
            env_key = request.headers.get("X-Environment-Key")
            st = self.state.get(env_key)
            if not st:
                return httpx.Response(401, json={"detail": "Invalid key"})
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 100,
                        "feature": {"id": 1, "name": "new_checkout", "type": "STANDARD", "description": "Checkout v2"},
                        "feature_state_value": st["value"],
                        "enabled": st["enabled"],
                    }
                ],
            )

        if path == "/api/v1/projects/":
            return httpx.Response(200, json=[{"id": 10, "name": "FlagPilot Demo", "organisation": 1}])

        if path == "/api/v1/environments/":
            return httpx.Response(
                200,
                json={
                    "count": 3,
                    "results": [
                        {"id": 1, "name": "Development", "api_key": "dev_key", "project": 10, "use_v2_feature_versioning": self.use_v2},
                        {"id": 2, "name": "Staging", "api_key": "stg_key", "project": 10, "use_v2_feature_versioning": self.use_v2},
                        {"id": 3, "name": "Production", "api_key": "prd_key", "project": self.prod_project_id, "use_v2_feature_versioning": self.use_v2},
                    ],
                },
            )

        if path.startswith("/api/v1/environments/") and path.count("/") == 5:
            env_key = path.strip("/").split("/")[-1]
            env_ids = {"dev_key": 1, "stg_key": 2, "prd_key": 3}
            proj_id = self.prod_project_id if env_key == "prd_key" else 10
            return httpx.Response(
                200,
                json={
                    "id": env_ids[env_key],
                    "name": env_key,
                    "api_key": env_key,
                    "project": proj_id,
                    "use_v2_feature_versioning": self.use_v2,
                },
            )

        if path == "/api/v1/projects/10/features/":
            return httpx.Response(
                200,
                json={
                    "count": 1,
                    "next": None,
                    "results": [{"id": 1, "name": "new_checkout", "type": "STANDARD", "description": "Checkout v2"}],
                },
            )

        # v1 featurestates list + PATCH
        if path == "/api/v1/environments/prd_key/featurestates/":
            return httpx.Response(
                200,
                json={"count": 1, "results": [{"id": 501, "feature": 1, "identity": None, "feature_segment": None}]},
            )
        if path == "/api/v1/environments/stg_key/featurestates/":
            return httpx.Response(
                200,
                json={"count": 1, "results": [{"id": 502, "feature": 1, "identity": None, "feature_segment": None}]},
            )

        if path == "/api/v1/features/featurestates/501/" and request.method == "PATCH":
            body = json.loads(request.content.decode("utf-8"))
            assert "environment" in body and "feature" in body, "Flagsmith requires environment and feature in PATCH payload"
            if not self.stale_read_after_write:
                self.state["prd_key"] = {
                    "enabled": body["enabled"],
                    "value": body["feature_state_value"]["string_value"],
                }
            return httpx.Response(200, json={"id": 501, "enabled": body["enabled"]})

        # v2 feature versioning endpoints
        if path == "/api/v1/environments/3/features/1/versions/" and request.method == "POST":
            return httpx.Response(201, json={"uuid": "ver-uuid-123"})

        if path == "/api/v1/environments/3/features/1/versions/ver-uuid-123/featurestates/" and request.method == "GET":
            return httpx.Response(200, json={"results": [{"id": 901, "feature_segment": None}]})

        if path == "/api/v1/environments/3/features/1/versions/ver-uuid-123/featurestates/901/" and request.method == "PATCH":
            body = json.loads(request.content.decode("utf-8"))
            self.draft_pending = {
                "enabled": body["enabled"],
                "value": body["feature_state_value"]["string_value"],
            }
            return httpx.Response(200, json={"id": 901})

        if path == "/api/v1/environments/3/features/1/versions/ver-uuid-123/publish/" and request.method == "POST":
            if self.draft_pending and not self.stale_read_after_write:
                self.state["prd_key"] = self.draft_pending
            return httpx.Response(200, json={"published": True})

        return httpx.Response(404, json={"detail": f"Unhandled mock path: {request.method} {path}"})


class ReleaseWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

        def override_db():
            db = TestingSession()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_db
        self.orig_flags_svc = flags_router_module.flagsmith_service
        self.orig_approvals_svc = approvals_router_module.flagsmith_service
        self.client = TestClient(app)

    def tearDown(self):
        flags_router_module.flagsmith_service = self.orig_flags_svc
        approvals_router_module.flagsmith_service = self.orig_approvals_svc
        app.dependency_overrides.clear()

    def _wire_transport(self, transport: StatefulFlagsmithTransport, project_id=10):
        svc = FlagsmithService(
            api_base="http://flagsmith.test/api/v1",
            origin="http://flagsmith.test",
            dev_key="dev_key",
            staging_key="stg_key",
            prod_key="prd_key",
            api_token="org_server_token",
            auth_scheme="Api-Key",
            project_id=project_id,
            transport=transport,
        )
        flags_router_module.flagsmith_service = svc
        approvals_router_module.flagsmith_service = svc
        return svc

    def test_end_to_end_release_verification_and_rollback(self):
        transport = StatefulFlagsmithTransport(use_v2=False)
        self._wire_transport(transport)

        # 1. Assess deterministic risk & preview
        assess = self.client.post(
            "/api/flags/assess-release",
            json={
                "flag_name": "new_checkout",
                "source_env": "staging",
                "target_env": "production",
                "proposed_enabled": True,
                "proposed_value": "v2",
            },
        )
        self.assertEqual(assess.status_code, 200)
        self.assertEqual(assess.json()["risk_level"], "LOW")

        # 2. Submit controlled change request
        created = self.client.post(
            "/api/approvals",
            json={
                "flag_name": "new_checkout",
                "source_env": "staging",
                "target_env": "production",
                "proposed_enabled": True,
                "proposed_value": "v2",
                "requester": "Alice",
                "reason": "Promote checkout v2 after staging soak",
            },
        )
        self.assertEqual(created.status_code, 201)
        req_data = created.json()
        req_id = req_data["id"]
        self.assertEqual(req_data["status"], "PENDING")
        self.assertTrue(req_data["previous_present"])
        self.assertFalse(req_data["previous_enabled"])
        self.assertEqual(req_data["previous_value"], "v1")

        # 3. Security: Production approval without explicit confirmation must fail
        blocked = self.client.post(
            f"/api/approvals/{req_id}/action",
            json={"action": "APPROVE", "reviewer": "Bob", "confirm_production": False},
        )
        self.assertEqual(blocked.status_code, 400)
        self.assertEqual(transport.state["prd_key"], {"enabled": False, "value": "v1"})

        # 4. Human approval WITH explicit production confirmation -> executes & verifies via read-back
        approved = self.client.post(
            f"/api/approvals/{req_id}/action",
            json={
                "action": "APPROVE",
                "reviewer": "Bob",
                "notes": "Verified metrics in staging",
                "confirm_production": True,
            },
        )
        self.assertEqual(approved.status_code, 200)
        app_data = approved.json()
        self.assertEqual(app_data["status"], "APPLIED")
        self.assertTrue(app_data["verified_enabled"])
        self.assertEqual(app_data["verified_value"], "v2")
        self.assertEqual(transport.state["prd_key"], {"enabled": True, "value": "v2"})

        # 5. Rollback without confirmation must fail
        rb_no_confirm = self.client.post(
            f"/api/approvals/{req_id}/rollback",
            json={"actor": "Bob", "confirm_rollback": False, "confirm_production": False},
        )
        self.assertEqual(rb_no_confirm.status_code, 400)

        # 6. Controlled Rollback with confirmation restores previous state & verifies
        rb_ok = self.client.post(
            f"/api/approvals/{req_id}/rollback",
            json={
                "actor": "Bob",
                "notes": "Rolling back checkout v2",
                "confirm_rollback": True,
                "confirm_production": True,
            },
        )
        self.assertEqual(rb_ok.status_code, 200)
        self.assertEqual(rb_ok.json()["status"], "ROLLED_BACK")
        self.assertEqual(transport.state["prd_key"], {"enabled": False, "value": "v1"})

        # 7. Audit logs contain actor, timestamp, environment, action, approval_result, prev/new state
        logs = self.client.get("/api/approvals/audit-logs").json()
        actions = [l["action"] for l in logs]
        self.assertIn("APPROVAL_REQUESTED", actions)
        self.assertIn("PRODUCTION_CONFIRMATION_REQUIRED", actions)
        self.assertIn("APPROVAL_APPROVED", actions)
        self.assertIn("RELEASE_APPLIED", actions)
        self.assertIn("RELEASE_ROLLED_BACK", actions)
        applied_log = next(l for l in logs if l["action"] == "RELEASE_APPLIED")
        self.assertEqual(applied_log["environment"], "production")
        self.assertEqual(applied_log["approval_result"], "APPLIED")
        self.assertEqual(json.loads(applied_log["previous_state"])["value"], "v1")
        self.assertEqual(json.loads(applied_log["new_state"])["value"], "v2")

    def test_v2_feature_versioning_release_workflow(self):
        transport = StatefulFlagsmithTransport(use_v2=True)
        self._wire_transport(transport)

        created = self.client.post(
            "/api/approvals",
            json={
                "flag_name": "new_checkout",
                "source_env": "staging",
                "target_env": "production",
                "proposed_enabled": True,
                "proposed_value": "v2",
                "requester": "Alice",
                "reason": "Test v2 publish flow",
            },
        )
        req_id = created.json()["id"]
        res = self.client.post(
            f"/api/approvals/{req_id}/action",
            json={"action": "APPROVE", "reviewer": "Bob", "confirm_production": True},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["status"], "APPLIED")
        self.assertIn(("POST", "/api/v1/environments/3/features/1/versions/ver-uuid-123/publish/"), transport.requests_log)

    def test_release_fails_if_flagsmith_read_back_does_not_confirm(self):
        transport = StatefulFlagsmithTransport(stale_read_after_write=True)
        self._wire_transport(transport)

        created = self.client.post(
            "/api/approvals",
            json={
                "flag_name": "new_checkout",
                "source_env": "staging",
                "target_env": "production",
                "proposed_enabled": True,
                "proposed_value": "v2",
                "requester": "Alice",
                "reason": "Test verification mismatch",
            },
        )
        req_id = created.json()["id"]
        res = self.client.post(
            f"/api/approvals/{req_id}/action",
            json={"action": "APPROVE", "reviewer": "Bob", "confirm_production": True},
        )
        self.assertEqual(res.status_code, 502)

        # Must be recorded as FAILED in SQLite, never APPLIED
        all_reqs = self.client.get("/api/approvals").json()
        self.assertEqual(all_reqs[0]["status"], "FAILED")
        self.assertIn("Verification mismatch", all_reqs[0]["execution_error"])

        logs = self.client.get("/api/approvals/audit-logs").json()
        self.assertIn("RELEASE_EXECUTION_FAILED", [l["action"] for l in logs])

    def test_rollback_detects_concurrent_changes_and_blocks_overwrite(self):
        transport = StatefulFlagsmithTransport()
        self._wire_transport(transport)

        created = self.client.post(
            "/api/approvals",
            json={
                "flag_name": "new_checkout",
                "source_env": "staging",
                "target_env": "production",
                "proposed_enabled": True,
                "proposed_value": "v2",
                "requester": "Alice",
                "reason": "Apply v2 before external change",
            },
        )
        req_id = created.json()["id"]
        self.client.post(
            f"/api/approvals/{req_id}/action",
            json={"action": "APPROVE", "reviewer": "Bob", "confirm_production": True},
        )

        # External actor modifies Flagsmith directly outside FlagPilot
        transport.state["prd_key"] = {"enabled": True, "value": "v3-hotfix"}

        rb = self.client.post(
            f"/api/approvals/{req_id}/rollback",
            json={"actor": "Bob", "confirm_rollback": True, "confirm_production": True},
        )
        self.assertEqual(rb.status_code, 409)
        # Concurrent change must NOT be overwritten
        self.assertEqual(transport.state["prd_key"], {"enabled": True, "value": "v3-hotfix"})

        logs = self.client.get("/api/approvals/audit-logs").json()
        conflict_log = next(l for l in logs if l["action"] == "ROLLBACK_CONFLICT_DETECTED")
        self.assertEqual(conflict_log["approval_result"], "CONFLICT_BLOCKED")

    def test_input_validation_and_project_authorization(self):
        # Arbitrary environment ID rejected
        bad_env = self.client.post(
            "/api/approvals",
            json={
                "flag_name": "new_checkout",
                "source_env": "staging",
                "target_env": "99999",
                "proposed_enabled": True,
                "reason": "Invalid target test",
            },
        )
        self.assertEqual(bad_env.status_code, 422)

        # Invalid flag name rejected
        bad_flag = self.client.post(
            "/api/approvals",
            json={
                "flag_name": "../bad flag!",
                "source_env": "staging",
                "target_env": "production",
                "proposed_enabled": True,
                "reason": "Invalid flag name test",
            },
        )
        self.assertEqual(bad_flag.status_code, 422)

        # Unauthorized Flagsmith project mismatch blocked (403)
        transport = StatefulFlagsmithTransport(prod_project_id=999)
        self._wire_transport(transport, project_id=10)
        created = self.client.post(
            "/api/approvals",
            json={
                "flag_name": "new_checkout",
                "source_env": "staging",
                "target_env": "production",
                "proposed_enabled": True,
                "proposed_value": "v2",
                "requester": "Alice",
                "reason": "Cross project guard test",
            },
        )
        req_id = created.json()["id"]
        res = self.client.post(
            f"/api/approvals/{req_id}/action",
            json={"action": "APPROVE", "reviewer": "Bob", "confirm_production": True},
        )
        self.assertEqual(res.status_code, 403)


if __name__ == "__main__":
    unittest.main()
