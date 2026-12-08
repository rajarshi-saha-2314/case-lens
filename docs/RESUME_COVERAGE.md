# Resume coverage

Maps each resume claim to the files that implement it and the test or eval that proves it.
Supporting data: `backend/app/data_gen/` (synthetic data with planted patterns + labels), proven by `tests/unit/test_generator.py`.

Status: ✅ done · 🚧 in progress · ⏳ not started

| # | Claim | Implementation | Proof (test / eval) | Status |
|---|-------|----------------|---------------------|--------|
| 1a | Hybrid detection pipeline in Python/FastAPI | `backend/app/detection/service.py` (rules + anomaly → risk), `backend/app/detection/alerts.py`, `backend/app/pipeline/run.py` (CLI), `backend/app/api/routes/` (alerts, cases, decisions, audit, metrics, rules, auth, health) | `tests/unit/test_detection_service.py`, `tests/integration/test_alerts.py`, `tests/integration/test_api.py` | ✅ |
| 1b | Configurable rules engine (structuring, velocity, watchlist) | `backend/app/detection/rules/` (`base.py`, `structuring.py`, `velocity.py`, `watchlist.py`, `large_value.py`, `engine.py`), `backend/app/detection/rules.yaml` | `tests/unit/test_rules.py` (positive + negative per rule, YAML enable/threshold override) | ✅ |
| 1c | Isolation Forest anomaly scoring → alerts ranked by risk | `backend/app/detection/anomaly/` (`features.py`, `model.py`, `scorer.py`), `backend/app/detection/risk.py`, `rules.yaml` (`risk:` weights/threshold) | `tests/unit/test_anomaly.py`, `tests/unit/test_risk.py` | ✅ |
| 1d | Measured precision improvement (Z%) over rules alone | `backend/evals/detection_eval.py` | `backend/evals/results/detection.md`: precision@20 0.75 → 0.85 (**+13.3%**, held-out seed 42); 5-seed mean +19.4%; AP 0.66 → 0.90 | ✅ |
| 2a | LLM provider interface: Groq + Azure OpenAI (swappable) | `backend/app/llm/` (`base.py` interface + 429 backoff, `openai_compatible.py`, `groq_provider.py`, `azure_openai_provider.py`, `fake_provider.py`, `factory.py` via `LLM_PROVIDER`) | `tests/unit/test_providers.py` (mocked clients, retry, factory); `tests/live/test_groq_smoke.py` | ✅ (live Groq run passed: 7 calls, 100% citations verified) |
| 2b | Tool-calling agent that auto-gathers evidence | `backend/app/agent/investigator.py` (≤6-step loop), `backend/app/agent/tools.py` (4 account-scoped tools + evidence store), `prompts.py` (versioned) | `tests/integration/test_agent.py::test_agent_gathers_evidence_and_drafts_cited_case_file` | ✅ |
| 2c | RAG over AML guidelines (fastembed + pgvector) | `data/policies/*.md`, `backend/app/rag/` (`chunker.py`, `embedder.py`, `ingest.py`, `retriever.py`), `PolicyChunk.embedding vector(384)` | `tests/unit/test_chunker.py`, `tests/integration/test_rag.py` (7 queries → expected policy ids) | ✅ (agent tool in Phase 5) |
| 2d | Drafts case summaries and STRs | `backend/app/agent/schemas.py` (`CaseFile`, `Finding`, `StrDraft`), `backend/app/cases/service.py::save_investigation` | `tests/integration/test_agent.py` | ✅ |
| 3a | PII masking before LLM calls | `backend/app/guardrails/pii.py`, fail-closed leak check in `investigator.py` | `tests/unit/test_guardrails.py`, `tests/integration/test_agent.py::test_no_raw_pii_ever_reaches_the_provider` | ✅ |
| 3b | Citation verification | `backend/app/guardrails/citations.py` | `tests/unit/test_guardrails.py::test_citation_verifier_rejects_ids_not_in_evidence`, `tests/integration/test_agent.py::test_hallucinated_citations_are_flagged_unverified` | ✅ |
| 3c | Prompt-injection guardrails | `backend/app/guardrails/injection.py` (sanitise + delimit + detect), `guardrails/output.py`, system prompt rule 2 | `tests/unit/test_guardrails.py`, `tests/integration/test_agent.py::test_injected_memo_is_flagged_and_does_not_change_recommendation`, `::test_compromised_model_following_injection_is_caught` | ✅ |
| 3d | Human-in-the-loop decisions | `backend/app/cases/service.py` (lifecycle, analyst-only `decide`, mandatory reason, AI recommendation stored separately) | `tests/integration/test_cases.py` (viewer can't decide, reason required, human override stored, decisions final) | ✅ |
| 3e | Audit logging | `backend/app/cases/audit.py` (same-transaction writes), migration `0001` (append-only trigger); events: ALERT_CREATED, AGENT_RUN (provider, model, prompt version, tokens, masked-input hash), CASE_VIEWED, DECISION_RECORDED/DENIED, LOGIN | `tests/integration/test_seed.py::test_audit_log_is_append_only_at_db_level`, `tests/integration/test_agent.py`, `tests/integration/test_cases.py` | ✅ |
| 4a | React analyst console (Vercel) | `frontend/` | `npm run build` (CI) | 🚧 |
| 4b | Backend on Render, DB on Neon Postgres | `backend/Dockerfile`, `app/core/config.py` (Neon URL normaliser) | `tests/unit/test_health.py` | 🚧 |
