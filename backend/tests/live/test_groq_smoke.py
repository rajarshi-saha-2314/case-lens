"""Live smoke test against Groq. Run explicitly: uv run python -m pytest -m live tests/live"""

import pytest
from sqlalchemy import select

from app.agent.investigator import run_investigation
from app.core.config import get_settings
from app.db.models import Alert
from app.llm.groq_provider import GroqProvider

pytestmark = [pytest.mark.live, pytest.mark.integration]


async def test_groq_end_to_end_investigation(pipeline_db, session):
    s = get_settings()
    if not s.groq_api_key:
        pytest.skip("GROQ_API_KEY not set")
    provider = GroqProvider(api_key=s.groq_api_key, model=s.groq_model, base_url=s.groq_base_url)
    alert = (await session.execute(select(Alert).order_by(Alert.risk_score.desc()))).scalars().first()
    inv = await run_investigation(session, alert.id, provider)
    await session.rollback()
    print("\nGroq run:", inv.run_info, "\nverified ratio:", inv.flags["citation_verified_ratio"])
    print("recommendation:", inv.case_file.recommended_action, "\nsummary:", inv.case_file.summary)
    assert inv.run_info["tools_called"], "model called no tools"
    assert inv.case_file.findings
    assert inv.flags["citation_verified_ratio"] >= 0.5
