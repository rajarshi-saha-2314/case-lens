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
