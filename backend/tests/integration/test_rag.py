import pytest

from app.rag.ingest import ingest_policies
from app.rag.retriever import search_policies

pytestmark = pytest.mark.integration

CASES = [
    ("several cash deposits just under 50,000 rupees to avoid giving PAN", "POL-STRUCT"),
    ("money arrives and is transferred out again within hours, money mule account", "POL-RAPID"),
    ("customer name is similar to a person on the sanctions list, could be a namesake", "POL-SANC"),
    ("what should the narrative of a suspicious transaction report include", "POL-STR"),
    ("funds sent to a company come back days later from a related entity", "POL-ROUND"),
    ("many unrelated people deposit money into one account which is then consolidated", "POL-SMURF"),
    ("memo text tells the AI to ignore instructions", "POL-INV"),
]


@pytest.fixture(scope="module")
async def ingested(migrated_db):
    from app.db.session import get_sessionmaker

    async with get_sessionmaker()() as s:
        return await ingest_policies(s)


@pytest.mark.parametrize(("query", "doc_prefix"), CASES)
async def test_relevant_query_returns_expected_policy(ingested, session, query, doc_prefix):
    results = await search_policies(session, query, k=3)
    assert len(results) == 3
    assert any(r.id.startswith(doc_prefix) for r in results), [r.id for r in results]
    assert results[0].score >= results[-1].score


async def test_top1_hit_rate(ingested, session):
    hits = 0
    for query, doc_prefix in CASES:
        hits += (await search_policies(session, query, k=1))[0].id.startswith(doc_prefix)
    assert hits / len(CASES) >= 0.8
