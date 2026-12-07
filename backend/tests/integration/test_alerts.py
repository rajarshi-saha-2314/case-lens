import pytest
from sqlalchemy import func, select

from app.db.models import Alert, AuditLog, RuleHit
from app.detection.alerts import load_frames, persist_alerts
from app.detection.service import run_detection

pytestmark = pytest.mark.integration


async def test_detection_on_db_creates_ranked_alerts_with_audit(seeded_db, session):
    frames = await load_frames(session)
    assert "gt_is_suspicious" not in frames["accounts"].columns  # labels never reach detection
    results, _ = run_detection(frames)
    alerts = await persist_alerts(session, results)
    await session.commit()
    assert len(alerts) == sum(r.alert for r in results) > 0
    assert await session.scalar(select(func.count()).select_from(Alert)) == len(alerts)
    assert await session.scalar(select(func.count()).select_from(RuleHit)) > 0
    n_audit = await session.scalar(
        select(func.count()).select_from(AuditLog).where(AuditLog.action == "ALERT_CREATED")
    )
    assert n_audit >= len(alerts)
