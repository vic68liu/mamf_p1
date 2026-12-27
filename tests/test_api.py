from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from mamf.api import create_app
from conftest import ROOT

SAMPLE_ROUND = ROOT / "examples" / "sample_round.json"


def _make_client(tmp_path: Path) -> TestClient:
    app = create_app(
        config_dir=ROOT / "config" / "round",
        state_dir=tmp_path / "state",
        api_keys={
            "viewer-key": "viewer",
            "operator-key": "operator",
            "approver-key": "approver",
            "admin-key": "admin",
        },
        template_path=SAMPLE_ROUND,
        workspace=ROOT.parent,
        frontend_dist=tmp_path / "missing-frontend",
    )
    return TestClient(app)


def test_api_auth_roles_and_round_lifecycle(tmp_path) -> None:
    client = _make_client(tmp_path)
    assert client.get("/health").status_code == 200
    assert client.get("/api/rounds").status_code == 401
    assert client.get("/api/rounds", headers={"X-API-Key": "wrong"}).status_code == 401

    viewer = {"X-API-Key": "viewer-key"}
    operator = {"X-API-Key": "operator-key"}
    approver = {"X-API-Key": "approver-key"}
    admin = {"X-API-Key": "admin-key"}

    assert client.get("/api/registry", headers=viewer).status_code == 200
    assert client.get("/api/agents", headers=viewer).status_code == 200
    assert client.get("/api/rounds", headers=viewer).json() == {"rounds": [], "count": 0}
    assert client.get("/api/overview", headers=viewer).status_code == 200

    # Separation of duties: viewer cannot start, operator cannot approve.
    assert client.post("/api/rounds", headers=viewer, json={"live": False}).status_code == 403
    assert client.post("/api/rounds", headers=approver, json={"live": False}).status_code == 403
    started = client.post(
        "/api/rounds",
        headers=operator,
        json={"live": False, "run_input": json.loads(SAMPLE_ROUND.read_text(encoding="utf-8"))},
    )
    assert started.status_code == 200
    payload = started.json()
    result = payload["result"]
    round_id = result["run_id"]
    assert result["status"] == "CONDITIONAL"
    assert Path(payload["artifacts"]["result"]).is_file()
    assert Path(payload["artifacts"]["report"]).is_file()
    assert Path(payload["artifacts"]["dashboard"]).is_file()

    rounds = client.get("/api/rounds", headers=viewer).json()
    assert rounds["count"] == 1
    assert rounds["rounds"][0]["round_id"] == round_id
    assert client.get(f"/api/rounds/{round_id}", headers=viewer).status_code == 200
    reconstructed = client.get(f"/api/rounds/{round_id}/result", headers=viewer)
    assert reconstructed.status_code == 200
    assert reconstructed.json()["run_id"] == round_id
    dashboard = client.get(f"/api/rounds/{round_id}/dashboard", headers=viewer)
    assert dashboard.status_code == 200
    assert "Round History" in dashboard.text
    assert client.get(f"/api/rounds/{round_id}/result", headers={"X-API-Key": "viewer-key"}).json()["round_history"]["total_rounds"] == 1
    assert client.get("/api/rounds/trends", headers=viewer).status_code == 200

    improvements = client.get("/api/improvements", headers=viewer).json()
    assert len(improvements["issues"]) == 3
    assert len(improvements["improvement_tasks"]) == 3

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    assert "mamf_round_runs_total" in metrics.text
    assert "mamf_agent_quality_score" in metrics.text

    assert client.post(
        f"/api/rounds/{round_id}/approve",
        headers=operator,
        json={"approved": True, "approver": "Jane Doe"},
    ).status_code == 403
    approved = client.post(
        f"/api/rounds/{round_id}/approve",
        headers=approver,
        json={"approved": True, "approver": "Jane Doe", "note": "Approved via API"},
    )
    assert approved.status_code == 200
    record = approved.json()
    assert record["approved"] is True
    assert record["status"] == "APPROVED"
    assert record["approver"] == "Jane Doe"
    approvals = client.get("/api/approvals", headers=viewer).json()
    assert approvals["count"] == 1
    assert approvals["approvals"][0]["approval_id"] == record["approval_id"]

    generic = client.post(
        "/api/approvals",
        headers=admin,
        json={
            "round_id": round_id,
            "approval_type": "next_round",
            "subject_id": round_id,
            "approved": True,
            "approver": "Admin Approver",
        },
    )
    assert generic.status_code == 200
    assert client.get("/api/approvals", headers=viewer).json()["count"] == 2
    assert client.post(
        "/api/approvals",
        headers=approver,
        json={"round_id": "missing-round", "approved": True, "approver": "Jane"},
    ).status_code == 404
    assert client.post(
        f"/api/rounds/{round_id}/approve",
        headers=approver,
        json={"approved": True},
    ).status_code == 400


def test_api_compare_and_second_round(tmp_path) -> None:
    client = _make_client(tmp_path)
    viewer = {"X-API-Key": "viewer-key"}
    operator = {"X-API-Key": "operator-key"}
    first = json.loads(SAMPLE_ROUND.read_text(encoding="utf-8"))
    r1 = client.post("/api/rounds", headers=operator, json={"live": False, "run_input": first})
    assert r1.status_code == 200
    second = json.loads(SAMPLE_ROUND.read_text(encoding="utf-8"))
    second["run_id"] = "TR-20261228-001"
    second["idempotency_key"] = "TR-20261228-001"
    second["run_timestamp"] = "2026-12-28T10:00:00Z"
    second["market_date"] = "2026-12-28"
    r2 = client.post("/api/rounds", headers=operator, json={"live": False, "run_input": second})
    assert r2.status_code == 200
    comparison = client.get(
        "/api/rounds/compare?base=TR-20261227-001&target=TR-20261228-001",
        headers=viewer,
    )
    assert comparison.status_code == 200
    data = comparison.json()
    assert data["base_round_id"] == "TR-20261227-001"
    assert data["target_round_id"] == "TR-20261228-001"
    assert "controlled_quality_comparison" in data
    assert client.get("/api/rounds/compare?base=x&target=y", headers=viewer).status_code == 404


def test_api_serves_built_frontend_when_present(tmp_path) -> None:
    dist = ROOT / "frontend" / "dist"
    if not dist.is_dir():
        return
    app = create_app(
        config_dir=ROOT / "config" / "round",
        state_dir=tmp_path / "state",
        api_keys={"viewer-key": "viewer"},
        template_path=SAMPLE_ROUND,
        frontend_dist=dist,
    )
    client = TestClient(app)
    response = client.get("/")
    assert response.status_code == 200
    assert "<div id=\"root\"></div>" in response.text
