# Resume coverage

Maps each resume claim to the files that implement it and the test or eval that proves it.
Supporting data: `backend/app/data_gen/` (synthetic data with planted patterns + labels), proven by `tests/unit/test_generator.py`.

Status: ✅ done · 🚧 in progress · ⏳ not started

| # | Claim | Implementation | Proof (test / eval) | Status |
|---|-------|----------------|---------------------|--------|
| 1a | Hybrid detection pipeline in Python/FastAPI | `backend/app/detection/service.py` (rules + anomaly → risk), `backend/app/detection/alerts.py` (DB load + persist), `backend/app/main.py` | `tests/unit/test_detection_service.py`, `tests/integration/test_alerts.py` | 🚧 (API in Phase 7) |
| 1b | Configurable rules engine (structuring, velocity, watchlist) | `backend/app/detection/rules/` (`base.py`, `structuring.py`, `velocity.py`, `watchlist.py`, `large_value.py`, `engine.py`), `backend/app/detection/rules.yaml` | `tests/unit/test_rules.py` (positive + negative per rule, YAML enable/threshold override) | ✅ |
| 1c | Isolation Forest anomaly scoring → alerts ranked by risk | `backend/app/detection/anomaly/` (`features.py`, `model.py`, `scorer.py`), `backend/app/detection/risk.py`, `rules.yaml` (`risk:` weights/threshold) | `tests/unit/test_anomaly.py`, `tests/unit/test_risk.py` | ✅ |
| 1d | Measured precision improvement (Z%) over rules alone | `backend/evals/detection_eval.py` | `backend/evals/results/detection.md`: precision@20 0.75 → 0.85 (**+13.3%**, held-out seed 42); 5-seed mean +19.4%; AP 0.66 → 0.90 | ✅ |
| 2a | LLM provider interface: Groq + Azure OpenAI (swappable) | | | ⏳ |
| 2b | Tool-calling agent that auto-gathers evidence | | | ⏳ |
| 2c | RAG over AML guidelines (fastembed + pgvector) | `data/policies/*.md`, `backend/app/rag/` (`chunker.py`, `embedder.py`, `ingest.py`, `retriever.py`), `PolicyChunk.embedding vector(384)` | `tests/unit/test_chunker.py`, `tests/integration/test_rag.py` (7 queries → expected policy ids) | ✅ (agent tool in Phase 5) |
| 2d | Drafts case summaries and STRs | | | ⏳ |
| 3a | PII masking before LLM calls | | | ⏳ |
| 3b | Citation verification | | | ⏳ |
| 3c | Prompt-injection guardrails | | | ⏳ |
| 3d | Human-in-the-loop decisions | | | ⏳ |
| 3e | Audit logging | `backend/app/cases/audit.py`, migration `0001` (append-only trigger) | `tests/integration/test_seed.py::test_audit_log_is_append_only_at_db_level` | 🚧 |
| 4a | React analyst console (Vercel) | `frontend/` | `npm run build` (CI) | 🚧 |
| 4b | Backend on Render, DB on Neon Postgres | `backend/Dockerfile`, `app/core/config.py` (Neon URL normaliser) | `tests/unit/test_health.py` | 🚧 |
