"""Integration tests for auth endpoints."""
import pytest
from fastapi.testclient import TestClient


class TestRegister:
    def test_register_success(self, client: TestClient):
        resp = client.post(
            "/auth/register",
            json={"email": "newuser@example.com", "password": "strongpassword123"},
        )
        assert resp.status_code == 201
        data = resp.json()
        assert data["email"] == "newuser@example.com"
        assert "id" in data
        assert "hashed_password" not in data

    def test_register_duplicate_email_returns_409(self, client: TestClient):
        payload = {"email": "dup@example.com", "password": "strongpassword123"}
        client.post("/auth/register", json=payload)
        resp = client.post("/auth/register", json=payload)
        assert resp.status_code == 409
        assert resp.json()["detail"]["code"] == "EMAIL_TAKEN"

    def test_register_email_is_lowercased(self, client: TestClient):
        resp = client.post(
            "/auth/register",
            json={"email": "UPPER@EXAMPLE.COM", "password": "strongpassword123"},
        )
        assert resp.status_code == 201
        assert resp.json()["email"] == "upper@example.com"

    def test_register_short_password_returns_422(self, client: TestClient):
        resp = client.post(
            "/auth/register",
            json={"email": "short@example.com", "password": "short"},
        )
        assert resp.status_code == 422

    def test_register_invalid_email_returns_422(self, client: TestClient):
        resp = client.post(
            "/auth/register",
            json={"email": "not-an-email", "password": "strongpassword123"},
        )
        assert resp.status_code == 422


class TestLogin:
    def test_login_success_returns_tokens(self, client: TestClient, seed_user: dict):
        resp = client.post(
            "/auth/login",
            json={"email": seed_user["email"], "password": seed_user["password"]},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"
        assert data["expires_in"] > 0

    def test_login_wrong_password_returns_401(self, client: TestClient, seed_user: dict):
        resp = client.post(
            "/auth/login",
            json={"email": seed_user["email"], "password": "wrongpassword999"},
        )
        assert resp.status_code == 401

    def test_login_unknown_email_returns_401(self, client: TestClient):
        resp = client.post(
            "/auth/login",
            json={"email": "nobody@example.com", "password": "strongpassword123"},
        )
        assert resp.status_code == 401


class TestTokenRefresh:
    def test_refresh_with_valid_refresh_token_returns_new_access_token(
        self, client: TestClient, seed_user: dict
    ):
        resp = client.post(
            "/auth/token/refresh",
            json={"refresh_token": seed_user["refresh_token"]},
        )
        assert resp.status_code == 200
        assert "access_token" in resp.json()

    def test_refresh_with_access_token_returns_401(self, client: TestClient, seed_user: dict):
        resp = client.post(
            "/auth/token/refresh",
            json={"refresh_token": seed_user["access_token"]},  # wrong type
        )
        assert resp.status_code == 401

    def test_refresh_with_garbage_returns_401(self, client: TestClient):
        resp = client.post("/auth/token/refresh", json={"refresh_token": "garbage.token.here"})
        assert resp.status_code == 401


class TestProtectedRoute:
    def test_health_is_public(self, client: TestClient):
        resp = client.get("/health")
        assert resp.status_code == 200

    def test_targets_requires_auth(self, client: TestClient):
        resp = client.get("/targets")
        assert resp.status_code == 401

    def test_campaigns_requires_auth(self, client: TestClient):
        resp = client.get("/campaigns")
        assert resp.status_code == 401

    def test_packs_requires_auth(self, client: TestClient):
        resp = client.get("/packs")
        assert resp.status_code == 401
