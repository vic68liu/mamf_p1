from __future__ import annotations

import copy
import json

from mamf.dashboard import render_dashboard, write_dashboard
from mamf.manager import AgentManager
from mamf.reporting import render_markdown, write_reports

from conftest import load_example


def _task(result: dict, agent_id: str) -> dict:
    return next(task for task in result["tasks"] if task["agent_id"] == agent_id)


def test_write_reports_and_artifacts(config: dict, sample_run: dict, tmp_path) -> None:
    result = AgentManager(config, state_dir=tmp_path / "state").run(sample_run)
    paths = write_reports(result, tmp_path / "reports")
    assert paths["json"].is_file()
    assert paths["markdown"].is_file()
    assert len(paths["artifacts"]) == 9
    saved = json.loads(paths["json"].read_text(encoding="utf-8"))
    assert saved["status"] == "READY_FOR_REVIEW"
    markdown = paths["markdown"].read_text(encoding="utf-8")
    for section in (
        "# Trading Multi-Agent Management Framework (MAMF) — Run Report",
        "## Executive Summary",
        "## Data Validation",
        "## Workflow Tasks and Execution History",
        "## Risk Gate",
        "## Independent Verification (TAVA)",
        "## Decision Audit",
        "## Evaluation Scorecards",
        "## Findings",
        "## Metrics",
        "## Improvement Center",
        "## Approval Requirements",
    ):
        assert section in markdown
    assert "RUN-20261226-001" in markdown
    assert "BUY" in markdown
    assert "recommendation-only" in markdown
    for artifact in paths["artifacts"]:
        payload = json.loads(artifact.read_text(encoding="utf-8"))
        assert "task" in payload
        assert "agent_result" in payload
        assert "evaluation" in payload


def test_markdown_includes_findings_and_improvement(config: dict, sample_run: dict, examples_dir, tmp_path) -> None:
    data = copy.deepcopy(sample_run)
    data["improvement_proposal"] = load_example(examples_dir, "improvement_approved.json")
    result = AgentManager(config, state_dir=tmp_path / "state").run(data)
    markdown = render_markdown(result)
    assert "IMP-20261226-001" in markdown
    assert "DEPLOYED" in markdown
    assert "Jane Doe" in markdown
    assert "**Production change applied:** no" in markdown

    veto_data = copy.deepcopy(sample_run)
    risk = veto_data["agent_results"]["risk-analysis"]
    risk["veto"] = True
    risk["hard_breach"] = True
    veto_result = AgentManager(config, state_dir=tmp_path / "state2").run(veto_data)
    veto_markdown = render_markdown(veto_result)
    assert "RISK_HARD_BREACH" in veto_markdown
    assert "VETOED" in veto_markdown


def test_dashboard_contains_six_console_views(config: dict, sample_run: dict, tmp_path) -> None:
    result = AgentManager(config, state_dir=tmp_path / "state").run(sample_run)
    html = render_dashboard(result)
    assert html.startswith("<!DOCTYPE html>")
    for label in (
        "Overview",
        "Agent Center",
        "Task Management",
        "Performance",
        "Improvement Center",
        "Audit &amp; Governance",
    ):
        assert label in html
    # Backwards-compatible descriptive subtitles and console content.
    for label in ("Agent Details", "Execution History", "Decision Audit"):
        assert label in html
    for label in (
        "Agent Operations Center",
        "System healthy",
        "What has it done?",
        "What does it need to do?",
        "What should be improved?",
        "Prompt version",
        "Tool permissions",
        "Evidence refs",
        "filter-agent",
        "filter-status",
        "filter-priority",
        "filter-search",
        "task-table",
        "Version Comparison",
    ):
        assert label in html
    assert "http://" not in html
    assert "https://" not in html
    assert "RUN-20261226-001" in html
    assert "macro-analysis" in html
    assert "TAVA" in html
    assert "recommendation-only" in html
    priority_values = {task["priority"] for task in result["tasks"]}
    assert priority_values <= {"high", "medium", "low"}
    assert "high" in priority_values
    first_task = result["tasks"][0]
    for field in (
        "priority",
        "input_ref",
        "prompt_version",
        "model_config_ref",
        "allowed_tools",
        "responsibility",
        "output_schema",
        "owner",
    ):
        assert field in first_task


def test_dashboard_improvement_and_blocked_views(
    config: dict, sample_run: dict, examples_dir, tmp_path
) -> None:
    data = copy.deepcopy(sample_run)
    data["improvement_proposal"] = load_example(examples_dir, "improvement_unapproved.json")
    result = AgentManager(config, state_dir=tmp_path / "state1").run(data)
    html = render_dashboard(result)
    assert "IMP-20261226-003" in html
    assert "PENDING_APPROVAL" in html
    assert "HUMAN_APPROVAL_REQUIRED" in html
    assert "Production change applied" in html
    for label in (
        "Open improvement items",
        "Awaiting approval",
        "Problem",
        "Evidence",
        "Root cause",
        "Proposed solution",
        "Expected improvement",
        "Benchmark before",
        "Benchmark after",
        "Human approval",
        "Rollback to",
    ):
        assert label in html
    assert "Stale liquidity market data can reduce analysis reliability." in html
    assert "Liquidity analysis accepted stale source data in a prior run." in html

    blocked_data = copy.deepcopy(sample_run)
    blocked_data["agent_results"]["tava-auditor"]["verification"]["status"] = "FAIL"
    blocked_result = AgentManager(config, state_dir=tmp_path / "state2").run(blocked_data)
    blocked_html = render_dashboard(blocked_result)
    assert "BLOCKED" in blocked_html
    assert "TAVA_VERIFICATION_FAILED" in blocked_html
    assert "publication_allowed=no" in blocked_html
    assert "Decision Audit" in blocked_html


def test_dashboard_improvement_pipeline_and_history(
    config: dict, sample_run: dict, examples_dir, tmp_path
) -> None:
    state_dir = tmp_path / "state"
    approved_data = copy.deepcopy(sample_run)
    approved_data["improvement_proposal"] = load_example(examples_dir, "improvement_approved.json")
    first = AgentManager(config, state_dir=state_dir).run(approved_data)
    assert first["improvement_center"]["pipeline"]["released"] == 1
    assert first["improvement"]["deployed"] is True
    assert first["improvement"]["production_change_applied"] is False
    assert first["improvement"]["problem"]
    assert first["improvement"]["benchmark_results"]["candidate_score"] == 92.0
    assert first["improvement"]["human_approval_record"]["approved_by"] == ["Jane Doe"]
    assert first["improvement"]["deployment_history"]

    pending_data = copy.deepcopy(sample_run)
    pending_data["improvement_proposal"] = load_example(examples_dir, "improvement_unapproved.json")
    second = AgentManager(config, state_dir=state_dir).run(pending_data)
    center = second["improvement_center"]
    assert len(center["records"]) == 2
    assert center["pipeline"]["released"] == 1
    assert center["pipeline"]["awaiting_approval"] == 1
    assert center["open_count"] == 1
    assert center["open_items"][0]["proposal_id"] == "IMP-20261226-003"
    html = render_dashboard(second)
    assert "IMP-20261226-001" in html
    assert "IMP-20261226-003" in html
    assert "Jane Doe" in html
    assert "liquidity-analysis" in html


def test_dashboard_human_approval_and_audit_provenance(
    config: dict, sample_run: dict, tmp_path
) -> None:
    data = copy.deepcopy(sample_run)
    data["human_approval"] = {
        "approved": True,
        "approver": "Jane Doe",
        "timestamp": "2026-12-26T11:00:00Z",
        "note": "Approved for human review release.",
    }
    result = AgentManager(config, state_dir=tmp_path / "state").run(data)
    assert result["human_approval"]["required"] is True
    assert result["human_approval"]["approved"] is True
    assert result["human_approval"]["approver"] == "Jane Doe"
    html = render_dashboard(result)
    for label in (
        "Recommendation Provenance",
        "Risk Gate",
        "TAVA Independent Verification",
        "Human Approval",
        "Production Changes and Execution Mode",
        "Audit Trail",
        "Agent Provenance",
        "Governance Controls",
        "Production Changes and Execution Mode",
    ):
        assert label in html
    assert "Jane Doe" in html
    assert "Approved for human review release." in html
    assert "models/idr-v1" in html
    assert "models/tava-v1" in html
    assert "events.jsonl" in html
    assert "risk_hard_veto" in html
    assert result["governance"]["execution_mode"] == "recommendation_only"
    assert result["governance"]["broker_execution_enabled"] is False
    assert result["governance"]["human_approval_required"] is True


def test_write_dashboard_creates_file(config: dict, sample_run: dict, tmp_path) -> None:
    result = AgentManager(config, state_dir=tmp_path / "state").run(sample_run)
    out = write_dashboard(result, tmp_path / "dash" / "index.html")
    assert out.is_file()
    content = out.read_text(encoding="utf-8")
    assert "Trading-MAMF Operations Dashboard" in content
    assert "Agent Operations Center" in content
