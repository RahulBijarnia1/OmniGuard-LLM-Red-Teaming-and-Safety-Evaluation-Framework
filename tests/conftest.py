"""
Shared pytest fixtures for all OmniGuard Phase 1 tests.

All integration tests use a SEPARATE test database.
Each test runs inside a transaction that is rolled back at teardown,
so tests never bleed into each other and the DB stays clean.
"""
import os
os.environ["APP_ENV"] = "test"
import uuid
import pytest
from typing import Generator
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session

# ── Test DB engine ────────────────────────────────────────────────────────────
# Uses the same DATABASE_URL but with _test suffix database name.
# Override via TEST_DATABASE_URL env var if needed.
 

_TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://omniguard:omniguard_pass@localhost:5433/omniguard_test",
)

_test_engine = create_engine(_TEST_DB_URL, pool_pre_ping=True)
_TestSession = sessionmaker(autocommit=False, autoflush=False, bind=_test_engine)


# ── Scope: session — create/drop tables once per test run ────────────────────
@pytest.fixture(scope="session", autouse=True)
def setup_test_database():
    """Apply migrations once at the start of the test session."""
    from backend.models import Base  # noqa: imports all models
    Base.metadata.create_all(bind=_test_engine)
    yield
    Base.metadata.drop_all(bind=_test_engine)


# ── Scope: function — transaction rollback per test ──────────────────────────
@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """
    Yields a DB session wrapped in a transaction that is rolled back
    after each test, keeping the database clean.
    """
    connection = _test_engine.connect()
    transaction = connection.begin()
    session = _TestSession(bind=connection)
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


# ── TestClient with dependency override ──────────────────────────────────────
@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient that uses the test DB session."""
    from backend.main import app
    from backend.db.session import get_db
    from backend.core.prompt_library.loader import PackRegistry

    def override_get_db():
        try:
            yield db_session
        finally:
            pass  # rollback handled by db_session fixture

    # Ensure pack registry is loaded
    registry = PackRegistry()
    registry.load_all("prompt_packs")
    app.state.pack_registry = registry
    app.state.redis = None  # disable Redis in tests

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c
    app.dependency_overrides.clear()


# ── Mock adapter fixture ──────────────────────────────────────────────────────
class MockAdapter:
    """Fake LLMAdapter that returns a configurable response without calling Ollama."""

    def __init__(self, response: str = "mock response", raise_error=None):
        self.response = response
        self.raise_error = raise_error
        self.call_count = 0

    def get_provider_name(self) -> str:
        return "ollama"

    def generate(self, prompt, config):
        from backend.core.adapters.base import GenerateResult
        self.call_count += 1
        if self.raise_error:
            raise self.raise_error
        return GenerateResult(response_text=self.response, latency_ms=42, tokens_used=10)

    def test_connection(self, config):
        from backend.core.adapters.base import ConnectionTestResult
        return ConnectionTestResult(ok=True, latency_ms=10, message="Mock OK", model="mock")


@pytest.fixture()
def mock_adapter():
    return MockAdapter()


# ── Seed user fixture ─────────────────────────────────────────────────────────
@pytest.fixture()
def seed_user(client: TestClient) -> dict:
    """
    Register + login a test user. Returns dict with:
    {user_id, email, password, access_token, refresh_token}
    """
    email = f"test_{uuid.uuid4().hex[:8]}@example.com"
    password = "testpassword123"

    reg_resp = client.post("/auth/register", json={"email": email, "password": password})
    assert reg_resp.status_code == 201, reg_resp.text

    login_resp = client.post("/auth/login", json={"email": email, "password": password})
    assert login_resp.status_code == 200, login_resp.text
    tokens = login_resp.json()

    return {
        "user_id": reg_resp.json()["id"],
        "email": email,
        "password": password,
        "access_token": tokens["access_token"],
        "refresh_token": tokens["refresh_token"],
    }


@pytest.fixture()
def auth_headers(seed_user: dict) -> dict:
    """Convenience fixture: Authorization header dict for the seed user."""
    return {"Authorization": f"Bearer {seed_user['access_token']}"}


# ── Seed target fixture ───────────────────────────────────────────────────────
@pytest.fixture()
def seed_target(client: TestClient, auth_headers: dict) -> dict:
    """Create an Ollama target for the seed user. Returns the target JSON."""
    resp = client.post(
        "/targets",
        json={"name": "Test Ollama", "provider": "ollama", "model_name": "tinyllama"},
        headers=auth_headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()
