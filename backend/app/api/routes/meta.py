"""Read-only metadata: rules configuration and evaluation metrics."""

import json
from pathlib import Path

import yaml
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import current_user, db_session
from app.db.models import Alert, Case, Decision, User
from app.detection.rules.engine import DEFAULT_CONFIG

router = APIRouter(tags=["meta"])
RESULTS_DIR = Path(__file__).resolve().parents[3] / "evals" / "results"


def _load(name: str) -> dict | None:
    p = RESULTS_DIR / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


@router.get("/rules")
async def rules(_: User = Depends(current_user)) -> dict:
    return yaml.safe_load(DEFAULT_CONFIG.read_text(encoding="utf-8"))


@router.get("/metrics")
async def metrics(session: AsyncSession = Depends(db_session), _: User = Depends(current_user)) -> dict:
    by_priority = dict(
        (await session.execute(select(Alert.priority, func.count()).group_by(Alert.priority))).all()
    )
    by_status = dict((await session.execute(select(Case.status, func.count()).group_by(Case.status))).all())
    n_dec = await session.scalar(select(func.count()).select_from(Decision)) or 0
    agreed = (
        await session.scalar(
            select(func.count()).select_from(Decision).where(Decision.agreed_with_ai.is_(True))
        )
        or 0
    )
    return {
        "detection_eval": _load("detection.json"),
        "citation_eval": _load("citations.json"),
        "live": {
            "alerts_by_priority": by_priority,
            "cases_by_status": by_status,
            "decisions": n_dec,
            "analyst_agreed_with_ai": agreed,
        },
    }
