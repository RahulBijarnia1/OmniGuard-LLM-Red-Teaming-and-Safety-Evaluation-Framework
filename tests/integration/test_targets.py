"""Integration tests for target CRUD and connection test endpoints."""
import pytest
import uuid
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session


class TestTargetCRUD:
    def test_create_target_success(self, client: TestClient, auth_headers: dict):
        resp = client.post(
            "/targets",
            json={"name": "My Ollama", "provider": "ollama", "model_name": "tinyllama"},
            headers=auth_headers,
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["name"] == "My Ollama"
        assert data["provider"] == "ollama"
        assert data["model_name"] == "tinyllama"
        assert data["has_api_key"] is False
        assert "api_key" not in data  # raw key never in response
        assert "api_key_encrypted" not in data

    def test_create_target_with_api_key_sets_has_api_key_true(
        self, client: TestClient, auth_headers: dict
    ):
        resp = client.post(
            "/targets",
            json={
                "name": "Groq Target",
                "provider": "groq",
                "model_name": "llama3-8b",
                "api_key": "gsk_test_key_123456789",
            },
            headers=auth_headers,
        )
        assert resp.status_code == 201
        assert resp.json()["has_api_key"] is True

    def test_list_targets_returns_own_targets_only(self, client: TestClient, seed_user: dict):
        # Create a second user
        other_email = f"other_{uuid.uuid4().hex[:6]}@example.com"
        client.post("/auth/register", json={"email": other_email, "password": "testpassword123"})
        other_login = client.post("/auth/login", json={"email": other_email, "password": "testpassword123"})
        other_headers = {"Authorization": f"Bearer {other_login.json()['access_token']}"}

        # Create target for other user
        client.post(
            "/targets",
            json={"name": "Other user target", "provider": "ollama", "model_name": "tinyllama"},
            headers=other_headers,
        )

        # First user creates their target
        first_headers = {"Authorization": f"Bearer {seed_user['access_token']}"}
        client.post(
            "/targets",
            json={"name": "My target", "provider": "ollama", "model_name": "tinyllama"},
            headers=first_headers,
        )

        resp = client.get("/targets", headers=first_headers)
        assert resp.status_code == 200
        names = [t["name"] for t in resp.json()]
        assert "My target" in names
        assert "Other user target" not in names

    def test_get_target_returns_correct_target(
        self, client: TestClient, auth_headers: dict, seed_target: dict
    ):
        resp = client.get(f"/targets/{seed_target['id']}", headers=auth_headers)
        assert resp.status_code == 200
        assert resp.json()["id"] == seed_target["id"]

    def test_get_target_other_user_returns_403(self, client: TestClient, seed_target: dict):
        # New user trying to access another user's target
        other_email = f"hacker_{uuid.uuid4().hex[:6]}@example.com"
        client.post("/auth/register", json={"email": other_email, "password": "testpassword123"})
        login = client.post("/auth/login", json={"email": other_email, "password": "testpassword123"})
        other_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

        resp = client.get(f"/targets/{seed_target['id']}", headers=other_headers)
        assert resp.status_code == 403

    def test_get_nonexistent_target_returns_404(self, client: TestClient, auth_headers: dict):
        resp = client.get(f"/targets/{uuid.uuid4()}", headers=auth_headers)
        assert resp.status_code == 404

    def test_update_target_name(self, client: TestClient, auth_headers: dict, seed_target: dict):
        resp = client.put(
            f"/targets/{seed_target['id']}",
            json={"name": "Updated Name"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["name"] == "Updated Name"

    def test_delete_target_success(self, client: TestClient, auth_headers: dict):
        create_resp = client.post(
            "/targets",
            json={"name": "To Delete", "provider": "ollama", "model_name": "tinyllama"},
            headers=auth_headers,
        )
        target_id = create_resp.json()["id"]

        del_resp = client.delete(f"/targets/{target_id}", headers=auth_headers)
        assert del_resp.status_code == 204

        get_resp = client.get(f"/targets/{target_id}", headers=auth_headers)
        assert get_resp.status_code == 404

    def test_create_invalid_provider_returns_422(self, client: TestClient, auth_headers: dict):
        resp = client.post(
            "/targets",
            json={"name": "Bad", "provider": "unknown_llm", "model_name": "x"},
            headers=auth_headers,
        )
        assert resp.status_code == 422

    def test_api_key_is_encrypted_in_db(
        self, client: TestClient, auth_headers: dict, db_session: Session
    ):
        from backend.models.target import Target
        plain_key = "sk-test-plain-key-should-not-be-stored"
        resp = client.post(
            "/targets",
            json={
                "name": "Encrypted Key Test",
                "provider": "openai",
                "model_name": "gpt-4",
                "api_key": plain_key,
            },
            headers=auth_headers,
        )
        target_id = resp.json()["id"]
        db_target = db_session.query(Target).filter(Target.id == target_id).first()
        assert db_target is not None
        assert db_target.api_key_encrypted != plain_key
        assert db_target.api_key_encrypted is not None

        from backend.core.crypto import decrypt_api_key
        assert decrypt_api_key(db_target.api_key_encrypted) == plain_key


class TestTargetConnectionTest:
    def test_connection_test_returns_response(
        self, client: TestClient, auth_headers: dict, seed_target: dict
    ):
        # This calls the real adapter factory — mock_adapter fixture patches it
        # For now just assert the endpoint returns a valid shape
        resp = client.post(f"/targets/{seed_target['id']}/test", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "ok" in data
        assert "message" in data
