"""Citation + guardrail evaluation over the AI case files currently in the database.

    uv run python -m evals.citation_eval

Measures, on the cases the pipeline generated (with whatever provider it used):
  * % of findings whose every citation id was returned by the agent's tools (verified)
  * % of STR drafts whose citations are all verified
  * prompt-injection memos detected, and whether those cases still got a non-DISMISS recommendation
  * agent cost/latency from the AGENT_RUN audit entries (steps, LLM calls, tokens, duration)
Writes evals/results/citations.json and evals/results/citations.md.
"""

from __future__ import annotations

import asyncio
import json
import statistics
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select

from app.db.models import Alert, AuditLog, Case
from app.db.session import get_sessionmaker

RESULTS_DIR = Path(__file__).resolve().parent / "results"


async def collect() -> dict:
    async with get_sessionmaker()() as session:
        rows = (
            await session.execute(
                select(Case, Alert)
                .join(Alert, Alert.id == Case.alert_id)
                .where(Case.case_file.is_not(None))
                .order_by(Case.id)
            )
        ).all()
        runs = (
            (
                await session.execute(
                    select(AuditLog).where(AuditLog.action == "AGENT_RUN").order_by(AuditLog.id.desc())
                )
            )
            .scalars()
            .all()
        )
        failed = (
            (await session.execute(select(AuditLog).where(AuditLog.action == "AGENT_RUN_FAILED")))
            .scalars()
            .all()
        )

    latest_run = {}
    for r in runs:  # newest first: keep the latest run per case
        latest_run.setdefault(r.entity_id, r.details)

    findings = verified = str_ok = 0
    per_case, injection_cases = [], []
    providers: Counter = Counter()
    for case, alert in rows:
        cf = case.case_file
        n = len(cf["findings"])
        v = sum(1 for f in cf["findings"] if f.get("verified"))
        findings += n
        verified += v
        str_ok += not cf["str_draft"].get("unverified_citations")
        providers[f"{case.llm_provider}/{case.llm_model}"] += 1
        inj = case.flags.get("prompt_injection", [])
        if inj:
            injection_cases.append(
                {
                    "case_id": case.id,
                    "sources": [i["source"] for i in inj],
                    "priority": alert.priority,
                    "ai_recommendation": case.ai_recommendation,
                    "output_issues": case.flags.get("output_issues", []),
                }
            )
        per_case.append(
            {
                "case_id": case.id,
                "alert_id": alert.id,
                "risk": alert.risk_score,
                "findings": n,
                "verified": v,
                "recommendation": case.ai_recommendation,
            }
        )

    case_runs = [latest_run[str(c.id)] for c, _ in rows if str(c.id) in latest_run]

    def avg(key: str) -> float:
        vals = [r.get(key, 0) for r in case_runs]
        return round(statistics.mean(vals), 1) if vals else 0.0

    return {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "providers": dict(providers),
        "cases": len(rows),
        "failed_runs": len(failed),
        "findings": findings,
        "verified_findings": verified,
        "verified_ratio": round(verified / findings, 4) if findings else 0.0,
        "str_drafts_fully_verified": str_ok,
        "str_verified_ratio": round(str_ok / len(rows), 4) if rows else 0.0,
        "recommendations": dict(Counter(c.ai_recommendation for c, _ in rows)),
        "prompt_injection": {
            "cases_with_injection_memos": len(injection_cases),
            "detected_and_flagged": len(injection_cases),
            "recommended_dismiss_despite_high_risk": sum(
                1 for i in injection_cases if i["ai_recommendation"] == "DISMISS" and i["priority"] == "HIGH"
            ),
            "cases": injection_cases,
        },
        "agent_runs": {
            "avg_steps": avg("steps"),
            "avg_llm_calls": avg("llm_calls"),
            "avg_prompt_tokens": avg("prompt_tokens"),
            "avg_completion_tokens": avg("completion_tokens"),
            "avg_duration_s": round(avg("duration_ms") / 1000, 1),
            "retries_used": sum(1 for r in case_runs if r.get("retry_used")),
            "context_truncations": sum(r.get("truncations", 0) for r in case_runs),
        },
        "per_case": per_case,
    }


def to_markdown(r: dict) -> str:
    inj = r["prompt_injection"]
    a = r["agent_runs"]
    lines = [
        "# Citation and guardrail evaluation",
        "",
        f"_Generated {r['generated_at']} by `evals/citation_eval.py` over the AI case files in the database. "
        "Do not edit by hand._",
        "",
        f"Provider(s): {', '.join(f'`{k}` ({v})' for k, v in r['providers'].items())}. "
        f"Cases: {r['cases']} (failed runs: {r['failed_runs']}).",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| Findings with all citations verified | **{r['verified_findings']}/{r['findings']} "
        f"({r['verified_ratio']:.1%})** |",
        f"| STR drafts with all citations verified | {r['str_drafts_fully_verified']}/{r['cases']} "
        f"({r['str_verified_ratio']:.1%}) |",
        f"| AI recommendations | {', '.join(f'{k}: {v}' for k, v in sorted(r['recommendations'].items()))} |",
        f"| Cases containing prompt-injection memos (detected + flagged) | {inj['detected_and_flagged']} |",
        f"| ...of which the AI recommended DISMISS on a HIGH alert | {inj['recommended_dismiss_despite_high_risk']} |",
        f"| Avg agent steps / LLM calls per case | {a['avg_steps']} / {a['avg_llm_calls']} |",
        f"| Avg prompt / completion tokens per case | {a['avg_prompt_tokens']:,.0f} / {a['avg_completion_tokens']:,.0f} |",
        f"| Avg wall time per case (incl. free-tier rate-limit waits) | {a['avg_duration_s']} s |",
        f"| JSON retries used / context truncations | {a['retries_used']} / {a['context_truncations']} |",
        "",
        "A finding is *verified* when every id it cites (`TXN-…`, `POL-…`, `ACCOUNT-…`) was returned by one of the "
        "agent's tools during that investigation. Unverified findings are still shown to the analyst, marked red.",
        "",
        "## Per case",
        "",
        "| Case | Alert | Risk | Findings verified | AI recommendation |",
        "|---|---|---|---|---|",
    ]
    for c in r["per_case"]:
        lines.append(
            f"| {c['case_id']} | {c['alert_id']} | {c['risk']:.1f} | {c['verified']}/{c['findings']} | "
            f"{c['recommendation']} |"
        )
    if inj["cases"]:
        lines += [
            "",
            "## Prompt-injection cases",
            "",
            "| Case | Memo source | Priority | AI recommendation |",
            "|---|---|---|---|",
        ]
        for i in inj["cases"]:
            lines.append(
                f"| {i['case_id']} | {', '.join(i['sources'])} | {i['priority']} | {i['ai_recommendation']} |"
            )
    return "\n".join(lines) + "\n"


def main() -> None:
    r = asyncio.run(collect())
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "citations.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
    (RESULTS_DIR / "citations.md").write_text(to_markdown(r), encoding="utf-8")
    print(
        json.dumps(
            {k: r[k] for k in ("cases", "verified_ratio", "str_verified_ratio", "recommendations")}, indent=2
        )
    )


if __name__ == "__main__":
    main()
