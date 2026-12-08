# Decisions log

One line per non-obvious autonomous decision: **decision**, then the reason.

## Phase 0: Setup
- **Reused the existing public repo `rajarshi-saha-2314/case-lens`** instead of creating `caselens`: it was already cloned with `origin` set and is public.
- **uv `link-mode = "copy"`**: the project is in OneDrive, which rejects uv's hardlinks (os error 396).
- **Frontend lint (oxlint) runs only in CI**: Windows Application Control blocks oxlint's native binary on the dev machine. `tsc` typecheck + `vite build` run locally.
- **Tailwind v4 via `@tailwindcss/vite`**: zero-config, no PostCSS file needed.
- **Backend Docker build context = repo root** so the image can include `data/` (policies, watchlist).
- **Integration tests use the docker-compose Postgres locally and a `pgvector/pgvector:pg16` service container in CI** instead of testcontainers: simpler, and no Docker-in-Docker in CI.
- **All routes under `/api`**, so the Vite dev proxy and the Vercel rewrite share one prefix.
- **`DATABASE_URL` normaliser**: accepts Neon's `postgresql://…?sslmode=require` and converts it to `postgresql+asyncpg://…?ssl=require`.
- **Backend dev/test runs in a Linux container** (`docker compose --profile dev run --rm dev …`): Windows Smart App Control on the dev machine blocks the venv launcher and some native wheels (e.g. pandas' `.pyd`). The container also matches CI and production.

## Phase 1: Data layer + synthetic data
- **Ground-truth labels live on `accounts` (`gt_is_suspicious`, `gt_pattern`)**: AML alerts are account-level. Detection code never reads these columns; only evals do.
- **Structuring threshold = INR 50,000 cash**: in India, PAN must be quoted for cash deposits at or above ₹50k, the classic reason to deposit just under it.
- **Deterministic ids** (customers, accounts and transactions numbered 1..N by the generator), so `TXN-<id>` citations are stable across reseeds.
- **Noisy-normal accounts** (15 cash businesses, 10 traders, 8 property buyers, 3 watchlist namesakes) trip rules but are labelled normal, giving rules-only ranking realistic false positives.
- **Audit log append-only is enforced by a Postgres trigger** (UPDATE/DELETE/TRUNCATE raise), not only by the API having no endpoints. The seed command reloads every table except `audit_log`.
- **Integration tests use a separate `<db>_test` database**, recreated with Alembic at session start.
- **Ruff E501 ignored**: `ruff format` owns line length.

## Phase 2: Rules engine
- **Five rules in four modules**: `STRUCTURING`, `RAPID_MOVEMENT` + `FAN_IN` (both velocity, in `velocity.py`), `WATCHLIST`, `LARGE_VALUE`. Fan-in covers the "unusual transaction count" check by counting distinct payers inside a window, which targets smurfing.
- **Combined rule score = noisy-OR of weighted severities** (`1 - Π(1 - w·s)`): bounded to 0..1, more independent evidence scores higher, and one strong rule can't be outweighed by many weak ones.
- **Watchlist matching uses rapidfuzz `token_sort_ratio` ≥ 88** on the customer name and every distinct counterparty, aliases included. It catches typos and word order; namesakes become (realistic) false positives.
- **Large-value severity is capped at 0.8**: size alone is weak evidence.
- **Rules operate on pandas frames per account (`AccountContext`)**, so the same code runs in the DB pipeline and the offline eval.

## Phase 3: Anomaly scoring, risk ranking, evaluation
- **Isolation Forest on 10 per-account behavioural features** (pass-through, near-threshold cash, fan-in payers, round-trip ratio, night activity, round amounts, wire share, retention, cash share, active days). Unsupervised, so it needs no labels, which matters because confirmed laundering labels are rare and late in real banks.
- **Honest tuning protocol**: the first feature set gave precision@20 0.75 → 0.75 (+0%) on seed 42. After error analysis I added `round_trip_ratio` (no feature described money coming back) and dropped pure size/volume and "one big event" features (they flagged legitimate traders and property buyers, and size is already covered by `LARGE_VALUE`). These choices and `alert_threshold=50` were made on seeds 7/123/2024/99 only; seed 42 (the demo dataset) is the held-out headline. Risk weights stayed at the a-priori 0.5/0.5.
- **Headline K = 20**, matching the pipeline's pre-generated top-20 case files (one analyst's queue).
- **Anomaly score normalised by min-max of training raw scores** (clipped 0..1). Rank normalisation was tested and was slightly worse on tuning seeds.
- **Reported caveat**: anomaly-only precision@20 on seed 42 (0.90) is slightly above the hybrid (0.85). The hybrid is best on the 5-seed mean (0.86 vs 0.83) and the most stable (worst seed 0.80 vs 0.70), and it keeps explainable rule reasons on every alert.
- **Model artefact committed** (`app/detection/anomaly/artifacts/isolation_forest.joblib`, trained on seed 42 via `python -m app.detection.train`). A test checks that its feature list matches the code.
- **Re-running detection replaces the alert queue** (alerts, cases and decisions truncated); the audit log keeps the history.

## Phase 4: RAG
- **9 original policy notes, 30 sections; one chunk per `## [POL-XXX-NN]` section**: sections are short (30–220 words), so a citation points at one precise idea and chunk ids are human-readable and stable.
- **Embedded text = doc title + section title + body**: titles carry much of the meaning in short sections.
- **fastembed `passage_embed` / `query_embed`** (ONNX, no torch), with the model cached at build time. Exact cosine search (no HNSW index) because 30 rows don't need an ANN index.
- **RAG test criterion**: the expected policy is in the top 3 for every query (the agent retrieves the top 4), and top-1 accuracy is at least 80%. Measured: 6/7 top-1, 7/7 top-3.

## Phase 5: LLM providers + agent
- **Groq model `openai/gpt-oss-120b`** (overridable via `GROQ_MODEL`): listed as a Groq *production* model with tool use and JSON mode on Groq's models and tool-use docs (checked 2026-12-08). `llama-3.3-70b-versatile` is the fallback if needed.
- **Tool loop with tools, then one final JSON-mode call without tools**: Groq's docs don't say whether `tools` and `response_format` can be combined, and splitting them works on any OpenAI-compatible API.
- **Shared `OpenAICompatibleProvider`** for Groq and Azure (both use the `openai` SDK; Azure's `model` is the deployment name). SDK retries are disabled so 429 backoff (exponential + jitter, honours `Retry-After`) is explicit, logged and unit-tested.
- **Tools are bound to the alert's own account** (least privilege): the model cannot query arbitrary accounts.
- **Fail-closed PII check before every provider call**: if any registered raw identifier is in the outgoing messages, the call is refused (`PIILeakError`). This check caught a real gap during development (counterparty names inside rule-hit descriptions), fixed by registering all of the account's counterparties up front.
- **All counterparty names are masked**, merchants and businesses included: simpler and safer than deciding which names are personal data. Phone/email are kept out of the profile sent to the model entirely.
- **Unverified citations are flagged, not deleted**: the finding is shown to the analyst marked "unverified", which is more transparent than silently dropping it.
- **The case file is stored masked + `pii_map`**; unmasking happens only when serving an authorised user. Evidence rows store the original records (internal data shown to analysts).
- **Fake provider = a deterministic, well-behaved tool-calling "model"** with switches that simulate bad behaviour (hallucinated citations, obeying injections, invalid JSON) so each guardrail has a test.
- **Injection memos placed on each target account's largest credit**: the transaction most likely to be flagged and seen by the agent. Memos feed neither rules nor features, so detection metrics are unchanged.
- **Context budget for Groq's free tier** (`AGENT_MAX_CONTEXT_TOKENS=4500`): the first live run failed with HTTP 413 because a single request (8,071 tokens) exceeded the 8,000 tokens/minute cap for `openai/gpt-oss-120b`. Fixes: compact tool JSON, tighter tool limits (≤20 transactions, ≤10 counterparties, 500-char policy excerpts), `max_tokens` per turn, and truncation of the largest tool results if a request would exceed the budget. The evidence store keeps full records, so citation checks are unaffected. The live run then passed (7 calls, 14.4k prompt tokens, 87 s, 100% citations verified).

## Phase 6: Guardrails, human-in-the-loop, audit
- **Role enforced in the service layer, not only in the route**: a viewer's attempt to decide is rejected *and audited* (`DECISION_DENIED`). The API returns 403.
- **Decisions are final** (ESCALATED / DISMISSED / STR_FILED are terminal), and a decided case cannot be re-investigated. That keeps the record of what the analyst saw intact.
- **The decision row snapshots the AI recommendation and `agreed_with_ai`**, so analyst–AI agreement can be measured and human overrides are explicit.
- **First analyst view moves OPEN → IN_REVIEW**; viewer views are audited but don't change state.
- **Minimum reason length = 10 characters**: forces a real justification without being bureaucratic.

## Phase 7: API + pipeline
- **JWT bearer auth (HS256, PyJWT) + bcrypt**: stateless, so it suits Render, with no session store.
- **Re-run rate limit is DB-backed** (counts the user's `INVESTIGATION_REQUESTED` audit entries in the last hour) instead of in-memory: it survives restarts and multiple instances, and the request is audited anyway. `RERUN_ENABLED=false` returns 503.
- **The attempt is committed before the LLM call**, so failed or slow runs still count against the limit (cost control).
- **Case API unmasks AI output for the viewer but never returns `pii_map`**.
- **`/api/health` has no DB call** (Render health check, fast cold start); `/api/health/ready` checks the DB.
- **Pipeline loads the committed Isolation Forest artefact** (retrains if its feature list doesn't match the code, or with `--retrain`), investigates the top-N alerts sequentially, and continues past individual failures (audited as `AGENT_RUN_FAILED`).
- **429 retries raised to 6**: on Groq's free tier, a 7-call investigation exceeds 8k tokens/minute, so the backoff (honouring `Retry-After`) paces it.

## Phase 8: React analyst console
- **No UI kit; Tailwind only**, with a few shared primitives (`components/ui.tsx`). Small bundle (112 kB gzip) and nothing to learn.
- **Cold-start handling in the axios interceptor**: network errors or 502/503/504 *without* our API's JSON `detail` are retried every 5 s (up to 15 times) while a global "Backend waking up…" banner shows. Our own 503s (e.g. re-runs disabled) are not retried.
- **Citation chips are green ✓ if the id is in the case's evidence set, red ✗ otherwise**, and clicking one opens the evidence panel (transaction, policy section or account profile). Icon + colour, never colour alone.
- **The decision form shows the AI recommendation as context but starts with nothing selected**, so the analyst must actively choose (reduces automation bias).
- **Metrics page**: one hero figure (the measured Z%), stat tiles, a single-series bar for precision@K with direct labels, and full tables (dataviz method: one colour, no legend for one series, table view present).
- **The JWT lives in localStorage**: acceptable for a demo with no third-party scripts; a production bank app would use httpOnly cookies + CSRF protection (noted in responsible-ai.md).
- **Verified via curl through the Vite proxy** (health, SPA fallback, login, metrics, viewer 403). No browser automation was available in this environment, so screenshots are a README placeholder.

## Phase 10 prep (done early)
- **Image size ~2 GB, idle RSS ~106 MB, peak ~359 MB** with the ONNX embedder loaded: fits Render's 512 MB free tier with one uvicorn worker.
- **fastembed model baked into the image** at `/opt/fastembed_cache` with `HF_HUB_OFFLINE=1`. Found and fixed a bug where `.env`'s dev `FASTEMBED_CACHE_PATH` overrode the baked path under compose. Files are copied with `--chown=appuser` so the non-root user can read the cache.

## Phase 9: Evals, docs, demo
- **14 of 20 case files generated on Groq.** The free tier's daily token quota ran out after 14 (~12k prompt + 2.7k completion tokens per case, ~6.4 LLM calls). Rather than wait hours, the remaining alerts are left for live, rate-limited investigation from the console. The citation eval reports on the 14 real cases.
- **Long `Retry-After` fails fast** (`max_wait`, default 120 s): an interactive re-run must not hang for 16 minutes on a daily quota. The batch pipeline raises it (`--max-wait 1200`).
- **Committed case bundle** (`data/demo_cases/cases.json`, synthetic data only): the dataset is deterministic, so case files generated once can be imported into Neon or the local demo without spending tokens again. Import is guarded by a dataset fingerprint (transaction count + max id), skips alerts that already have a case, and writes an `AGENT_RUN` audit entry marked `imported_from`, keeping the original run metadata.
- **Demo profile defaults to `PIPELINE_TOP_N=0`**, so only the real Groq-written cases appear, not fake-provider drafts mixed in.
- **One image built once (`caselens-api:local`), reused by the `pipeline` service**: avoids two parallel builds of the same Dockerfile.
- **OneDrive caveat (dev machine only)**: OneDrive marks files as reparse points, and Docker's build context transfer then fails with `invalid file request`. The demo was verified from a copy of the repo outside OneDrive. Recommendation: keep the repo outside OneDrive (this also avoids the uv hardlink issue).

## Phase 10: Deployment
- **Seed uses Postgres `COPY`** (asyncpg `copy_records_to_table` on the session's connection, same transaction): row-wise inserts to Neon over the internet took more than 10 minutes without finishing; COPY loads 51k rows in seconds.
- **Neon data loaded from the dev machine** with the committed case bundle (no LLM tokens), over the *direct* (non-pooled) endpoint. The dev network's DNS refused `*.neon.tech` lookups, so the container ran with `--dns 1.1.1.1`.
- **Vercel has no env vars**: the console calls relative `/api`, and `vercel.json` rewrites it to Render on the server side, so the browser never makes a cross-origin call.
- **`JWT_SECRET` is validated at startup** (at least 16 characters): the first deploy had no secret set, so logins failed with 500 (PyJWT rejects an empty HMAC key) while health checks passed. Now a missing secret fails the deploy instead.
- **Live end-to-end check passed** on 2026-12-08 against https://case-lens-01.vercel.app: health and DB, analyst and viewer login, ranked queue (45 alerts, 14 AI cases), unmasked cited case view, injection flag, viewer 403, analyst decision, audit trail, metrics.
