import json

import pytest
from sqlalchemy import select

from app.cases.service import investigate_and_save
from app.db.models import Alert, AuditLog, Case, CaseEvidence
from app.detection.alerts import load_frames, persist_alerts
from app.detection.service import run_detection
from app.llm.fake_provider import FakeProvider
from app.pipeline.case_bundle import BundleMismatch, export_cases, import_cases

pytestmark = pytest.mark.integration


async def test_case_bundle_roundtrip_without_llm_calls(pipeline_db, session, tmp_path):
    top = (await session.execute(select(Alert).order_by(Alert.risk_score.desc(), Alert.id))).scalars().first()
    original = await investigate_and_save(session, top.id, FakeProvider())
    n_evidence = len(
        (await session.execute(select(CaseEvidence).where(CaseEvidence.case_id == original.id))).all()
    )
    path = tmp_path / "cases.json"
    assert await export_cases(session, path) >= 1

    # Re-running detection wipes cases (as on a fresh database); importing restores them with no LLM involved.
    results, _ = run_detection(await load_frames(session))
    await persist_alerts(session, results)
    await session.commit()
    created = await import_cases(session, path)
    await session.commit()
    assert created
    alert = (await session.execute(select(Alert).where(Alert.account_id == top.account_id))).scalar_one()
    case = (await session.execute(select(Case).where(Case.alert_id == alert.id))).scalar_one()
    assert case.case_file == original.case_file and case.ai_recommendation == original.ai_recommendation
    assert (
        len((await session.execute(select(CaseEvidence).where(CaseEvidence.case_id == case.id))).all())
        == n_evidence
    )
    run = (
        (
            await session.execute(
                select(AuditLog)
                .where(AuditLog.action == "AGENT_RUN", AuditLog.entity_id == str(case.id))
                .order_by(AuditLog.id.desc())
            )
        )
        .scalars()
        .first()
    )
    assert run.details["imported_from"] == "cases.json" and run.details["provider"] == "fake"
    assert await import_cases(session, path) == []  # idempotent: alerts that have a case are skipped


async def test_bundle_from_other_dataset_is_rejected(pipeline_db, session, tmp_path):
    path = tmp_path / "cases.json"
    await export_cases(session, path)
    data = json.loads(path.read_text())
    data["dataset"]["transactions"] += 1
    path.write_text(json.dumps(data))
    with pytest.raises(BundleMismatch):
        await import_cases(session, path)
