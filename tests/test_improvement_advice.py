from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from mamf.dashboard import render_dashboard
from mamf.loader import load_config, load_input
from mamf.local_agents import build_live_round_input
from mamf.manager import AgentManager
from mamf.reporting import render_markdown
from conftest import ROOT

ROUND_CONFIG = ROOT / "config" / "round"
DAILY_CONFIG = ROOT / "config"


@pytest.fixture(scope="module")
def live_result(tmp_path_factory) -> dict:
    tmp = tmp_path_factory.mktemp("advice-live")
    config = load_config(ROUND_CONFIG)
    template = load_input(ROOT / "examples" / "sample_round.json")
    live_input = build_live_round_input(
        config,
        template,
        workspace=ROOT.parent,
        artifact_dir=tmp / "live_artifacts",
        run_timestamp=template["run_timestamp"],
    )
    return AgentManager(config, state_dir=tmp / "state").run(live_input)


def _task(result: dict, agent_id: str) -> dict:
    return next(task for task in result["tasks"] if task["agent_id"] == agent_id)


def test_at001_trader_data_freshness_blocks_eligibility(live_result: dict) -> None:
    trader = _task(live_result, "trader-expert")
    result_obj = trader["agent_result"]
    assert result_obj["investment_eligibility"] == "BLOCKED"
    assert result_obj["data_freshness"]["status"] == "FAIL"
    assert result_obj["data_freshness"]["age_hours"] == pytest.approx(205.0, abs=0.2)
    assert result_obj["data_freshness"]["max_age_hours"] == 48.0
    assert result_obj["data_quality"]["status"] == "DEGRADED"
    assert trader["status"] == "ACCEPTED"
    assert trader["evaluation_verdict"] == "CONDITIONAL"
    assert "STALE_DATA" in trader["evaluation"]["conditions"]
    assert "DATA_QUALITY_DEGRADED" in trader["evaluation"]["conditions"]
    assert trader["agent_result"]["confidence"] <= 0.75
    assert trader["standard_report"]["confidence"]["value"] <= 0.75
    assert any("freshness limit" in issue for issue in trader["issues"])


def test_at002_idr_respects_upstream_blocker(live_result: dict) -> None:
    idr = _task(live_result, "idr-p1")
    assert idr["status"] == "REJECTED"
    assert idr["error"] == "UPSTREAM_BLOCKER_IGNORED"
    assert "UPSTREAM_BLOCKER_IGNORED" in idr["evaluation"]["hard_policy_violations"]
    assert live_result["decision"]["accepted"] is False
    assert live_result["decision"]["rejection_reasons"] == ["UPSTREAM_BLOCKER_IGNORED"]
    conflict = next(item for item in live_result["conflicts"] if item["conflict_id"] == "SYS-001")
    assert conflict["type"] == "UPSTREAM_BLOCKER_IGNORED"
    assert conflict["severity"] == "CRITICAL"


def test_at003_tava_dimensions_and_overall_release_verdict(live_result: dict) -> None:
    tava = _task(live_result, "tava-p1")
    verification = tava["agent_result"]["verification"]
    assert verification["status"] == "FAIL"
    assert verification["overall_release_verdict"] == "FAIL"
    assert verification["calculation_score"] == 100.0
    dimensions = verification["dimensions"]
    assert dimensions["calculation_accuracy"] == "PASS"
    assert dimensions["data_freshness"] == "FAIL"
    assert dimensions["cross_agent_consistency"] == "FAIL"
    assert dimensions["overall_release_verdict"] == "FAIL"
    assert verification["data_age_hours"] == pytest.approx(67.5, abs=0.5)
    assert tava["evaluation_verdict"] == "CONDITIONAL"
    assert "STALE_DATA" in tava["evaluation"]["conditions"]
    assert live_result["verification"]["status"] == "FAIL"
    assert live_result["verification"]["overall_release_verdict"] == "FAIL"
    assert live_result["verification"]["verified"] is False
    assert "TAVA_VERIFICATION_FAILED" in [f["code"] for f in live_result["findings"]]
    conflict = next(item for item in live_result["conflicts"] if item["conflict_id"] == "SYS-001B")
    assert conflict["type"] == "TAVA_FAIL_WITH_ACTIONABLE_DECISION"


def test_at004_publication_requires_human_approval_and_overall_pass(tmp_path) -> None:
    config = load_config(DAILY_CONFIG)
    data = load_input(ROOT / "examples" / "sample_run.json")
    result = AgentManager(config, state_dir=tmp_path / "s1").run(copy.deepcopy(data))
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["publication_allowed"] is False
    assert result["review_allowed"] is True
    assert result["release_status"] == "INTERNAL_REVIEW_ONLY"
    assert "HUMAN_APPROVAL_NOT_RECORDED" in result["publication_block_reasons"]
    assert result["human_approval"]["approved"] is False

    approved = copy.deepcopy(data)
    approved["human_approval"] = {
        "approved": True,
        "approver": "Jane Doe",
        "timestamp": "2026-12-26T11:00:00Z",
        "note": "Approved after review.",
    }
    result_approved = AgentManager(config, state_dir=tmp_path / "s2").run(approved)
    assert result_approved["status"] == "READY_FOR_REVIEW"
    assert result_approved["publication_allowed"] is True
    assert result_approved["release_status"] == "RELEASE_AUTHORIZED"
    assert result_approved["publication_block_reasons"] == []

    round_config = load_config(ROUND_CONFIG)
    round_data = load_input(ROOT / "examples" / "sample_round.json")
    round_data["human_approval"] = {
        "approved": True,
        "approver": "Jane Doe",
        "timestamp": "2026-12-27T11:00:00Z",
    }
    round_result = AgentManager(round_config, state_dir=tmp_path / "s3").run(round_data)
    assert round_result["status"] == "CONDITIONAL"
    assert round_result["publication_allowed"] is False
    assert "OVERALL_STATUS_CONDITIONAL" in round_result["publication_block_reasons"]


def test_at005_macro_coverage_reduces_confidence(live_result: dict) -> None:
    macro = _task(live_result, "global-macro-analysis")
    result_obj = macro["agent_result"]
    coverage = result_obj["country_coverage"]
    assert coverage["required"] == ["US", "EU", "Japan", "China"]
    assert coverage["available"] == ["US"]
    assert coverage["missing"] == ["EU", "Japan", "China"]
    assert coverage["coverage_ratio"] == 0.25
    assert result_obj["data_quality"]["status"] == "DEGRADED"
    assert macro["agent_result"]["confidence"] < 0.7
    assert macro["standard_report"]["confidence"]["value"] < 0.7
    assert macro["evaluation_verdict"] == "CONDITIONAL"
    assert "DATA_QUALITY_DEGRADED" in macro["evaluation"]["conditions"]
    assert any("country coverage" in issue.lower() for issue in macro["issues"])
    assert any(
        "country coverage" in str(f.get("statement", "")).lower()
        for f in result_obj.get("findings") or []
    )
    assert "DATA_QUALITY_DEGRADED" in live_result["conditions"]


def test_at006_improvement_center_matches_open_issues(tmp_path) -> None:
    config = load_config(ROUND_CONFIG)
    data = load_input(ROOT / "examples" / "sample_round.json")
    result = AgentManager(config, state_dir=tmp_path).run(data)
    assert len(result["issues"]) == 3
    assert len(result["improvement_tasks"]) == 3
    center = result["improvement_center"]
    assert center["open_count"] == 3
    assert len(center["open_items"]) == 3
    assert len(center["records"]) == 3
    assert len(center["round_improvement_tasks"]) == 3
    assert center["pipeline"]["awaiting_approval"] == 3
    for record in center["records"]:
        assert record["source"] == "round_improvement_task"
        assert record["status"] == "PENDING_APPROVAL"
        assert record["issue_id"]
        assert record["proposed_solution"]
        assert record["acceptance_criteria"]
        assert record["regression_tests"]


def test_at007_configured_skills_not_reported_as_executed(live_result: dict) -> None:
    macro = _task(live_result, "global-macro-analysis")
    assert "liquidity-analysis" in macro["skills"]
    assert "geopolitical-risk-review" in macro["skills"]
    executed = [
        item["skill_id"]
        for item in macro["skill_executions"]
        if item.get("invocation_status") == "EXECUTED"
    ]
    assert executed == ["macro-cross-asset-analysis", "global-macro-coverage-audit"]
    assert "liquidity-analysis" not in executed
    assert "geopolitical-risk-review" not in executed
    assert macro["agent_result"]["skills_used"]
    executed_reported = [
        item["skill_id"] if isinstance(item, dict) else item
        for item in macro["agent_result"]["skills_used"]
    ]
    assert executed_reported == executed


def test_at008_missing_token_usage_marks_efficiency_incomplete(live_result: dict) -> None:
    missing_metrics_tasks = [
        task
        for task in live_result["tasks"]
        if task.get("evaluation") and task.get("efficiency_incomplete")
    ]
    assert missing_metrics_tasks
    for task in missing_metrics_tasks:
        assert task["evaluation"]["efficiency_incomplete"] is True
        assert any(
            finding["code"] == "MISSING_EXECUTION_METRICS"
            for finding in task["evaluation"]["findings"]
        )
    assert any(
        finding["code"] == "MISSING_EXECUTION_METRICS"
        for finding in live_result["findings"]
    )
    html = render_dashboard(live_result)
    assert "incomplete" in html
    assert "Execution acceptance" in html
    assert "Domain quality" in html
    assert "Governance verdict" in html


def test_at009_quality_scores_are_separate(tmp_path) -> None:
    config = load_config(ROUND_CONFIG)
    data = load_input(ROOT / "examples" / "sample_round.json")
    result = AgentManager(config, state_dir=tmp_path).run(data)
    scorecards = result["quality_scorecards"]
    assert scorecards["global-macro-analysis"]["execution_acceptance_score"] == 100.0
    assert scorecards["global-macro-analysis"]["domain_quality_score"] == 82
    assert scorecards["global-macro-analysis"]["governance_verdict"] == "PASS"
    assert scorecards["trader-expert"]["domain_quality_score"] == 74
    assert scorecards["idr-p1"]["domain_quality_score"] == 86
    assert scorecards["tava-p1"]["domain_quality_score"] == 85
    assert result["metrics"]["execution_acceptance_average"] == 100.0
    assert result["metrics"]["domain_quality_average"] == pytest.approx(82.2, abs=0.1)
    assert result["metrics"]["governance_pass_rate"] is not None
    assert "quality_score_definitions" in result["metrics"]
    html = render_dashboard(result)
    for label in ("Execution acceptance", "Domain quality", "Governance verdict", "Execution acceptance average", "Domain quality average"):
        assert label in html
    markdown = render_markdown(result)
    assert "Execution acceptance" in markdown
    assert "Domain quality" in markdown
    assert "Governance verdict" in markdown
    assert "99.75" not in markdown


def test_at010_stale_previous_round_output_rejected(tmp_path) -> None:
    config = load_config(ROUND_CONFIG)
    data = load_input(ROOT / "examples" / "sample_round.json")
    first = AgentManager(config, state_dir=tmp_path).run(copy.deepcopy(data))
    assert first["status"] == "CONDITIONAL"
    stale_input = copy.deepcopy(data)
    stale_input["run_timestamp"] = "2026-12-30T10:00:00Z"
    stale = AgentManager(config, state_dir=tmp_path).run(stale_input)
    macro = _task(stale, "global-macro-analysis")
    assert macro["status"] == "BLOCKED"
    assert macro["error"] == "STALE_STORED_OUTPUT"
    assert stale["status"] == "BLOCKED"
    assert stale["publication_allowed"] is False
    assert any(
        finding["code"] == "STALE_STORED_OUTPUT"
        for finding in stale["findings"]
    )
