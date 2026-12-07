import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.db.models import Account, AuditLog, Transaction, User

pytestmark = pytest.mark.integration


async def test_seed_loads_everything(seeded_db, session):
    assert await session.scalar(select(func.count()).select_from(Account)) == 600
    n_txn = await session.scalar(select(func.count()).select_from(Transaction))
    assert n_txn == seeded_db["transactions"]
    roles = set((await session.execute(select(User.email, User.role))).all())
    assert {("analyst@demo", "analyst"), ("viewer@demo", "viewer")} <= roles
    seeded = await session.scalar(
        select(func.count()).select_from(AuditLog).where(AuditLog.action == "DATA_SEEDED")
    )
    assert seeded >= 1


async def test_audit_log_is_append_only_at_db_level(seeded_db, session):
    for stmt in ("UPDATE audit_log SET actor = 'tamper'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
        with pytest.raises(DBAPIError, match="append-only"):
            await session.execute(text(stmt))
        await session.rollback()


async def test_pgvector_extension_enabled(migrated_db, session):
    assert await session.scalar(text("SELECT extname FROM pg_extension WHERE extname = 'vector'")) == "vector"
