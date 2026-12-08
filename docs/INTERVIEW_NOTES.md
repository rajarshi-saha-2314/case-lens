# Interview notes: CaseLens

Short answers to likely questions. Every number here comes from `backend/evals/results/`.

## The project in 30 seconds
Banks must flag suspicious transactions and file STRs with FIU-IND. Rule systems drown analysts in false positives,
and writing up each case is slow. CaseLens (1) ranks alerts with a **hybrid of configurable rules and an Isolation
Forest**, improving precision@20 by **+13.3%** over rules alone on a held-out dataset, and (2) runs an **LLM agent** that
gathers evidence with tools and RAG and drafts a **cited case file and STR**. The AI's output is **PII-masked,
citation-checked and injection-guarded**. A **human analyst decides**, and everything is **audited**.

---

### Detection

**1. Why combine rules with Isolation Forest instead of using one?**
Rules are explainable and encode regulatory typologies (structuring under ₹50k, rapid pass-through, watchlist hits),
but they fire on legitimate look-alikes such as a cash-heavy shop or a trader paying suppliers. The Isolation Forest scores how
unusual an account's *overall behaviour* is, so a rule hit on an otherwise-normal account gets down-ranked. Combined:
`risk = 100 × (0.5·rule_score + 0.5·anomaly_score)`. Every alert keeps its rule reasons, which analysts and auditors need.

**2. Why Isolation Forest specifically?**
It's unsupervised: banks rarely have reliable laundering labels (confirmed cases are few and arrive months later). It
handles mixed-scale features, is fast (600 accounts in seconds), and needs no distance metric. Its score has a simple
explanation: anomalies get isolated in fewer random splits.

**3. How did you measure the precision improvement?**
Synthetic data with ground-truth labels per account: 23 planted launderers among 600 accounts, plus 36 "noisy normal"
accounts built to trip rules. I ranked all accounts three ways (rules-only, anomaly-only, hybrid) and computed
precision@K and recall@K against the labels. Headline: **precision@20 0.75 → 0.85 (+13.3%)** on seed 42; mean over 5 seeds
0.72 → 0.86 (+19.4%); average precision 0.66 → 0.90. K=20 matches the pipeline's top-20 queue (one analyst's day).

**4. Isn't that overfitted to your own synthetic data?**
I guarded against it. My first feature set gave **+0%**, and I recorded that. I then changed features (added a round-trip
feature, dropped pure-volume features) and chose the alert threshold using **four other seeds only**; seed 42 was held
out for the headline. Weights stayed at an a-priori 0.5/0.5. Caveat I state openly: on seed 42, anomaly-only is
slightly better at precision@20 (0.90 vs 0.85). The hybrid wins on the multi-seed mean and is the most stable, and it keeps rule
explanations. And it's synthetic data, so the *comparison* is the result, not the absolute number.

**5. How is the rules engine configurable?**
`rules.yaml` enables/disables each rule and sets thresholds and weights; the engine maps keys to `Rule` classes via a
registry. All rules share one interface, `evaluate(AccountContext) -> list[RuleHit]`. Rule scores combine with a noisy-OR
(`1 − Π(1 − w·s)`), so more independent evidence raises the score but it stays within 0–1.

**6. How does the watchlist rule handle name variations?**
`rapidfuzz` `token_sort_ratio` ≥ 88 against names and aliases, for the customer and every counterparty. That catches
typos and word order ("Zorin Malakkar" → "Zorin Malakar"). It also produces namesake false positives, which is realistic,
and the anomaly score helps down-rank them when behaviour is normal.

### The agent

**7. How does the agent work?**
A bounded tool-calling loop (≤6 steps) with four read-only tools scoped to the alerted account: profile, transaction history,
counterparties, and `search_aml_policies` (RAG). Then a final JSON-mode call produces a Pydantic-validated `CaseFile`:
summary, findings with citations, risk rationale, *recommended* action and an STR draft. Invalid JSON gets one corrective
retry. On Groq, `openai/gpt-oss-120b` typically uses all four tools in ~7 LLM calls.

**8. How do you swap Groq for Azure OpenAI?**
The agent depends only on an `LLMProvider` interface (Strategy pattern). Groq and Azure share an OpenAI-compatible
implementation using the `openai` SDK (Groq via base URL; Azure via `AsyncAzureOpenAI` with deployment = model). A factory
picks one from `LLM_PROVIDER`. A deterministic fake provider runs the whole agent in CI with no key.

**9. How did you handle rate limits?**
Explicit exponential backoff with jitter on 429, honouring `Retry-After`. Groq's free tier allows 8k tokens/minute
on gpt-oss-120b, and my first live run failed with a 413 (one request was 8,071 tokens). I added a context budget: compact
tool JSON, tighter tool limits, `max_tokens` per turn, and truncation of the largest tool results. The full records stay
in the evidence store, so citation checks are unaffected.

**10. Why pgvector and not a dedicated vector DB?**
Thirty policy chunks don't need a separate system. Keeping vectors in the same Postgres means one thing to deploy,
back up and secure, plus SQL joins and transactions. Neon supports pgvector. With millions of chunks I'd add an HNSW index
first, and only then consider a separate store.

**11. Why fastembed / bge-small?**
ONNX runtime with no PyTorch, a 384-d model with strong retrieval quality for its size, and it's baked into the Docker image
so there are no downloads at runtime. Peak memory is about 360 MB, inside Render's 512 MB free tier.

**12. How did you evaluate the RAG?**
Seven typology queries must return the expected policy in the top 3 (7/7), and top-1 accuracy must be ≥80% (6/7).
Chunks are one policy section each, with stable ids like `POL-STRUCT-02`, so citations are precise and human-readable.

### Responsible AI

**13. How does PII masking work?**
Before the first LLM call I register the customer's name, account number, phone, email, and every counterparty name and
account. Each becomes a consistent token (`CUSTOMER_1`, `ACCT_1`, `PARTY_4`); regexes catch identifier-shaped strings that
weren't registered. Phone and email aren't sent at all. The map is stored server-side, and the API unmasks only when an
authenticated user views the case. A **fail-closed check** refuses any call whose payload still contains a raw value; it caught
a real bug where counterparty names in rule descriptions slipped through. A test asserts on the exact payload the provider received.

**14. How are citations verified?**
Every record a tool returns is added to an evidence set (`TXN-…`, `POL-…`, `ACCOUNT-…`). After generation, each finding's
citations must be a subset of that set; otherwise the finding is marked unverified (red in the UI) and counted on the case.
On the 14 Groq-generated cases, **54/54 findings (100%)** and 14/14 STR drafts had fully verified citations (`evals/results/citations.md`). Limitation: this proves the record
exists, not that the claim about it is right, which is why the analyst can open the evidence with one click.

**15. How do you handle prompt injection?**
Memos are customer-controlled, so they're treated as data: sanitised (control characters and delimiter look-alikes removed,
truncated), wrapped in `<untrusted_data>` tags the system prompt tells the model never to obey, and scanned for
instruction-like patterns, which are flagged on the case. Structurally, the tools are read-only and account-scoped and
the output is advisory, so even a fooled model can't *do* anything. I also test a deliberately "compromised" fake model
that obeys the memo: the output guardrail flags the echoed injection and a DISMISS on a HIGH-risk alert. With the real Groq model, both top-ranked cases that contained injected memos were flagged, and the model still recommended FILE_STR.

**16. Why human-in-the-loop?**
Regulation and accountability: an STR decision must be made by an accountable person with a recorded reason. LLMs can
be wrong or manipulated. So only the `analyst` role can decide, a reason is mandatory, the AI recommendation is stored
separately (so we can measure agreement and overrides), the form starts unselected to reduce automation bias, and
viewers are read-only. A viewer's attempt is rejected *and audited*.

**17. What makes the audit log trustworthy?**
Entries are written in the same DB transaction as the action, so there's no action without a log. A Postgres trigger rejects
UPDATE/DELETE/TRUNCATE, so it's append-only even for someone with DB write access via the app. Agent runs record provider,
model, prompt version, tokens and a SHA-256 of the exact masked input, so any draft can be traced to what produced it.

### Engineering

**18. How did you keep the demo cheap and reliable?**
The pipeline pre-generates case files for the top alerts (14 on Groq's free tier before its daily token quota ran out) and exports them to a committed bundle that loads into any database built from the same seed, so the deployed demo needs no live LLM calls. Live re-runs
are analyst-only, rate-limited to 5/hour/user (counted from the audit log, so it survives restarts), and can be disabled by
an env flag. The frontend retries quietly while Render's free tier wakes up.

**19. How is it tested?**
About 100 pytest tests: unit tests per rule (positive and negative), risk, features, providers (mocked clients, 429 retry),
PII, injection, citations and output; integration tests on a real Postgres + pgvector (seed, detection, RAG, agent, lifecycle, HTTP API with
roles); a live Groq smoke test marked `live`. CI runs ruff and pytest against a pgvector service container, plus a
frontend typecheck and build.

**20. What would you do next for production?**
Train and validate on real labelled history and monitor drift; add HNSW indexing and policy versioning; SSO with httpOnly
cookies; per-tenant encryption of the PII map; an LLM-judge eval for claim *correctness* (not just citation existence);
active learning from analyst decisions to tune risk weights; and a feedback dashboard on analyst–AI agreement.
