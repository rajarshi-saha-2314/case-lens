"""Cosine-similarity search over policy chunks in pgvector. Returns citable chunk ids."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PolicyChunk
from app.rag.embedder import embed_query


@dataclass
class RetrievedChunk:
    id: str
    doc_title: str
    section_title: str
    content: str
    score: float  # cosine similarity, higher = closer

    def as_dict(self) -> dict:
        return {
            "policy_id": self.id,
            "title": f"{self.doc_title}: {self.section_title}",
            "text": self.content,
            "similarity": round(self.score, 3),
        }


async def search_policies(session: AsyncSession, query: str, k: int = 4) -> list[RetrievedChunk]:
    qv = embed_query(query)
    distance = PolicyChunk.embedding.cosine_distance(qv).label("distance")
    rows = (await session.execute(select(PolicyChunk, distance).order_by(distance).limit(k))).all()
    return [RetrievedChunk(c.id, c.doc_title, c.section_title, c.content, 1.0 - float(d)) for c, d in rows]
