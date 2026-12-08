# Architecture

## Components

```mermaid
flowchart LR
    subgraph Browser["Analyst console (React + Vite, on Vercel)"]
        UI[Alert queue · Case view · Decision · Audit log · Metrics]
    end

    subgraph API["FastAPI backend (Docker, on Render)"]
        AUTH[JWT auth + roles]
        ROUTES[REST routes /api/*]
        DET[Detection<br/>rules engine + Isolation Forest + risk]
        AGENT[Investigator agent<br/>tool-calling loop]
        GUARD[Guardrails<br/>PII mask · injection · citations · output]
        CASES[Case service<br/>lifecycle · human decisions]
        AUDIT[Append-only audit]
        RAG[RAG retriever<br/>fastembed bge-small]
        LLM[LLMProvider interface]
    end

    subgraph DB["PostgreSQL + pgvector (Neon)"]
        T[(customers · accounts · transactions)]
        W[(alerts · rule_hits · cases · evidence · decisions)]
        A[(audit_log<br/>trigger: no UPDATE/DELETE)]
        P[(policy_chunks<br/>vector 384)]
    end

    GROQ[Groq API<br/>openai/gpt-oss-120b]
    AZURE[Azure OpenAI]

    UI -- "/api/* (Vercel rewrite)" --> ROUTES
    ROUTES --> AUTH
    ROUTES --> CASES
    ROUTES --> AGENT
    DET --> T
    DET --> W
    AGENT --> GUARD
    AGENT --> RAG --> P
    AGENT -- tools scoped to one account --> T
    GUARD --> LLM
    LLM -. LLM_PROVIDER=groq .-> GROQ
    LLM -. LLM_PROVIDER=azure .-> AZURE
    CASES --> W
    CASES --> AUDIT --> A
    AGENT --> AUDIT
```

## Alert flow

```mermaid
sequenceDiagram
    autonumber
    participant P as Pipeline (CLI)
    participant D as Detection
    participant G as Agent + guardrails
    participant L as LLM (Groq / Azure)
    participant DB as Postgres
    actor H as Analyst

    P->>DB: seed synthetic data, ingest policy embeddings
    P->>D: run detection over all accounts
    D->>D: 5 rules (YAML) → rule score (noisy-OR)
    D->>D: 10 behavioural features → Isolation Forest → anomaly score
    D->>DB: risk = 100·(0.5·rule + 0.5·anomaly) → alerts ≥ 50, ranked (audit ALERT_CREATED)
    P->>G: investigate top-20 alerts
    G->>G: register PII → tokens (CUSTOMER_1, ACCT_1, PARTY_n)
    loop ≤ 6 steps
        G->>G: leak check (fail closed) + context budget
        G->>L: masked messages + tool schemas
        L-->>G: tool calls
        G->>DB: run tool on the alert's account only (memos wrapped as untrusted, injection detected)
        G->>G: record every returned record in the evidence set
    end
    G->>L: "write the case file" (JSON mode)
    L-->>G: CaseFile JSON (retry once if invalid)
    G->>G: verify citations ⊆ evidence · review output · flag injection
    G->>DB: case (masked) + pii_map + evidence (audit AGENT_RUN: model, prompt version, tokens, input hash)
    H->>DB: open case → unmasked view, citation chips (audit CASE_VIEWED)
    H->>DB: decide ESCALATE / DISMISS / FILE_STR + reason (analyst role only; audit DECISION_RECORDED)
```

## Key design choices

| Concern | Choice | Why |
|---|---|---|
| Detection | Rules + unsupervised Isolation Forest, combined linearly | Rules give explainable, regulator-familiar reasons; the anomaly model needs no labels (confirmed laundering labels are rare) and down-ranks rule hits that look like normal behaviour. |
| LLM coupling | `LLMProvider` interface (Strategy pattern) + factory on `LLM_PROVIDER` | Swap Groq ↔ Azure OpenAI with config only; the fake provider makes the agent testable offline. |
| Vector store | pgvector in the same Postgres | One database to run and secure; transactional consistency; 30 chunks don't need a dedicated vector DB. |
| Embeddings | fastembed (ONNX) `bge-small-en-v1.5`, baked into the image | No torch, about 360 MB peak RSS, works offline, fits Render's free tier. |
| Grounding | Evidence set = exactly what tools returned; citations must be a subset | Makes "hallucinated evidence" mechanically detectable. |
| Privacy | Mask before the provider boundary, unmask only for authorised viewers | The model never needs real identities to reason about patterns. |
| Accountability | Human decision separate from AI recommendation; append-only audit enforced by a DB trigger | "The AI drafts; the human decides," and it can be proven afterwards. |
