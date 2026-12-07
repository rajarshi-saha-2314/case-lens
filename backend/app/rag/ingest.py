"""Ingest policy notes: markdown -> chunks -> embeddings -> pgvector (policy_chunks).

uv run python -m app.rag.ingest
"""

from __future__ import annotations

import asyncio

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases import audit
from app.db.models import PolicyChunk
from app.db.session import get_sessionmaker
from app.rag.chunker import load_policy_chunks
from app.rag.embedder import embed_passages


async def ingest_policies(session: AsyncSession) -> int:
    chunks = load_policy_chunks()
    vectors = embed_passages([c.embed_text for c in chunks])
    await session.execute(delete(PolicyChunk))
    session.add_all(
        PolicyChunk(
            id=c.id,
            doc_id=c.doc_id,
            doc_title=c.doc_title,
            section_title=c.section_title,
            content=c.content,
            token_count=c.word_count,
            embedding=v,
        )
        for c, v in zip(chunks, vectors, strict=True)
    )
    audit.record(
        session,
        actor="system:ingest",
        action="POLICIES_INGESTED",
        entity_type="policy_chunks",
        details={"chunks": len(chunks), "documents": len({c.doc_id for c in chunks})},
    )
    await session.commit()
    return len(chunks)


async def main() -> None:
    async with get_sessionmaker()() as session:
        n = await ingest_policies(session)
    print(f"Ingested {n} policy chunks")


if __name__ == "__main__":
    asyncio.run(main())
