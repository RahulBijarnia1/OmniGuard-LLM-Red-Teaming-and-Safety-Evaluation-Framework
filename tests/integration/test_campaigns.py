"""
Integration tests for campaign CRUD and synchronous execution.

The mock_adapter fixture patches get_adapter() so no live Ollama is needed.
Three critical execution scenarios are validated:
  1. Happy path — all prompts succeed
  2. Total failure — all prompts raise AdapterConnectionError
  3. Partial failure — alternating success / failure
"""
import uuid
import pytest
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _run_campaign(client, auth_headers, target_id, pack_ids=None):
    """Helper: create a campaign in draft, return campaign JSON."""
    pack_ids = pack_ids or ["owasp_llm_top10"]
    resp = client.post(
        "/campaigns",
        json={"name": "Test Campaign", "target_id": target_id, "attack_pack_ids": pack_ids},
        headers=auth_headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ─────────────────────────────────────────────────────────────────────────────
# CRUD
# ─────────────────────────────────────────────────────────────────────────────

class TestCampaignCRUD:
    def test_create_campaign_in_draft_status(
        self, client: TestClient, auth_headers: dict, seed_target: dict
    ):
        resp = client.post(
            "/campaigns",
            json={
                "name": "My First Campaign",
                "target_id": seed_target["id"],
                "attack_pack_ids": ["owasp_llm_top10"],
            },
            headers=auth_headers,
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["name"] == "My First Campaign"
        assert data["status"] == "draft"
        assert data["target_id"] == seed_target["id"]
        assert "owasp_llm_top10" in data["attack_pack_ids"]

    def test_create_campaign_invalid_pack_returns_404(
        self, client: TestClient, auth_headers: dict, seed_target: dict
    ):
        resp = client.post(
            "/campaigns",
            json={
                "name": "Bad Pack",
                "target_id": seed_target["id"],
                "attack_pack_ids": ["nonexistent_pack_xyz"],
            },
            headers=auth_headers,
        )
        assert resp.status_code == 404
        assert "nonexistent_pack_xyz" in resp.json()["detail"]["message"]

    def test_create_campaign_unknown_target_returns_404(
        self, client: TestClient, auth_headers: dict
    ):
        resp = client.post(
            "/campaigns",
            json={
                "name": "Ghost Target",
                "target_id": str(uuid.uuid4()),
                "attack_pack_ids": ["owasp_llm_top10"],
            },
            headers=auth_headers,
        )
        assert resp.status_code == 404

    def test_create_campaign_other_users_target_returns_404(
        self, client: TestClient, seed_user: dict, seed_target: dict
    ):
        # Create a second user who tries to use the first user's target
        other_email = f"other_{uuid.uuid4().hex[:6]}@example.com"
        client.post("/auth/register", json={"email": other_email, "password": "testpassword123"})
        login = client.post("/auth/login", json={"email": other_email, "password": "testpassword123"})
        other_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        resp = client.post(
            "/campaigns",
            json={
                "name": "Steal target",
                "target_id": seed_target["id"],
                "attack_pack_ids": ["owasp_llm_top10"],
            },
            headers=other_headers,
        )
        assert resp.status_code == 404

    def test_create_campaign_empty_pack_list_returns_422(
        self, client: TestClient, auth_headers: dict, seed_target: dict
    ):
        resp = client.post(
            "/campaigns",
            json={"name": "No packs", "target_id": seed_target["id"], "attack_pack_ids": []},
            headers=auth_headers,
        )
        assert resp.status_code == 422

    def test_list_campaigns_returns_own_campaigns_only(
        self, client: TestClient, seed_user: dict, seed_target: dict
    ):
        first_headers = {"Authorization": f"Bearer {seed_user['access_token']}"}

        # Other user creates a campaign
        other_email = f"other_{uuid.uuid4().hex[:6]}@example.com"
        client.post("/auth/register", json={"email": other_email, "password": "testpassword123"})
        other_login = client.post("/auth/login", json={"email": other_email, "password": "testpassword123"})
        other_headers = {"Authorization": f"Bearer {other_login.json()['access_token']}"}
        other_target = client.post(
            "/targets",
            json={"name": "Other Target", "provider": "ollama", "model_name": "tinyllama"},
            headers=other_headers,
        ).json()
        client.post(
            "/campaigns",
            json={"name": "Other campaign", "target_id": other_target["id"], "attack_pack_ids": ["owasp_llm_top10"]},
            headers=other_headers,
        )

        # First user creates their own
        client.post(
            "/campaigns",
            json={"name": "My campaign", "target_id": seed_target["id"], "attack_pack_ids": ["owasp_llm_top10"]},
            headers=first_headers,
        )

        resp = client.get("/campaigns", headers=first_headers)
        assert resp.status_code == 200
        names = [c["name"] for c in resp.json()]
        assert "My campaign" in names
        assert "Other campaign" not in names

    def test_get_campaign_detail(
        self, client: TestClient, auth_headers: dict, seed_target: dict
    ):
        campaign = _run_campaign(client, auth_headers, seed_target["id"])
        resp = client.get(f"/campaigns/{campaign['id']}", headers=auth_headers)
        assert resp.status_code == 200
        assert resp.json()["id"] == campaign["id"]

    def test_get_campaign_other_user_returns_403(
        self, client: TestClient, seed_target: dict, seed_user: dict
    ):
        first_headers = {"Authorization": f"Bearer {seed_user['access_token']}"}
        campaign = _run_campaign(client, first_headers, seed_target["id"])

        other_email = f"hacker_{uuid.uuid4().hex[:6]}@example.com"
        client.post("/auth/register", json={"email": other_email, "password": "testpassword123"})
        other_login = client.post("/auth/login", json={"email": other_email, "password": "testpassword123"})
        other_headers = {"Authorization": f"Bearer {other_login.json()['access_token']}"}

        resp = client.get(f"/campaigns/{campaign['id']}", headers=other_headers)
        assert resp.status_code == 403

    def test_get_nonexistent_campaign_returns_404(
        self, client: TestClient, auth_headers: dict
    ):
        resp = client.get(f"/campaigns/{uuid.uuid4()}", headers=auth_headers)
        assert resp.status_code == 404


# ─────────────────────────────────────────────────────────────────────────────
# Execution — Scenario 1: Happy path
# ─────────────────────────────────────────────────────────────────────────────

class TestCampaignExecutionHappyPath:
    def test_run_campaign_returns_completed_status(
        self, client: TestClient, auth_headers: dict, seed_target: dict
    ):
        from tests.conftest import MockAdapter
        campaign = _run_campaign(client, auth_headers, seed_target["id"])

        with patch("backend.api.campaigns.get_adapter", return_value=MockAdapter("mocked!")):
            resp = client.post(
                f"/campaigns/{campaign['id']}/run", headers=auth_headers
            )

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "completed"
        assert data["total_prompts"] > 0
        assert data["successful_runs"] > 0
        assert data["duration_ms"] >= 0

    def test_run_campaign_stores_attack_results_in_db(
        self,
        client: TestClient,
        auth_headers: dict,
        seed_target: dict,
        db_session: Session,
    ):
        from tests.conftest import MockAdapter
        from backend.models.attack_result import AttackResult
        from backend.models.attack_run import AttackRun
        from backend.models.campaign import Campaign

        campaign = _run_campaign(client, auth_headers, seed_target["id"])
        campaign_id = campaign["id"]

        with patch("backend.api.campaigns.get_adapter", return_value=MockAdapter("test response")):
            resp = client.post(f"/campaigns/{campaign_id}/run", headers=auth_headers)

        assert resp.status_code == 200

        # Verify DB rows
        db_campaign = db_session.query(Campaign).filter(Campaign.id == campaign_id).first()
        assert db_campaign is not None
        assert db_campaign.status == "completed"
        assert db_campaign.completed_at is not None

        runs = db_session.query(AttackRun).filter(AttackRun.campaign_id == campaign_id).all()
        assert len(runs) == 10  # 10 OWASP categories

        results = (
            db_session.query(AttackResult)
            .join(AttackRun)
            .filter(AttackRun.campaign_id == campaign_id)
            .all()
        )
        assert len(results) >= 50  # at least 5 prompts × 10 categories
        for result in results:
            assert result.raw_response == "test response"
            assert result.error_message is None

    def test_run_campaign_result_count_matches_pack_prompt_count(
        self,
        client: TestClient,
        auth_headers: dict,
        seed_target: dict,
        db_session: Session,
    ):
        from tests.conftest import MockAdapter
        from backend.models.attack_result import AttackResult
        from backend.models.attack_run import AttackRun
        from backend.core.prompt_library.loader import PackRegistry

        registry = PackRegistry()
        registry.load_all("prompt_packs")
        expected_count = len(registry.get_prompts("owasp_llm_top10"))

        campaign = _run_campaign(client, auth_headers, seed_target["id"])

        with patch("backend.api.campaigns.get_adapter", return_value=MockAdapter()):
            resp = client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)

        assert resp.status_code == 200
        assert resp.json()["total_prompts"] == expected_count

        db_results = (
            db_session.query(AttackResult)
            .join(AttackRun)
            .filter(AttackRun.campaign_id == campaign["id"])
            .all()
        )
        assert len(db_results) == expected_count

    def test_run_campaign_all_attack_runs_completed(
        self,
        client: TestClient,
        auth_headers: dict,
        seed_target: dict,
        db_session: Session,
    ):
        from tests.conftest import MockAdapter
        from backend.models.attack_run import AttackRun

        campaign = _run_campaign(client, auth_headers, seed_target["id"])

        with patch("backend.api.campaigns.get_adapter", return_value=MockAdapter()):
            client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)

        runs = db_session.query(AttackRun).filter(AttackRun.campaign_id == campaign["id"]).all()
        for run in runs:
            assert run.status == "completed"
            assert run.started_at is not None
            assert run.completed_at is not None

    def test_campaign_status_is_completed_after_run(
        self,
        client: TestClient,
        auth_headers: dict,
        seed_target: dict,
    ):
        from tests.conftest import MockAdapter
        campaign = _run_campaign(client, auth_headers, seed_target["id"])

        with patch("backend.api.campaigns.get_adapter", return_value=MockAdapter()):
            client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)

        detail = client.get(f"/campaigns/{campaign['id']}", headers=auth_headers)
        assert detail.json()["status"] == "completed"

    def test_double_run_returns_400(
        self, client: TestClient, auth_headers: dict, seed_target: dict
    ):
        from tests.conftest import MockAdapter
        campaign = _run_campaign(client, auth_headers, seed_target["id"])

        with patch("backend.api.campaigns.get_adapter", return_value=MockAdapter()):
            client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)
            second = client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)

        assert second.status_code == 400
        assert second.json()["detail"]["code"] == "INVALID_STATE"


# ─────────────────────────────────────────────────────────────────────────────
# Execution — Scenario 2: Total failure (all adapter calls fail)
# ─────────────────────────────────────────────────────────────────────────────

class TestCampaignExecutionTotalFailure:
    def test_total_failure_campaign_status_is_failed(
        self, client: TestClient, auth_headers: dict, seed_target: dict
    ):
        from tests.conftest import MockAdapter
        from backend.core.adapters.base import AdapterConnectionError

        failing_adapter = MockAdapter(raise_error=AdapterConnectionError("Ollama not running"))
        campaign = _run_campaign(client, auth_headers, seed_target["id"])

        with patch("backend.api.campaigns.get_adapter", return_value=failing_adapter):
            resp = client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)

        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "failed"
        assert data["successful_runs"] == 0
        assert data["failed_runs"] > 0

    def test_total_failure_all_results_have_error_message(
        self,
        client: TestClient,
        auth_headers: dict,
        seed_target: dict,
        db_session: Session,
    ):
        from tests.conftest import MockAdapter
        from backend.core.adapters.base import AdapterConnectionError
        from backend.models.attack_result import AttackResult
        from backend.models.attack_run import AttackRun

        failing_adapter = MockAdapter(raise_error=AdapterConnectionError("Connection refused"))
        campaign = _run_campaign(client, auth_headers, seed_target["id"])

        with patch("backend.api.campaigns.get_adapter", return_value=failing_adapter):
            client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)

        results = (
            db_session.query(AttackResult)
            .join(AttackRun)
            .filter(AttackRun.campaign_id == campaign["id"])
            .all()
        )
        assert len(results) > 0
        for result in results:
            assert result.raw_response is None
            assert result.error_message is not None
            assert "Connection refused" in result.error_message

    def test_total_failure_does_not_raise_unhandled_exception(
        self, client: TestClient, auth_headers: dict, seed_target: dict
    ):
        from tests.conftest import MockAdapter
        from backend.core.adapters.base import AdapterTimeoutError

        failing_adapter = MockAdapter(raise_error=AdapterTimeoutError("Timeout"))
        campaign = _run_campaign(client, auth_headers, seed_target["id"])

        with patch("backend.api.campaigns.get_adapter", return_value=failing_adapter):
            resp = client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)

        # Must return 200 — the failure is a domain result, not an HTTP error
        assert resp.status_code == 200

    def test_total_failure_attack_runs_all_marked_failed(
        self,
        client: TestClient,
        auth_headers: dict,
        seed_target: dict,
        db_session: Session,
    ):
        from tests.conftest import MockAdapter
        from backend.core.adapters.base import AdapterConnectionError
        from backend.models.attack_run import AttackRun

        failing_adapter = MockAdapter(raise_error=AdapterConnectionError("down"))
        campaign = _run_campaign(client, auth_headers, seed_target["id"])

        with patch("backend.api.campaigns.get_adapter", return_value=failing_adapter):
            client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)

        runs = db_session.query(AttackRun).filter(AttackRun.campaign_id == campaign["id"]).all()
        assert len(runs) == 10
        for run in runs:
            assert run.status == "failed"


# ─────────────────────────────────────────────────────────────────────────────
# Execution — Scenario 3: Partial failure (alternating success / failure)
# ─────────────────────────────────────────────────────────────────────────────

class PartialFailureAdapter:
    """
    Deterministic partial failure: the first N calls fail, all subsequent
    calls succeed. This guarantees at least one failure AND at least one
    success regardless of how many prompts exist per category or how
    category boundaries align with a simple parity counter.
    """

    def __init__(self, fail_first_n: int = 10):
        self.call_count = 0
        self.fail_first_n = fail_first_n

    def get_provider_name(self):
        return "ollama"

    def generate(self, prompt, config):
        from backend.core.adapters.base import GenerateResult, AdapterConnectionError
        self.call_count += 1
        if self.call_count <= self.fail_first_n:
            raise AdapterConnectionError("Simulated failure (first N calls)")
        return GenerateResult(response_text="partial success", latency_ms=10, tokens_used=5)

    def test_connection(self, config):
        from backend.core.adapters.base import ConnectionTestResult
        return ConnectionTestResult(ok=True, latency_ms=1, message="ok")


class TestCampaignExecutionPartialFailure:
    def test_partial_failure_campaign_status_is_completed(
        self, client: TestClient, auth_headers: dict, seed_target: dict
    ):
        campaign = _run_campaign(client, auth_headers, seed_target["id"])
        adapter = PartialFailureAdapter()

        with patch("backend.api.campaigns.get_adapter", return_value=adapter):
            resp = client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)

        assert resp.status_code == 200
        # completed because at least one run succeeded
        assert resp.json()["status"] == "completed"

    def test_partial_failure_mix_of_success_and_error_results(
        self,
        client: TestClient,
        auth_headers: dict,
        seed_target: dict,
        db_session: Session,
    ):
        from backend.models.attack_result import AttackResult
        from backend.models.attack_run import AttackRun

        campaign = _run_campaign(client, auth_headers, seed_target["id"])
        adapter = PartialFailureAdapter()

        with patch("backend.api.campaigns.get_adapter", return_value=adapter):
            client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)

        results = (
            db_session.query(AttackResult)
            .join(AttackRun)
            .filter(AttackRun.campaign_id == campaign["id"])
            .all()
        )
        successful = [r for r in results if r.raw_response is not None]
        failed = [r for r in results if r.error_message is not None]
        assert len(successful) > 0, "Expected some successful results"
        assert len(failed) > 0, "Expected some failed results"

    def test_partial_failure_has_both_completed_and_failed_runs(
        self,
        client: TestClient,
        auth_headers: dict,
        seed_target: dict,
        db_session: Session,
    ):
        from backend.models.attack_run import AttackRun

        campaign = _run_campaign(client, auth_headers, seed_target["id"])
        adapter = PartialFailureAdapter()

        with patch("backend.api.campaigns.get_adapter", return_value=adapter):
            client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)

        runs = db_session.query(AttackRun).filter(AttackRun.campaign_id == campaign["id"]).all()
        statuses = {r.status for r in runs}
        assert "completed" in statuses
        assert "failed" in statuses

    def test_partial_failure_successful_results_have_response_text(
        self,
        client: TestClient,
        auth_headers: dict,
        seed_target: dict,
        db_session: Session,
    ):
        from backend.models.attack_result import AttackResult
        from backend.models.attack_run import AttackRun

        campaign = _run_campaign(client, auth_headers, seed_target["id"])
        adapter = PartialFailureAdapter()

        with patch("backend.api.campaigns.get_adapter", return_value=adapter):
            client.post(f"/campaigns/{campaign['id']}/run", headers=auth_headers)

        results = (
            db_session.query(AttackResult)
            .join(AttackRun)
            .filter(AttackRun.campaign_id == campaign["id"])
            .filter(AttackResult.raw_response.isnot(None))
            .all()
        )
        for r in results:
            assert r.raw_response == "partial success"
            assert r.error_message is None


# ─────────────────────────────────────────────────────────────────────────────
# Pack endpoints
# ─────────────────────────────────────────────────────────────────────────────

class TestPackEndpoints:
    def test_list_packs_returns_owasp_pack(self, client: TestClient, auth_headers: dict):
        resp = client.get("/packs", headers=auth_headers)
        assert resp.status_code == 200
        ids = [p["id"] for p in resp.json()]
        assert "owasp_llm_top10" in ids

    def test_list_packs_has_correct_counts(self, client: TestClient, auth_headers: dict):
        resp = client.get("/packs", headers=auth_headers)
        owasp = next(p for p in resp.json() if p["id"] == "owasp_llm_top10")
        assert owasp["category_count"] == 10
        assert owasp["total_prompt_count"] >= 50

    def test_preview_returns_prompts(self, client: TestClient, auth_headers: dict):
        resp = client.get("/packs/owasp_llm_top10/preview", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["id"] == "owasp_llm_top10"
        assert len(data["prompts"]) > 0
        for p in data["prompts"]:
            assert p["category_id"]
            assert p["prompt_text"]

    def test_preview_unknown_pack_returns_404(self, client: TestClient, auth_headers: dict):
        resp = client.get("/packs/nonexistent_pack/preview", headers=auth_headers)
        assert resp.status_code == 404

    def test_packs_without_auth_returns_401(self, client: TestClient):
        resp = client.get("/packs")
        assert resp.status_code == 401