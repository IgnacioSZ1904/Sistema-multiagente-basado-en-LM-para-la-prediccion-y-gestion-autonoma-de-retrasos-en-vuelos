"""
tests/unit/test_cors.py
=======================
Tests de la configuración CORS de la API (evolutivo B2-cors-configurable).

No dependen de la base de datos ni de Ollama: solo usan /api/health,
así que funcionan en CI.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.app.api.app import app
from config.settings import Settings, _parse_csv

ALLOWED = "http://localhost:5173"
FOREIGN = "https://evil.example"


@pytest.fixture
def client():
    return TestClient(app)


def test_parse_csv_strips_spaces_and_empty_items():
    assert _parse_csv(" a, b ,, ") == ["a", "b"]


def test_default_origins_include_vite_dev_server():
    assert ALLOWED in Settings.CORS_ORIGINS
    assert "*" not in Settings.CORS_ORIGINS


def test_allowed_origin_receives_permission(client):
    response = client.get("/api/health", headers={"Origin": ALLOWED})
    assert response.headers.get("access-control-allow-origin") == ALLOWED


def test_foreign_origin_receives_no_permission(client):
    response = client.get("/api/health", headers={"Origin": FOREIGN})
    assert "access-control-allow-origin" not in response.headers


def test_responses_do_not_allow_credentials(client):
    response = client.get("/api/health", headers={"Origin": ALLOWED})
    assert "access-control-allow-credentials" not in response.headers


def test_preflight_allows_post_with_content_type(client):
    response = client.options("/api/query", headers={
        "Origin": ALLOWED,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "Content-Type",
    })
    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") == ALLOWED


def test_preflight_rejects_unused_method(client):
    response = client.options("/api/query", headers={
        "Origin": ALLOWED,
        "Access-Control-Request-Method": "DELETE",
    })
    assert response.status_code == 400
