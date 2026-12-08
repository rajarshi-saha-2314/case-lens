"""Tool-calling investigation loop: alert -> evidence (tools) -> validated, citation-checked case file.

Flow per alert:
  1. Build a PII-masked briefing from the alert + rule hits.
  2. Up to `max_steps` model turns where the model may call tools (scoped to this account).
  3. One final JSON-mode turn (no tools) -> CaseFile, Pydantic-validated; one retry on invalid output.
  4. Guardrails: citation verification, output review, injection flags. A leak check runs before every call.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.agent import prompts
from app.agent.schemas import CaseFile
from app.agent.tools import TOOL_SCHEMAS, EvidenceStore, ToolContext, execute_tool
from app.core.config import get_settings
from app.db.models import Account, Alert, Transaction
from app.guardrails.citations import CitationReport, verify_citations
from app.guardrails.output import OutputValidationError, parse_case_file, review_output
from app.guardrails.pii import PIIMasker
from app.llm.base import LLMProvider

log = logging.getLogger("caselens.agent")


class PIILeakError(RuntimeError):
    """Raised (fail closed) if a registered raw identifier is about to be sent to the provider."""


class AgentOutputError(RuntimeError):
    pass


@dataclass
class Investigation:
    alert: Alert
    case_file: CaseFile
    citation_report: CitationReport
    evidence: EvidenceStore
    masker: PIIMasker
    flags: dict[str, Any]
    run_info: dict[str, Any] = field(default_factory=dict)


async def load_alert(session: AsyncSession, alert_id: int) -> Alert:
    alert = (
        await session.execute(
            select(Alert).where(Alert.id == alert_id).options(selectinload(Alert.rule_hits))
        )
    ).scalar_one_or_none()
    if alert is None:
        raise LookupError(f"alert {alert_id} not found")
    return alert


TOOL_TURN_MAX_TOKENS = 1024
FINAL_MAX_TOKENS = 3000
TRUNCATION_NOTE = " …[truncated to fit the context budget]"


def estimate_tokens(messages: list[dict[str, Any]]) -> int:
    """Cheap, conservative estimate (JSON-heavy text averages ~3.2 chars per token)."""
    return int(len(json.dumps(messages, default=str)) / 3.2)


def fit_context_budget(messages: list[dict[str, Any]], budget: int) -> int:
    """Shrink the largest tool results (oldest first on ties) until the request fits. Returns # truncations.

    Free-tier providers cap tokens per minute (Groq: 8k for gpt-oss-120b), so a request must never exceed the
    budget; the evidence store still holds the full records for citation checks and the analyst.
    """
    truncations = 0
    while estimate_tokens(messages) > budget:
        tools = [m for m in messages if m["role"] == "tool" and len(m["content"]) > 400]
        if not tools:
            break
        biggest = max(tools, key=lambda m: len(m["content"]))
        keep = int(len(biggest["content"]) * 0.6)
        biggest["content"] = biggest["content"][:keep].removesuffix(TRUNCATION_NOTE) + TRUNCATION_NOTE
        truncations += 1
    return truncations


def _hash(payloads: list[Any]) -> str:
    return hashlib.sha256(json.dumps(payloads, sort_keys=True, default=str).encode()).hexdigest()


async def run_investigation(
    session: AsyncSession, alert_id: int, provider: LLMProvider, max_steps: int | None = None
) -> Investigation:
    max_steps = max_steps or get_settings().agent_max_steps
    started = time.perf_counter()
    alert = await load_alert(session, alert_id)
    account = (
        await session.execute(
            select(Account).where(Account.id == alert.account_id).options(selectinload(Account.customer))
        )
    ).scalar_one()
    customer = account.customer

    masker = PIIMasker()
    masker.register(customer.full_name, "CUSTOMER")
    masker.register(account.account_number, "ACCT")
    masker.register(customer.phone, "PHONE")
    masker.register(customer.email, "EMAIL")
    # Register every counterparty up front: rule-hit descriptions in the briefing can name them before any
    # tool has returned them.
    parties = (
        await session.execute(
            select(Transaction.counterparty_name, Transaction.counterparty_account)
            .where(Transaction.account_id == account.id)
            .distinct()
            .order_by(Transaction.counterparty_name, Transaction.counterparty_account)
        )
    ).all()
    for name, number in parties:
        masker.register(name, "PARTY")
        masker.register(number, "ACCT")
    flagged = sorted({tid for h in alert.rule_hits for tid in (h.txn_ids or [])})
    ctx = ToolContext(
        session=session, account=account, customer=customer, flagged_txn_ids=flagged, masker=masker
    )

    brief = masker.mask_obj(
        {
            "alert_id": alert.id,
            "account_ref": account.account_number,
            "account_evidence_id": f"ACCOUNT-{account.id}",
            "risk_score": alert.risk_score,
            "priority": alert.priority,
            "rule_score": alert.rule_score,
            "anomaly_score": alert.anomaly_score,
            "rule_hits": [
                {"rule_id": h.rule_id, "severity": h.severity, "description": h.description}
                for h in alert.rule_hits
            ],
        }
    )
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": prompts.SYSTEM_PROMPT},
        {"role": "user", "content": prompts.briefing(brief)},
    ]
    sent: list[Any] = []
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "llm_calls": 0, "truncations": 0}
    budget = get_settings().agent_max_context_tokens
    model_name = provider.model

    async def call(**kwargs):
        nonlocal model_name
        usage["truncations"] += fit_context_budget(messages, budget)
        if leaks := masker.find_leaks(messages):
            raise PIILeakError(f"refusing to send {len(leaks)} unmasked identifier(s) to {provider.name}")
        sent.append(json.loads(json.dumps(messages, default=str)))
        resp = await provider.chat(messages, **kwargs)
        usage["prompt_tokens"] += resp.prompt_tokens
        usage["completion_tokens"] += resp.completion_tokens
        usage["llm_calls"] += 1
        model_name = resp.model or model_name
        return resp

    # ---- tool-calling loop -------------------------------------------------------------------
    steps = 0
    for steps in range(1, max_steps + 1):  # noqa: B007
        resp = await call(tools=TOOL_SCHEMAS, max_tokens=TOOL_TURN_MAX_TOKENS)
        if not resp.tool_calls:
            if resp.content:
                messages.append({"role": "assistant", "content": resp.content})
            break
        messages.append(
            {
                "role": "assistant",
                "content": resp.content or "",
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                    }
                    for tc in resp.tool_calls
                ],
            }
        )
        for tc in resp.tool_calls:
            result = await execute_tool(ctx, tc.name, tc.arguments)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result, default=str, separators=(",", ":")),
                }
            )

    # ---- final structured answer (one retry on invalid output) -----------------------------
    messages.append({"role": "user", "content": prompts.FINAL_INSTRUCTION})
    retry_used = False
    resp = await call(response_format={"type": "json_object"}, max_tokens=FINAL_MAX_TOKENS)
    try:
        case_file = parse_case_file(resp.content)
    except OutputValidationError as first_error:
        retry_used = True
        messages.append({"role": "assistant", "content": resp.content or ""})
        messages.append(
            {"role": "user", "content": prompts.RETRY_INSTRUCTION.format(error=str(first_error)[:800])}
        )
        resp = await call(response_format={"type": "json_object"}, max_tokens=FINAL_MAX_TOKENS)
        try:
            case_file = parse_case_file(resp.content)
        except OutputValidationError as exc:
            raise AgentOutputError(f"model output invalid after retry: {exc}") from exc

    # ---- guardrails --------------------------------------------------------------------------
    report = verify_citations(case_file, ctx.evidence.ids)
    issues = review_output(case_file)
    if ctx.injections and alert.priority == "HIGH" and case_file.recommended_action == "DISMISS":
        issues.append(
            "recommendation_conflicts_with_risk: DISMISS recommended on a HIGH-risk alert whose data "
            "contains prompt-injection attempts. Possible manipulation; review carefully"
        )
    flags = {
        "prompt_injection": [
            {"source": f.source, "patterns": f.patterns, "excerpt": f.excerpt} for f in ctx.injections
        ],
        "unverified_findings": len(report.unverified),
        "unverified_str_citations": report.str_unverified,
        "citation_verified_ratio": round(report.verified_ratio, 3),
        "output_issues": issues,
        "no_tools_called": not ctx.calls,
    }
    run_info = {
        "provider": provider.name,
        "model": model_name,
        "prompt_version": prompts.PROMPT_VERSION,
        "steps": steps,
        "tools_called": ctx.calls,
        "retry_used": retry_used,
        "masked_input_sha256": _hash(sent),
        "duration_ms": int((time.perf_counter() - started) * 1000),
        **usage,
    }
    log.info(
        "Investigated alert %s: %s",
        alert.id,
        {k: run_info[k] for k in ("provider", "model", "steps", "llm_calls")},
    )
    return Investigation(alert, case_file, report, ctx.evidence, masker, flags, run_info)
