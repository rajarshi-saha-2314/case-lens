"""Shared fixtures. Integration tests run against a dedicated `<db>_test` database on DATABASE_URL's server."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import pytest

_base_url = os.environ.get("DATABASE_URL", "postgresql+asyncpg://caselens:caselens@localhost:5432/caselens")
_server, _, _dbname = _base_url.rpartition("/")
TEST_DB = _dbname.split("?")[0] + "_test"
os.environ["DATABASE_URL"] = f"{_server}/{TEST_DB}"
os.environ["LLM_PROVIDER"] = "fake"
# The fake provider parses tool JSON, so tests disable truncation (covered separately in test_context_budget).
os.environ["AGENT_MAX_CONTEXT_TOKENS"] = "1000000"
os.environ.setdefault("ANALYST_PASSWORD", "analyst-test-pw")
os.environ.setdefault("VIEWER_PASSWORD", "viewer-test-pw")
os.environ.setdefault("JWT_SECRET", "test-secret-for-unit-tests-only-0123456789")

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()
BACKEND_DIR = Path(__file__).resolve().parents[1]


async def _prepare_database() -> None:
    import asyncpg

    raw = _server.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(f"{raw}/postgres")
    try:
        if not await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", TEST_DB):
            await conn.execute(f'CREATE DATABASE "{TEST_DB}"')
    finally:
        await conn.close()
    conn = await asyncpg.connect(f"{raw}/{TEST_DB}")
    try:
        await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    finally:
        await conn.close()

    from alembic.config import Config

    from alembic import command

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    await asyncio.to_thread(command.upgrade, cfg, "head")


@pytest.fixture(scope="session")
async def migrated_db():
    try:
        await _prepare_database()
    except OSError as exc:  # no Postgres reachable
        pytest.skip(f"Postgres not reachable for integration tests: {exc}")
    yield
    from app.db.session import get_engine

    await get_engine().dispose()


@pytest.fixture
async def session(migrated_db):
    from app.db.session import get_sessionmaker

    async with get_sessionmaker()() as s:
        yield s


@pytest.fixture(scope="session")
async def seeded_db(migrated_db):
    from app.data_gen.seed import seed_database
    from app.db.session import get_sessionmaker

    async with get_sessionmaker()() as s:
        stats = await seed_database(s, seed=42)
    return stats


@pytest.fixture(scope="session")
async def pipeline_db(seeded_db):
    """Seeded DB + policies ingested + detection run and alerts persisted (no cases yet)."""
    from app.db.session import get_sessionmaker
    from app.detection.alerts import load_frames, persist_alerts
    from app.detection.service import run_detection
    from app.rag.ingest import ingest_policies

    async with get_sessionmaker()() as s:
        await ingest_policies(s)
        results, _ = run_detection(await load_frames(s))
        await persist_alerts(s, results)
        await s.commit()
    return seeded_db
