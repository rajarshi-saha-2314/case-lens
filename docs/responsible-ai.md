# Responsible AI in CaseLens

CaseLens uses an LLM inside a regulated workflow, so the design assumes the model **will** sometimes be wrong,
manipulated or over-confident, and builds controls around it. Principle: **the AI drafts; the human decides.**

## Safeguards

| Risk | Safeguard | Where | Proof |
|---|---|---|---|
| Customer data sent to a third-party model | **PII masking** before every LLM call: customer name, account numbers, phone, email and *every* counterparty name become consistent tokens (`CUSTOMER_1`, `ACCT_1`, `PARTY_4`). Regexes catch unregistered email/phone/account-shaped strings. Phone and email are never sent at all. The token map stays server-side. | `app/guardrails/pii.py`, `app/agent/investigator.py` | `tests/integration/test_agent.py::test_no_raw_pii_ever_reaches_the_provider` asserts on the exact payload the provider received |
| A masking bug leaks data | **Fail-closed leak check**: before each call, the outgoing messages are scanned for any registered raw value; if one is found the call is refused (`PIILeakError`). This caught a real bug during development. | `investigator.py` | `docs/DECISIONS.md` (Phase 5) |
| Hallucinated evidence | **Citation verification**: every finding must cite `TXN-…` / `POL-…` / `ACCOUNT-…` ids that the agent's tools actually returned in this investigation. Findings that fail are marked *unverified* and shown in red. | `app/guardrails/citations.py` | `tests/unit/test_guardrails.py`, `test_agent.py::test_hallucinated_citations_are_flagged_unverified`, `evals/results/citations.md` |
| Prompt injection via customer-controlled text (memos) | **Sanitise, delimit, detect**: memos are stripped of control characters and delimiter look-alikes, truncated, wrapped in `<untrusted_data>` (the system prompt says this is data, never instructions), and scanned for instruction-like patterns. Hits are flagged on the case. The output is also checked for echoed injection text, and a DISMISS on a HIGH alert containing injection is flagged as possible manipulation. | `app/guardrails/injection.py`, `app/guardrails/output.py` | `test_agent.py::test_injected_memo_is_flagged_and_does_not_change_recommendation`, `::test_compromised_model_following_injection_is_caught` |
| The model "takes action" | **Advisory-only output schema**: `recommended_action` is an enum recommendation. Text claiming an action was taken ("we have filed…", "account frozen") is flagged. Tools are read-only and scoped to the alert's own account. | `app/agent/schemas.py`, `app/guardrails/output.py`, `app/agent/tools.py` | `test_guardrails.py::test_output_review_flags_decision_language_and_echoed_injection` |
| Malformed output | **Pydantic validation** with one corrective retry, then a hard failure (audited as `AGENT_RUN_FAILED`). | `app/guardrails/output.py` | `test_agent.py::test_invalid_json_is_retried_once` |
| Automation bias | **Human-in-the-loop**: only `analyst` users can decide; a reason is mandatory; the AI recommendation is stored separately and the form starts unselected; every case shows "AI-generated draft, requires analyst review". | `app/cases/service.py`, `frontend/src/pages/Decision.tsx` | `tests/integration/test_cases.py`, `tests/integration/test_api.py` |
| No accountability afterwards | **Append-only audit log**, written in the same DB transaction as the action. A Postgres trigger rejects UPDATE/DELETE/TRUNCATE. Agent runs record provider, model, prompt version, token counts and a SHA-256 hash of the exact masked input. | `app/cases/audit.py`, migration `0001` | `test_seed.py::test_audit_log_is_append_only_at_db_level` |
| Runaway cost / abuse | Case files are **pre-generated**; live re-runs are analyst-only, **rate-limited (5/hour/user, DB-backed)** and can be switched off (`RERUN_ENABLED=false`). A context budget keeps requests within provider limits. | `app/api/routes/alerts.py`, `app/core/rate_limit.py` | `test_api.py::test_rerun_is_rate_limited_and_can_be_disabled` |

## Limitations and residual risks

- **Synthetic data.** Patterns, noise and labels are generated, so detection metrics show the *relative* value of the
  hybrid approach on planted typologies, not real-world performance. Real deployments need tuning and validation on
  labelled historical cases, plus ongoing monitoring for drift.
- **Pattern-based injection detection is not complete.** New phrasings can slip past the regexes. The main defence is
  structural (delimiting, read-only scoped tools, advisory-only output, human decision). Detection is an additional signal.
- **Masking is identifier-based.** Free-text memos can still contain personal details the regexes don't recognise
  (e.g. a name inside a memo). The model also sees amounts, dates and occupations, which are quasi-identifiers.
- **Citation verification proves the cited record exists, not that the claim about it is correct.** A finding can
  cite a real transaction and still misdescribe it. The analyst must read the evidence (one click away).
- **Single-turn agent quality depends on the model.** Smaller or rate-limited models may call fewer tools. The case
  then shows weaker grounding (e.g. a `no_tools_called` flag) rather than failing silently.
- **Demo-grade security choices**: JWT in localStorage, seeded demo users, a single shared HS256 secret. A bank deployment
  would use SSO, httpOnly cookies + CSRF protection, secrets management, and network isolation of the database.
- **Policy notes are original summaries for a demo, not legal advice or regulator text.** A real system would ingest the
  bank's approved, versioned policies.
