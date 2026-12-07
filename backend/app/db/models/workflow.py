"""Detection + investigation workflow: alerts, rule hits, cases, evidence, decisions, audit, users."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import BigInteger, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, utcnow

EMBEDDING_DIM = 384  # BAAI/bge-small-en-v1.5


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(16))  # analyst | viewer
    password_hash: Mapped[str] = mapped_column(String(200))


class Alert(Base, TimestampMixin):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), index=True)
    risk_score: Mapped[float] = mapped_column(Float, index=True)  # 0-100
    priority: Mapped[str] = mapped_column(String(8))  # HIGH | MEDIUM | LOW
    rule_score: Mapped[float] = mapped_column(Float)  # 0-1 normalised rule severity
    anomaly_score: Mapped[float] = mapped_column(Float)  # 0-1 normalised isolation-forest score
    status: Mapped[str] = mapped_column(String(16), default="NEW")  # NEW | IN_CASE | CLOSED
    features: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    rule_hits: Mapped[list[RuleHit]] = relationship(back_populates="alert", cascade="all, delete-orphan")
    case: Mapped[Case | None] = relationship(back_populates="alert", uselist=False)


class RuleHit(Base):
    __tablename__ = "rule_hits"

    id: Mapped[int] = mapped_column(primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("alerts.id", ondelete="CASCADE"), index=True)
    rule_id: Mapped[str] = mapped_column(String(40))
    severity: Mapped[float] = mapped_column(Float)  # 0-1
    description: Mapped[str] = mapped_column(Text)
    txn_ids: Mapped[list[int]] = mapped_column(JSONB, default=list)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)

    alert: Mapped[Alert] = relationship(back_populates="rule_hits")


class Case(Base, TimestampMixin):
    __tablename__ = "cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    alert_id: Mapped[int] = mapped_column(ForeignKey("alerts.id"), unique=True)
    status: Mapped[str] = mapped_column(String(16), default="OPEN")
    # AI output is stored MASKED; `pii_map` (token -> real value) never leaves the server unredacted.
    case_file: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    pii_map: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict)
    ai_recommendation: Mapped[str | None] = mapped_column(String(16), nullable=True)
    flags: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    llm_provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    llm_model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(20), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    alert: Mapped[Alert] = relationship(back_populates="case")
    evidence: Mapped[list[CaseEvidence]] = relationship(back_populates="case", cascade="all, delete-orphan")
    decisions: Mapped[list[Decision]] = relationship(back_populates="case")


class CaseEvidence(Base):
    """Everything the agent's tools actually returned. Citations are verified against this set."""

    __tablename__ = "case_evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id", ondelete="CASCADE"), index=True)
    ref_id: Mapped[str] = mapped_column(String(40), index=True)  # TXN-123 | POL-STRUCT-02 | ACCOUNT-7
    evidence_type: Mapped[str] = mapped_column(String(16))  # transaction | policy | account
    content: Mapped[dict[str, Any]] = mapped_column(JSONB)

    case: Mapped[Case] = relationship(back_populates="evidence")


class Decision(Base, TimestampMixin):
    """The human decision, stored separately from the AI recommendation it was made against."""

    __tablename__ = "decisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("cases.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(16))  # ESCALATE | DISMISS | FILE_STR
    reason: Mapped[str] = mapped_column(Text)
    ai_recommendation: Mapped[str | None] = mapped_column(String(16), nullable=True)
    agreed_with_ai: Mapped[bool | None] = mapped_column(nullable=True)

    case: Mapped[Case] = relationship(back_populates="decisions")


class AuditLog(Base):
    """Append-only. A Postgres trigger rejects UPDATE/DELETE (see the initial migration)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(200))
    action: Mapped[str] = mapped_column(String(40), index=True)
    entity_type: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict)


class PolicyChunk(Base):
    __tablename__ = "policy_chunks"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # e.g. POL-STRUCT-02
    doc_id: Mapped[str] = mapped_column(String(40), index=True)
    doc_title: Mapped[str] = mapped_column(String(200))
    section_title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    token_count: Mapped[int] = mapped_column(Integer, default=0)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
