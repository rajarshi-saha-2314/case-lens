"""End-to-end pipeline: generate + seed data -> ingest policies -> detect -> alerts -> investigate top-N.

    uv run python -m app.pipeline.run                    # full run with LLM_PROVIDER from .env
    uv run python -m app.pipeline.run --provider fake    # offline, no API key needed
    uv run python -m app.pipeline.run --skip-seed --top-n 5

Pre-generating case files for the top alerts means the demo needs no live LLM calls.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import time
from pathlib import Path

from app.cases import audit
from app.cases.service import investigate_and_save
from app.core.config import get_settings
from app.data_gen.seed import seed_database
from app.db.session import get_sessionmaker
from app.detection.alerts import load_frames, persist_alerts
from app.detection.anomaly import model as anomaly_model
from app.detection.anomaly.features import FEATURES
from app.detection.service import run_detection
from app.llm.factory import get_provider
from app.pipeline.case_bundle import import_cases
from app.rag.ingest import ingest_policies

log = logging.getLogger("caselens.pipeline")


def _load_model(retrain: bool):
    if retrain or not anomaly_model.ARTIFACT_PATH.exists():
        return None
    model = anomaly_model.load()
    if model.features != FEATURES:
        log.warning("Committed model features differ from code; retraining")
        return None
    return model


async def run(
    seed: int,
    skip_seed: bool,
    top_n: int,
    provider_name: str | None,
    retrain: bool,
    cases_from: str | None = None,
    max_wait: float = 1200.0,
) -> dict:
    settings = get_settings()
    if provider_name:
        settings.llm_provider = provider_name
    provider = get_provider(settings) if top_n > 0 else None
    if provider is not None and hasattr(provider, "max_wait"):
        provider.max_wait = max_wait  # a batch job may wait out longer provider quotas
    sm = get_sessionmaker()
    summary: dict = {}

    async with sm() as session:
        if not skip_seed:
            summary["seed"] = await seed_database(session, seed)
            log.info("Seeded %s", summary["seed"])
        summary["policy_chunks"] = await ingest_policies(session)
        log.info("Ingested %d policy chunks", summary["policy_chunks"])

        t0 = time.perf_counter()
        model = _load_model(retrain)
        results, model = run_detection(await load_frames(session), model=model, seed=seed)
        alerts = await persist_alerts(
            session, results, model_info={"type": "IsolationForest", "features": len(model.features)}
        )
        await session.commit()
        summary["alerts"] = len(alerts)
        log.info("Detection: %d alerts in %.1fs", len(alerts), time.perf_counter() - t0)
        imported: list[int] = []
        if cases_from and not Path(cases_from).exists():
            log.warning("No case bundle at %s; generating instead", cases_from)
        elif cases_from:
            imported = await import_cases(session, Path(cases_from))
            await session.commit()
            log.info("Imported %d pre-generated case files from %s", len(imported), cases_from)
        summary["cases_imported"] = len(imported)
        with_case = {a.id for a in alerts if a.status == "IN_CASE"}

    top_ids = [
        a.id for a in sorted(alerts, key=lambda a: (-a.risk_score, a.id))[:top_n] if a.id not in with_case
    ]
    done, failed = 0, []
    for i, alert_id in enumerate(top_ids, 1):
        async with sm() as session:
            t0 = time.perf_counter()
            try:
                case = await investigate_and_save(session, alert_id, provider)
                done += 1
                log.info(
                    "[%d/%d] alert %d -> case %d (%s) in %.0fs",
                    i,
                    len(top_ids),
                    alert_id,
                    case.id,
                    case.ai_recommendation,
                    time.perf_counter() - t0,
                )
            except Exception as exc:  # keep going: one bad alert must not stop the batch
                await session.rollback()
                failed.append(alert_id)
                log.exception("[%d/%d] alert %d failed", i, len(top_ids), alert_id)
                audit.record(
                    session,
                    actor="system:pipeline",
                    action="AGENT_RUN_FAILED",
                    entity_type="alert",
                    entity_id=alert_id,
                    details={"error": str(exc)[:500], "provider": provider.name},
                )
                await session.commit()
    summary.update(
        {"cases_generated": done, "cases_failed": failed, "provider": provider.name if provider else None}
    )
    async with sm() as session:
        audit.record(
            session,
            actor="system:pipeline",
            action="PIPELINE_RUN",
            entity_type="pipeline",
            details=summary | {"top_n": top_n},
        )
        await session.commit()
    return summary


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--skip-seed", action="store_true", help="keep existing data, re-run detection + agent")
    p.add_argument("--top-n", type=int, default=20, help="pre-generate case files for the N riskiest alerts")
    p.add_argument("--provider", choices=["groq", "azure", "fake"], help="override LLM_PROVIDER")
    p.add_argument(
        "--retrain", action="store_true", help="retrain the Isolation Forest instead of loading it"
    )
    p.add_argument(
        "--cases-from", help="import pre-generated case files (see app/pipeline/case_bundle.py) first"
    )
    p.add_argument(
        "--max-wait", type=float, default=1200.0, help="longest provider Retry-After to wait out (s)"
    )
    a = p.parse_args()
    summary = asyncio.run(run(a.seed, a.skip_seed, a.top_n, a.provider, a.retrain, a.cases_from, a.max_wait))
    print("Pipeline summary:", summary)


if __name__ == "__main__":
    main()
