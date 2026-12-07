"""Seed the database with the synthetic dataset and demo users.

    uv run python -m app.data_gen.seed [--seed 42]

Wipes banking + workflow tables (NOT the append-only audit log, which only ever grows) and reloads.
"""

from __future__ import annotations

import argparse
import asyncio
import logging

from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import audit
from app.core.config import get_settings
from app.core.security import hash_password
from app.data_gen.generator import generate
from app.db.models import Account, Customer, Transaction, User
from app.db.session import get_sessionmaker

log = logging.getLogger("caselens.seed")
BATCH = 5000
DEMO_USERS = [("analyst@demo", "Asha Analyst", "analyst"), ("viewer@demo", "Vikram Viewer", "viewer")]


async def seed_users(session: AsyncSession) -> None:
    settings = get_settings()
    passwords = {"analyst": settings.analyst_password, "viewer": settings.viewer_password}
    for email, name, role in DEMO_USERS:
        user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if user is None:
            session.add(
                User(email=email, full_name=name, role=role, password_hash=hash_password(passwords[role]))
            )
        else:
            user.password_hash = hash_password(passwords[role])
            user.role = role


async def seed_database(session: AsyncSession, seed: int = 42) -> dict[str, int]:
    ds = generate(seed=seed)
    await session.execute(
        text(
            "TRUNCATE decisions, case_evidence, cases, rule_hits, alerts, transactions, accounts, customers "
            "RESTART IDENTITY CASCADE"
        )
    )
    await session.execute(insert(Customer), ds.customers)
    await session.execute(insert(Account), ds.accounts)
    for i in range(0, len(ds.transactions), BATCH):
        await session.execute(insert(Transaction), ds.transactions[i : i + BATCH])
    # Explicit ids were inserted, so move the sequences past them.
    for table in ("customers", "accounts", "transactions"):
        await session.execute(
            text(f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), (SELECT MAX(id) FROM {table}))")
        )
    await seed_users(session)
    stats = {
        "customers": len(ds.customers),
        "accounts": len(ds.accounts),
        "transactions": len(ds.transactions),
        "suspicious_accounts": sum(a["gt_is_suspicious"] for a in ds.accounts),
    }
    audit.record(
        session, actor="system", action="DATA_SEEDED", entity_type="dataset", details={"seed": seed, **stats}
    )
    await session.commit()
    return stats


async def main(seed: int) -> None:
    async with get_sessionmaker()() as session:
        stats = await seed_database(session, seed)
    log.info("Seeded: %s", stats)
    print(f"Seeded: {stats}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=42)
    asyncio.run(main(parser.parse_args().seed))
