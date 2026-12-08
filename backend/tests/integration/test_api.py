"""HTTP-level tests: JWT auth + roles, alert queue, case view (unmasked for analysts), decisions, rate limit,
read-only audit, metrics."""

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.rate_limit import reruns_in_last_hour
from app.db.models import Alert, AuditLog
from app.main import app

pytestmark = pytest.mark.integration


@pytest.fixture
async def client(pipeline_db):
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def login(client, email):
    pw = get_settings().analyst_password if email.startswith("analyst") else get_settings().viewer_password
    r = await client.post("/api/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def alert_ids_by_risk(session):
    return (
        (await session.execute(select(Alert.id).order_by(Alert.risk_score.desc(), Alert.id))).scalars().all()
    )


async def test_health_endpoints(client):
    assert (await client.get("/api/health")).json() == {"status": "ok"}
    assert (await client.get("/api/health/ready")).json() == {"status": "ready"}


async def test_login_and_auth_required(client):
    bad = await client.post("/api/auth/login", json={"email": "analyst@demo", "password": "wrong"})
    assert bad.status_code == 401
    assert (await client.get("/api/alerts")).status_code == 401
    assert (await client.get("/api/alerts", headers={"Authorization": "Bearer not-a-jwt"})).status_code == 401
    h = await login(client, "viewer@demo")
    me = await client.get("/api/auth/me", headers=h)
    assert me.json()["role"] == "viewer"


async def test_alert_queue_sorted_and_filterable(client):
    h = await login(client, "viewer@demo")
    body = (await client.get("/api/alerts", headers=h)).json()
    risks = [a["risk_score"] for a in body["items"]]
    assert body["total"] > 0 and risks == sorted(risks, reverse=True)
    high = (await client.get("/api/alerts?priority=HIGH", headers=h)).json()["items"]
    assert high and all(a["priority"] == "HIGH" for a in high)
    structuring = (await client.get("/api/alerts?rule=STRUCTURING", headers=h)).json()["items"]
    assert structuring and all("STRUCTURING" in a["rules"] for a in structuring)
    detail = (await client.get(f"/api/alerts/{body['items'][0]['id']}", headers=h)).json()
    assert detail["rule_hits"] and "anomaly_score" in detail and detail["features"]


async def test_investigate_decide_flow_with_roles(client, session):
    alert_id = (await alert_ids_by_risk(session))[8]
    viewer, analyst = await login(client, "viewer@demo"), await login(client, "analyst@demo")
    get_settings().rerun_rate_limit_per_hour = 10_000

    assert (await client.post(f"/api/alerts/{alert_id}/investigate", headers=viewer)).status_code == 403
    r = await client.post(f"/api/alerts/{alert_id}/investigate", headers=analyst)
    assert r.status_code == 200, r.text
    case_id = r.json()["case_id"]

    case = (await client.get(f"/api/cases/{case_id}", headers=analyst)).json()
    assert case["status"] == "IN_REVIEW" and case["can_decide"] is True
    assert "pii_map" not in case and "requires analyst review" in case["ai"]["disclaimer"].lower()
    blob = str(case["case_file"])
    assert case["account"]["customer_name"] in blob  # unmasked for the analyst
    assert "CUSTOMER_1" not in blob
    first_cite = case["case_file"]["findings"][0]["citations"][0]
    assert first_cite in case["evidence"]  # citation chips resolve to evidence

    assert (await client.get(f"/api/cases/{case_id}", headers=viewer)).json()["can_decide"] is False
    denied = await client.post(
        f"/api/cases/{case_id}/decision",
        headers=viewer,
        json={"action": "DISMISS", "reason": "viewer trying to decide"},
    )
    assert denied.status_code == 403
    no_reason = await client.post(
        f"/api/cases/{case_id}/decision", headers=analyst, json={"action": "ESCALATE", "reason": ""}
    )
    assert no_reason.status_code == 400
    ok = await client.post(
        f"/api/cases/{case_id}/decision",
        headers=analyst,
        json={"action": "escalate", "reason": "Pattern matches structuring typology; needs senior review."},
    )
    assert ok.status_code == 201 and ok.json()["case_status"] == "ESCALATED"
    again = await client.post(
        f"/api/cases/{case_id}/decision",
        headers=analyst,
        json={"action": "DISMISS", "reason": "second thoughts on this case"},
    )
    assert again.status_code == 409

    audit = (await client.get(f"/api/audit?entity_type=case&entity_id={case_id}", headers=viewer)).json()
    actions = {e["action"] for e in audit["items"]}
    assert {
        "AGENT_RUN",
        "CASE_VIEWED",
        "CASE_STATUS_CHANGED",
        "DECISION_DENIED",
        "DECISION_RECORDED",
    } <= actions


async def test_rerun_is_rate_limited_and_can_be_disabled(client, session):
    analyst = await login(client, "analyst@demo")
    alert_id = (await alert_ids_by_risk(session))[9]
    s = get_settings()
    s.rerun_rate_limit_per_hour = await reruns_in_last_hour(session, "analyst@demo") + 1
    try:
        assert (await client.post(f"/api/alerts/{alert_id}/investigate", headers=analyst)).status_code == 200
        limited = await client.post(f"/api/alerts/{alert_id}/investigate", headers=analyst)
        assert limited.status_code == 429 and "Retry-After" in limited.headers
        s.rerun_enabled = False
        assert (await client.post(f"/api/alerts/{alert_id}/investigate", headers=analyst)).status_code == 503
    finally:
        s.rerun_enabled, s.rerun_rate_limit_per_hour = True, 5


async def test_audit_is_read_only_over_http(client, session):
    h = await login(client, "analyst@demo")
    entry_id = await session.scalar(select(func.max(AuditLog.id)))
    for method in ("PUT", "PATCH", "DELETE"):
        r = await client.request(method, f"/api/audit/{entry_id}", headers=h)
        assert r.status_code in (404, 405)
        assert (await client.request(method, "/api/audit", headers=h)).status_code == 405


async def test_metrics_and_rules(client):
    h = await login(client, "viewer@demo")
    m = (await client.get("/api/metrics", headers=h)).json()
    assert m["detection_eval"]["headline"]["k"] == 20
    assert m["live"]["alerts_by_priority"]
    rules = (await client.get("/api/rules", headers=h)).json()
    assert "structuring" in rules["rules"] and "risk" in rules
