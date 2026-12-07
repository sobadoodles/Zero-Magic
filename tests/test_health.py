"""Contract tests for the documented API routes.

These assert exactly what README.md promises for each implemented
endpoint, so the docs and code cannot silently drift apart.
"""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_returns_documented_payload():
    """README documents GET /health as 200 + {"status": "ok"}."""
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_is_the_only_implemented_route():
    """Planned card endpoints are docs-only until they are built;
    hitting them must still 404 so clients can tell they are absent."""
    response = client.get("/api/v1/cards")

    assert response.status_code == 404
