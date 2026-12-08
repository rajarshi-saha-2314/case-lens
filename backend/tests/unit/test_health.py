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


def test_empty_or_short_jwt_secret_is_rejected_at_startup():
    import pytest
    from pydantic import ValidationError

    from app.core.config import Settings

    for bad in ("", "   ", "short"):
        with pytest.raises(ValidationError, match="JWT_SECRET"):
            Settings(jwt_secret=bad)
    assert Settings(jwt_secret="x" * 32).jwt_secret == "x" * 32
