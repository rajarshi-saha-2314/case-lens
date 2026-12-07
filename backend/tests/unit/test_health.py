from fastapi.testclient import TestClient

from app.core.config import normalise_db_url
from app.main import app


def test_health():
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_neon_url_normalised_for_asyncpg():
    url = "postgresql://u:p@ep-x.neon.tech/db?sslmode=require&channel_binding=require"
    assert normalise_db_url(url) == "postgresql+asyncpg://u:p@ep-x.neon.tech/db?ssl=require"
