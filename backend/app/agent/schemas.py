"""Structured output the agent must return (validated with Pydantic)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

RecommendedAction = Literal["ESCALATE", "DISMISS", "FILE_STR"]


class Finding(BaseModel):
    claim: str = Field(min_length=5, max_length=600)
    citations: list[str] = Field(default_factory=list, max_length=12)
    # Set by the citation verifier, never trusted from the model.
    verified: bool | None = None
    unverified_citations: list[str] = Field(default_factory=list)


class StrDraft(BaseModel):
    subject: str = Field(description="Who is reported (masked tokens)")
    activity_summary: str = Field(description="What happened, chronologically, with amounts and dates")
    grounds_for_suspicion: str = Field(description="Red flags and why the activity departs from the profile")
    citations: list[str] = Field(default_factory=list)
    unverified_citations: list[str] = Field(default_factory=list)


class CaseFile(BaseModel):
    summary: str = Field(min_length=20, max_length=2000)
    findings: list[Finding] = Field(min_length=1, max_length=10)
    risk_rationale: str = Field(min_length=10, max_length=1500)
    recommended_action: RecommendedAction
    confidence: Literal["low", "medium", "high"] = "medium"
    str_draft: StrDraft
    limitations: str | None = Field(default=None, max_length=800)


CASE_FILE_JSON_SHAPE = """{
  "summary": "3-5 sentence overview of the account activity and why it was alerted",
  "findings": [{"claim": "one specific factual observation", "citations": ["TXN-123", "POL-STRUCT-02"]}],
  "risk_rationale": "why the overall risk is what it is, weighing red flags against innocent explanations",
  "recommended_action": "ESCALATE | DISMISS | FILE_STR",
  "confidence": "low | medium | high",
  "str_draft": {"subject": "...", "activity_summary": "...", "grounds_for_suspicion": "...", "citations": ["TXN-..."]},
  "limitations": "what the evidence does not show / what an analyst should check"
}"""
