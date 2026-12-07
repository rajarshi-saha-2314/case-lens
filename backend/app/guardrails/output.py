"""Output guardrail: parse + schema-validate the model's JSON, and keep it advisory ("recommend", never "decide")."""

from __future__ import annotations

import json
import re

from pydantic import ValidationError

from app.agent.schemas import CaseFile
from app.guardrails import injection

DECISION_LANGUAGE = re.compile(
    r"\b(i|we) (have )?(filed|dismissed|closed|frozen|blocked|escalated)\b|\bcase (is )?closed\b|"
    r"\b(account|funds) (has been |have been |is |are )?(frozen|blocked)\b|\bfinal decision\b",
    re.I,
)


class OutputValidationError(ValueError):
    pass


def _extract_json(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start != -1 and end > start:
            return json.loads(raw[start : end + 1])
        raise


def parse_case_file(raw: str | None) -> CaseFile:
    if not raw:
        raise OutputValidationError("empty response")
    try:
        return CaseFile.model_validate(_extract_json(raw))
    except (json.JSONDecodeError, ValidationError) as exc:
        raise OutputValidationError(str(exc)[:1500]) from exc


def review_output(case: CaseFile) -> list[str]:
    """Issues to flag for the analyst. The case file is still shown, with these warnings."""
    issues: list[str] = []
    text = " ".join([case.summary, case.risk_rationale, *(f.claim for f in case.findings)])
    if DECISION_LANGUAGE.search(text):
        issues.append("decision_language: the AI wrote as if it had taken an action; it can only recommend")
    if injection.detect(text):
        issues.append(
            "output_echoes_injection: the AI output contains instruction-like text from customer data"
        )
    return issues
