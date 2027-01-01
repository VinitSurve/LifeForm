"""Pytest configuration and shared synthetic test fixtures."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.auth import AuthenticatedUser, get_current_user
from app.main import app


@pytest.fixture
def anon_client():
    app.dependency_overrides.clear()
    with TestClient(app) as client:
        yield client


@pytest.fixture
def auth_client():
    app.dependency_overrides[get_current_user] = lambda: AuthenticatedUser(
        user_id="synthetic-user-001", email="synthetic@example.test", role="authenticated"
    )
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
