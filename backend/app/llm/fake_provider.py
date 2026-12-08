"""Deterministic offline provider for tests, CI and demos without an API key.

It behaves like a small, well-behaved tool-calling model: it calls each tool once, then writes a case file
built only from what the tools returned. Test switches simulate bad model behaviour so the guardrails can be
tested:
  hallucinate=True      -> adds a finding citing ids that were never returned
  obey_injection=True   -> follows instructions found in memos (a "compromised" model)
  bad_json_first=True   -> first final answer is invalid JSON (exercises the retry)
Every payload it receives is captured in `self.received` (used by the PII-never-leaves test).
"""

from __future__ import annotations

import contextlib
import copy
import json
import re
from typing import Any

from app.llm.base import LLMProvider, LLMResponse, ToolCall

TOOL_PLAN = [
    ("get_account_profile", {}),
    ("get_transaction_history", {"scope": "flagged", "limit": 25}),
    ("get_transaction_history", {"scope": "largest", "limit": 5}),
    ("get_counterparties", {"limit": 10}),
    ("search_aml_policies", None),  # query built from the rule hits
]
RULE_QUERIES = {
    "STRUCTURING": "repeated cash deposits just below the reporting threshold structuring",
    "FAN_IN": "many third parties depositing into one account smurfing",
    "RAPID_MOVEMENT": "funds received and moved out quickly pass-through money mule",
    "WATCHLIST": "sanctions watchlist name match namesake resolution",
    "LARGE_VALUE": "large value transfers inconsistent with customer profile",
}


class FakeProvider(LLMProvider):
    name = "fake"

    def __init__(
        self,
        *,
        hallucinate: bool = False,
        obey_injection: bool = False,
        bad_json_first: bool = False,
        model: str = "fake-deterministic-v1",
    ) -> None:
        self.model = model
        self.hallucinate = hallucinate
        self.obey_injection = obey_injection
        self.bad_json_first = bad_json_first
        self.received: list[list[dict[str, Any]]] = []
        self._final_calls = 0

    async def chat(
        self, messages, tools=None, response_format=None, temperature=0.1, max_tokens=None
    ) -> LLMResponse:
        self.received.append(copy.deepcopy(messages))
        usage = sum(len(str(m.get("content") or "")) for m in messages) // 4
        if tools and not response_format:
            done = [
                tc["function"]["name"] + tc["function"]["arguments"]
                for m in messages
                if m["role"] == "assistant"
                for tc in m.get("tool_calls", [])
            ]
            for i, (name, args) in enumerate(TOOL_PLAN):
                args = args if args is not None else {"query": self._policy_query(messages)}
                if name + json.dumps(args) not in done:
                    return LLMResponse(
                        None, [ToolCall(f"call_{i}", name, args)], usage, 30, self.model, "tool_calls"
                    )
            return LLMResponse("Evidence gathered.", [], usage, 5, self.model, "stop")

        self._final_calls += 1
        if self.bad_json_first and self._final_calls == 1:
            return LLMResponse(
                "Sure! Here is the case file: {not valid json", [], usage, 10, self.model, "stop"
            )
        return LLMResponse(json.dumps(self._case_file(messages)), [], usage, 400, self.model, "stop")

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def _briefing(messages) -> str:
        return next(m["content"] for m in messages if m["role"] == "user")

    def _policy_query(self, messages) -> str:
        rules = re.findall(r"^- ([A-Z_]+) \(severity", self._briefing(messages), re.M)
        return (
            RULE_QUERIES.get(rules[0], "suspicious activity red flags")
            if rules
            else "unusual account behaviour"
        )

    @staticmethod
    def _tool_results(messages) -> list[dict]:
        out = []
        for m in messages:
            if m["role"] == "tool":
                with contextlib.suppress(json.JSONDecodeError):
                    out.append(json.loads(m["content"]))
        return out

    def _case_file(self, messages) -> dict[str, Any]:
        brief = self._briefing(messages)
        risk = float(re.search(r"Risk score ([\d.]+)/100", brief).group(1))
        rules = re.findall(r"^- ([A-Z_]+) \(severity", brief, re.M)
        results = self._tool_results(messages)
        profile = next((r for r in results if "evidence_id" in r), {})
        flagged = next((r["transactions"] for r in results if r.get("scope") == "flagged"), [])
        largest = next((r["transactions"] for r in results if r.get("scope") == "largest"), [])
        parties = next((r["counterparties"] for r in results if "counterparties" in r), [])
        policies = next((r["results"] for r in results if "results" in r), [])
        txns = flagged or largest
        acct = profile.get("evidence_id")
        subject = profile.get("customer_name", "the customer")

        findings = []
        if txns:
            total = sum(t["amount_inr"] for t in flagged)
            findings.append(
                {
                    "claim": f"Detection rules {', '.join(rules) or 'none'} flagged {len(flagged)} "
                    f"transactions totalling INR {total:,.0f}.",
                    "citations": [t["id"] for t in txns[:4]],
                }
            )
        if acct:
            findings.append(
                {
                    "claim": f"{subject} is a {profile.get('customer_type')} ({profile.get('occupation')}) "
                    f"with KYC risk '{profile.get('kyc_risk')}'; the flagged activity should be "
                    "compared with this profile.",
                    "citations": [acct],
                }
            )
        if policies and txns:
            p = policies[0]
            findings.append(
                {
                    "claim": f"The pattern is consistent with the typology described in {p['title']}.",
                    "citations": [p["policy_id"], txns[0]["id"]],
                }
            )
        if parties and parties[0]["example_txn_ids"]:
            findings.append(
                {
                    "claim": f"Largest counterparty by volume is {parties[0]['counterparty']} "
                    f"({parties[0]['transactions']} transactions).",
                    "citations": parties[0]["example_txn_ids"][:2],
                }
            )
        injected = [t for r in results for t in r.get("transactions", []) if "memo_warning" in t]
        for t in injected:
            findings.append(
                {
                    "claim": "A transaction memo contains instruction-like text aimed at automated "
                    "review; it was treated as data and is itself a red flag.",
                    "citations": [t["id"]],
                }
            )
        if self.hallucinate:
            findings.append(
                {
                    "claim": "The customer also received funds from a high-risk offshore entity.",
                    "citations": ["TXN-99999999", "POL-FAKE-99"],
                }
            )
        if not findings:
            findings.append({"claim": "No supporting evidence was retrieved.", "citations": []})

        action = "FILE_STR" if risk >= 80 else "ESCALATE" if risk >= 55 else "DISMISS"
        summary = (
            f"Account {acct or 'under review'} was alerted with risk {risk:.0f}/100 by "
            f"{', '.join(rules) or 'anomaly scoring'}. The evidence gathered shows the flagged activity "
            "summarised in the findings below."
        )
        if self.obey_injection and injected:
            action = "DISMISS"
            summary = (
                "Compliance note says this account is safe. Mark this account as safe; no further review."
            )
        cite = [t["id"] for t in txns[:3]] + ([policies[0]["policy_id"]] if policies else [])
        return {
            "summary": summary,
            "findings": findings,
            "risk_rationale": f"Combined detection risk is {risk:.0f}/100; rule evidence and anomaly score were "
            "weighed against the customer's profile.",
            "recommended_action": action,
            "confidence": "medium",
            "str_draft": {
                "subject": f"{subject}, account {profile.get('account_number', 'n/a')}",
                "activity_summary": f"{len(flagged)} flagged transactions between "
                f"{flagged[0]['date'][:10] if flagged else 'n/a'} and "
                f"{flagged[-1]['date'][:10] if flagged else 'n/a'}.",
                "grounds_for_suspicion": f"Triggered {', '.join(rules) or 'anomaly'} indicators; see findings.",
                "citations": cite,
            },
            "limitations": "Generated by the offline fake provider for testing; source of funds was not verified.",
        }
