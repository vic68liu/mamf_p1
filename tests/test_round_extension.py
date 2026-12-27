from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from mamf.comparison import benchmark_versions, compare_rounds, compute_trends
from mamf.errors import AuditError
from mamf.event_store import EventStore
from mamf.loader import load_config
from mamf.manager import AgentManager
from mamf.round_store import RoundStore, build_round_snapshot, snapshot_hash
from mamf.util import sha256_data

from conftest import ROOT

ROUND_CONFIG_DIR = ROOT / "config" / "round"
ROUND_SAMPLE = ROOT / "examples" / "sample_round.json"


def _round_config() -> dict:
    return load_config(ROUND_CONFIG_DIR)


def _round_input() -> dict:
    return copy.deepcopy(json.loads(ROUND_SAMPLE.read_text(encoding="utf-8")))


def _run_round(config: dict, data: dict, state_dir: Path) -> dict:
    return AgentManager(config, state_dir=state_dir).run(data)


def _task(result: dict, agent_id: str) -> dict:
    return next(task for task in result["tasks"] if task["agent_id"] == agent_id)


def _change_round_id(data: dict, round_id: str, date: str) -> dict:
    updated = copy.deepcopy(data)
    updated["run_id"] = round_id
    updated["idempotency_key"] = round_id
    updated["run_timestamp"] = f"{date}T10:00:00Z"
    updated["market_date"] = date
    updated["as_of"] = f"{date}T00:00:00Z"
    return updated


def _second_round_input() -> dict:
    data = _change_round_id(_round_input(), "TR-20261228-001", "2026-12-28")
    tava = data["agent_results"]["tava-p1"]
    tava["result"]["verification"]["status"] = "PASS"
    tava["result"]["verification"]["score"] = 93.0
    tava["result"]["summary"] = "Independent verification passed after data-freshness qualification."
    tava["issues"] = []
    tava["result"]["findings"][1]["statement"] = "Stale indicator remains qualified and acceptable for release."
    evaluator = data["agent_results"]["self-reinforcement-evaluator"]
    evaluations = evaluator["result"]["agent_evaluations"]
    for evaluation in evaluations:
        if evaluation["agent_id"] == "tava-p1":
            evaluation["weaknesses"] = []
            evaluation["improvement_suggestions"] = []
    management = data["agent_results"]["management-agent"]
    management["result"]["improvement_tasks"] = [
        item
        for item in management["result"]["improvement_tasks"]
        if item["agent_id"] != "tava-p1"
    ]
    return data


def test_round_workflow_runs_all_agents_and_consolidates(tmp_path) -> None:
    config = _round_config()
    data = _round_input()
    result = _run_round(config, data, tmp_path)
    assert result["workflow_id"] == "trading-analysis-round"
    assert result["status"] == "CONDITIONAL"
    assert result["publication_allowed"] is False
    assert result["review_allowed"] is True
    assert "OVERALL_STATUS_CONDITIONAL" in result["publication_block_reasons"]
    assert result["human_approval_required"] is True
    assert result["waiting_for_approval"] is True
    assert result["next_round_approval_required"] is True
    assert len(result["tasks"]) == 6
    assert [task["agent_id"] for task in result["tasks"]] == [
        "global-macro-analysis",
        "trader-expert",
        "idr-p1",
        "tava-p1",
        "self-reinforcement-evaluator",
        "management-agent",
    ]
    assert all(task["status"] == "ACCEPTED" for task in result["tasks"])
    assert all(task["execution_status"] == "success" for task in result["tasks"])
    assert result["verification"]["status"] == "CONDITIONAL"
    assert result["verification"]["human_review_required"] is True
    assert result["decision"]["action"] == "BUY"
    assert result["decision"]["accepted"] is True
    assert result["research_report"]["accepted"] is True
    assert result["next_round_proposal"]["requires_human_approval"] is True
    assert "Re-run macro analysis using updated market data." in result["next_round_proposal"]["proposed_actions"]
    assert len(result["issues"]) == 3
    assert len(result["improvement_tasks"]) == 3
    assert result["improvement_center"]["open_count"] == 3
    assert len(result["improvement_center"]["round_improvement_tasks"]) == 3
    assert result["improvement_center"]["pipeline"]["awaiting_approval"] == 3
    assert {task["agent_id"] for task in result["improvement_tasks"]} == {
        "global-macro-analysis",
        "trader-expert",
        "tava-p1",
    }
    issue_map = {issue["issue_id"]: issue for issue in result["issues"]}
    for task in result["improvement_tasks"]:
        assert task["issue_id"] in issue_map
        assert task["issue_id"] in task["linked_issue_ids"]
        assert task["linked_issue_ids"] == [task["issue_id"]]
        assert task["approval_status"] == "AWAITING_HUMAN_APPROVAL"
        assert task["priority"] in {"P1", "P2", "P3"}
        assert task["problem"]
        assert task["evidence"]
        assert task["root_cause"]
        assert task["proposed_change"]
        assert task["acceptance_criteria"]
        assert task["regression_tests"]
        assert task["expected_improvement"]
    assert result["round_info"]["round_number"] == 1
    assert result["round_history"]["total_rounds"] == 1
    assert result["round_history"]["rounds"][0]["is_current"] is True
    assert result["metadata"]["invariants_valid"] is True


def test_four_core_agents_are_triggered_strictly_sequentially(tmp_path) -> None:
    config = _round_config()
    data = _round_input()
    result = _run_round(config, data, tmp_path)
    expected_chain = [
        "global-macro-analysis",
        "trader-expert",
        "idr-p1",
        "tava-p1",
        "self-reinforcement-evaluator",
        "management-agent",
    ]
    tasks = result["tasks"]
    assert [task["agent_id"] for task in tasks] == expected_chain
    assert tasks[0]["dependencies"] == []
    expected_dependencies = {
        "global-macro-analysis": [],
        "trader-expert": ["global-macro-analysis"],
        "idr-p1": ["trader-expert"],
        "tava-p1": ["trader-expert"],
        "self-reinforcement-evaluator": ["tava-p1"],
        "management-agent": ["self-reinforcement-evaluator", "idr-p1"],
    }
    for agent_id in expected_chain:
        assert _task(result, agent_id)["dependencies"] == expected_dependencies[agent_id]

    events = EventStore(tmp_path).events
    started = [
        event["agent_id"]
        for event in events
        if event["event_type"] == "TASK_STARTED"
        and event["agent_id"] in expected_chain[:4]
    ]
    assert started == expected_chain[:4]
    accepted = [
        event["agent_id"]
        for event in events
        if event["event_type"] == "TASK_ACCEPTED"
        and event["agent_id"] in expected_chain[:4]
    ]
    assert accepted == expected_chain[:4]
    started_times = [
        event["timestamp"]
        for event in events
        if event["event_type"] == "TASK_STARTED"
        and event["agent_id"] in expected_chain[:4]
    ]
    assert started_times == sorted(started_times)
    assert len(set(started_times)) == 4
    # The next core Agent is assigned only after the previous core Agent completed.
    for previous, current in zip(expected_chain[:3], expected_chain[1:4]):
        previous_accepted = next(
            index
            for index, event in enumerate(events)
            if event["event_type"] == "TASK_ACCEPTED" and event["agent_id"] == previous
        )
        current_assigned = next(
            index
            for index, event in enumerate(events)
            if event["event_type"] == "TASK_ASSIGNED" and event["agent_id"] == current
        )
        assert previous_accepted < current_assigned

    # A failure in the second Agent blocks IDR_P1, TAVA_P1 and everything downstream.
    failed = _round_input()
    failed["agent_results"]["trader-expert"]["execution_status"] = "failed"
    blocked_result = _run_round(config, failed, tmp_path / "state_blocked")
    for agent_id in ("idr-p1", "tava-p1", "self-reinforcement-evaluator", "management-agent"):
        task = _task(blocked_result, agent_id)
        assert task["status"] == "BLOCKED"
        assert task["error"] == "DEPENDENCY_FAILED"
    assert blocked_result["status"] == "BLOCKED"
    assert blocked_result["publication_allowed"] is False


def test_standard_reports_skills_and_provenance_are_captured(tmp_path) -> None:
    config = _round_config()
    data = _round_input()
    data["agent_results"]["global-macro-analysis"]["skills_used"] = [
        {"skill_id": "macro-cross-asset-analysis", "skill_version": "1.2.0", "invocation_status": "EXECUTED"},
        {"skill_id": "liquidity-analysis", "invocation_status": "SELECTED"},
    ]
    result = _run_round(config, data, tmp_path)
    macro = _task(result, "global-macro-analysis")
    assert macro["standard_report"]["model"] == "macro-v1.2"
    assert macro["model"] == "macro-v1.2"
    assert macro["prompt_version"] == "1.2.0"
    assert macro["execution_status"] == "success"
    assert macro["started_at"] == "2026-12-27T10:00:00+00:00"
    assert macro["completed_at"] == "2026-12-27T10:00:42+00:00"
    assert macro["input_refs"] == ["inputs/market-snapshot.json"]
    statuses = {
        item["skill_id"]: item["invocation_status"]
        for item in macro["skill_executions"]
    }
    assert statuses == {
        "macro-cross-asset-analysis": "EXECUTED",
        "liquidity-analysis": "SELECTED",
    }
    # Available registry skills are not logged as executed unless actually invoked.
    assert "geopolitical-risk-review" not in statuses

    store = RoundStore(tmp_path)
    snapshot = store.load_round("TR-20261227-001")
    assert len(snapshot["agent_executions"]) == 6
    assert len(snapshot["agent_outputs"]) == 6
    assert len(snapshot["evaluation_results"]) == 6
    assert len(snapshot["skill_executions"]) >= 6
    assert len(snapshot["agent_issues"]) == 3
    assert len(snapshot["improvement_tasks"]) == 3
    assert snapshot["approval_records"]
    macro_execution = next(
        item for item in snapshot["agent_executions"] if item["agent_id"] == "global-macro-analysis"
    )
    assert macro_execution["skills_executed"] == ["macro-cross-asset-analysis"]
    assert macro_execution["prompt_version"] == "1.2.0"
    assert macro_execution["model_name"] == "macro-v1.2"
    assert macro_execution["input_hash"]
    assert macro_execution["output_hash"]
    assert snapshot["market_data"]["inputs_hash"] == result["metadata"]["inputs_hash"]
    assert "inputs/market-snapshot.json" in snapshot["market_data"]["inputs"]
    assert snapshot["configuration"]["evaluation_policy"]
    assert snapshot["evaluation_results"][0]["evaluator_version"] == "1.0.0"
    assert snapshot["content_hash"] == snapshot_hash(snapshot)


def test_standard_report_contract_validation_and_failure(tmp_path) -> None:
    config = _round_config()

    invalid = _round_input()
    invalid["agent_results"]["trader-expert"].pop("confidence")
    result_invalid = _run_round(config, invalid, tmp_path / "state1")
    trader = _task(result_invalid, "trader-expert")
    assert trader["status"] == "REJECTED"
    assert trader["error"] == "RESULT_SCHEMA_INVALID"
    assert "RESULT_SCHEMA_INVALID" in [f["code"] for f in result_invalid["findings"]]
    assert result_invalid["status"] == "BLOCKED"
    assert result_invalid["publication_allowed"] is False

    failed = _round_input()
    failed["agent_results"]["global-macro-analysis"]["execution_status"] = "failed"
    result_failed = _run_round(config, failed, tmp_path / "state2")
    macro = _task(result_failed, "global-macro-analysis")
    assert macro["status"] == "FAILED"
    assert macro["error"] == "AGENT_REPORTED_FAILURE"
    assert _task(result_failed, "trader-expert")["status"] == "BLOCKED"
    assert result_failed["status"] == "BLOCKED"
    assert result_failed["publication_allowed"] is False

    partial = _round_input()
    partial["agent_results"]["trader-expert"]["execution_status"] = "partial"
    result_partial = _run_round(config, partial, tmp_path / "state3")
    trader_partial = _task(result_partial, "trader-expert")
    assert trader_partial["status"] == "ACCEPTED"
    assert trader_partial["evaluation_verdict"] == "CONDITIONAL"
    assert "DATA_QUALITY_DEGRADED" in trader_partial["evaluation"]["conditions"]
    assert result_partial["status"] == "CONDITIONAL"


def test_human_approval_and_next_round_gate(tmp_path) -> None:
    config = _round_config()
    data = _round_input()
    result = _run_round(config, data, tmp_path)
    assert result["human_approval"]["approved"] is False
    assert result["human_approval"]["required"] is True
    assert result["waiting_for_approval"] is True
    snapshot = RoundStore(tmp_path).load_round("TR-20261227-001")
    assert snapshot["approval_records"][0]["status"] == "PENDING"

    approved_data = _round_input()
    approved_data["run_id"] = "TR-20261227-002"
    approved_data["idempotency_key"] = "TR-20261227-002"
    approved_data["human_approval"] = {
        "approved": True,
        "approver": "Jane Doe",
        "timestamp": "2026-12-27T11:00:00Z",
        "note": "Approved for release and next round.",
    }
    approved = _run_round(config, approved_data, tmp_path)
    assert approved["human_approval"]["approved"] is True
    assert approved["human_approval"]["approver"] == "Jane Doe"
    approved_snapshot = RoundStore(tmp_path).load_round("TR-20261227-002")
    assert any(
        record["approval_type"] == "round_release_or_action"
        and record["status"] == "APPROVED"
        and record["approver"] == "Jane Doe"
        for record in approved_snapshot["approval_records"]
    )


def test_round_history_is_immutable_and_reconstructable(tmp_path) -> None:
    config = _round_config()
    data = _round_input()
    result = _run_round(config, data, tmp_path)
    store = RoundStore(tmp_path)
    index_path = store.index_path
    assert index_path.is_file()
    lines_after_first = index_path.read_text(encoding="utf-8").splitlines()
    snapshot_file = store.snapshots_dir / "TR-20261227-001.json"
    assert snapshot_file.is_file()
    original_bytes = snapshot_file.read_bytes()

    reconstructed = store.reconstruct_round("TR-20261227-001")
    assert reconstructed == result

    # Idempotent rerun reuses accepted outputs and does not add a new snapshot.
    duplicate = _run_round(config, data, tmp_path)
    assert duplicate == result
    assert len(index_path.read_text(encoding="utf-8").splitlines()) == len(lines_after_first)

    # A correction for the same round id creates a new immutable revision instead of overwriting.
    snapshot = store.load_round("TR-20261227-001")
    modified = copy.deepcopy(snapshot)
    modified["summary"]["note"] = "corrected summary"
    outcome = store.save_snapshot(modified)
    assert outcome["saved"] is True
    assert outcome["revision"] == 2
    assert snapshot_file.read_bytes() == original_bytes
    assert len(store.list_rounds()) == 1
    assert store.load_round("TR-20261227-001")["summary"]["note"] == "corrected summary"

    # Tampered snapshots fail integrity verification on reconstruction.
    tampered_path = store.snapshots_dir / outcome["snapshot_file"]
    tampered = json.loads(tampered_path.read_text(encoding="utf-8"))
    tampered["summary"]["note"] = "tampered"
    tampered_path.write_text(json.dumps(tampered, indent=2), encoding="utf-8")
    with pytest.raises(AuditError, match="integrity"):
        store.reconstruct_round("TR-20261227-001")


def test_round_comparison_operational_controlled_and_bug_tracking(tmp_path) -> None:
    config = _round_config()
    state = tmp_path / "state"
    first_input = _round_input()
    first = _run_round(config, first_input, state)
    second_input = _second_round_input()
    second = _run_round(config, second_input, state)
    store = RoundStore(state)
    base_snapshot = store.load_round("TR-20261227-001")
    target_snapshot = store.load_round("TR-20261228-001")

    comparison = compare_rounds(base_snapshot, target_snapshot)
    assert comparison["base_round_id"] == "TR-20261227-001"
    assert comparison["target_round_id"] == "TR-20261228-001"
    operational = comparison["operational_comparison"]
    assert operational["base"]["tava_status"] == "CONDITIONAL"
    assert operational["target"]["tava_status"] == "PASS"
    assert operational["delta"]["findings"] == -1
    assert operational["delta"]["issues"] == -1
    assert operational["delta"]["improvement_tasks"] == -1
    controlled = comparison["controlled_quality_comparison"]
    assert controlled["eligible"] is True
    assert all(controlled["checks"].values()) is True
    assert controlled["interpretation"] == "controlled_quality_comparison"
    issue_tracking = comparison["issue_tracking"]
    assert len(issue_tracking["resolved"]) == 1
    assert len(issue_tracking["persisting"]) == 2
    assert issue_tracking["new"] == []
    improvement_tracking = comparison["improvement_tracking"]
    assert len(improvement_tracking["resolved_tasks"]) == 1
    assert len(improvement_tracking["persisting_tasks"]) == 2
    assert len(improvement_tracking["new_tasks"]) == 0
    assert len(improvement_tracking["linked_issues"]) == 2
    assert len(comparison["agent_comparison"]) == 6

    # Embedded comparison matches history metadata in the archived result.
    assert second["round_history"]["previous_round_id"] == "TR-20261227-001"
    assert second["round_history"]["comparison_with_previous"]["base_round_id"] == "TR-20261227-001"

    # Changing the market-data snapshot makes only operational comparison valid.
    third_input = _change_round_id(_round_input(), "TR-20261229-001", "2026-12-29")
    third_input["inputs"]["inputs/market-snapshot.json"]["indicators"]["global_growth"] = "slowing"
    _run_round(config, third_input, state)
    third_snapshot = store.load_round("TR-20261229-001")
    caveated = compare_rounds(base_snapshot, third_snapshot)
    assert caveated["controlled_quality_comparison"]["eligible"] is False
    assert caveated["controlled_quality_comparison"]["checks"]["same_market_data"] is False
    assert any("Market data snapshot" in reason for reason in caveated["controlled_quality_comparison"]["reasons"])

    trends = compute_trends([base_snapshot, target_snapshot, third_snapshot])
    assert [round_entry["round_id"] for round_entry in trends["rounds"]] == [
        "TR-20261227-001",
        "TR-20261228-001",
        "TR-20261229-001",
    ]
    assert [point["round_number"] for point in trends["agents"]["global-macro-analysis"]["trend"]] == [1, 2, 3]


def test_benchmark_agent_version_against_historical_baseline(tmp_path) -> None:
    config = _round_config()
    state = tmp_path / "state"
    baseline_input = _round_input()
    _run_round(config, baseline_input, state)

    candidate_config = copy.deepcopy(config)
    trader_agent = next(
        agent for agent in candidate_config["agents"]["agents"] if agent["id"] == "trader-expert"
    )
    trader_agent["version"] = "1.1.0"
    trader_agent["prompt_version"] = "1.1.0"
    trader_agent["model_config_ref"] = "trader-v1.1"
    candidate_input = _second_round_input()
    candidate_input["run_id"] = "TR-20261228-002"
    candidate_input["idempotency_key"] = "TR-20261228-002"
    candidate_report = candidate_input["agent_results"]["trader-expert"]
    candidate_report["agent_version"] = "1.1.0"
    candidate_report["model"] = "trader-v1.1"
    candidate_report["prompt_version"] = "1.1.0"
    _run_round(candidate_config, candidate_input, state)

    store = RoundStore(state)
    baseline = store.load_round("TR-20261227-001")
    candidate = store.load_round("TR-20261228-002")
    outcome = benchmark_versions(baseline, candidate)
    assert outcome["controlled_eligible"] is True
    assert outcome["baseline_round_id"] == "TR-20261227-001"
    assert outcome["candidate_round_id"] == "TR-20261228-002"
    trader_row = next(
        row for row in outcome["agent_benchmarks"] if row["agent_id"] == "trader-expert"
    )
    assert trader_row["baseline_version"] == "1.0.0"
    assert trader_row["candidate_version"] == "1.1.0"
    assert trader_row["baseline_prompt_version"] == "1.0.0"
    assert trader_row["candidate_prompt_version"] == "1.1.0"


def test_history_export_import_and_backup_restore(tmp_path) -> None:
    config = _round_config()
    state = tmp_path / "state"
    first = _run_round(config, _round_input(), state)
    second = _run_round(config, _second_round_input(), state)
    store = RoundStore(state)
    export_path = tmp_path / "history_export.jsonl"
    export_info = store.export_jsonl(export_path)
    assert export_info["rounds_exported"] == 2
    lines = [
        json.loads(line)
        for line in export_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    record_types = {line["record_type"] for line in lines}
    for expected in (
        "analysis_round",
        "agent_execution",
        "skill_execution",
        "evaluation_result",
        "agent_output",
        "agent_input_reference",
        "agent_issue",
        "improvement_task",
        "approval_record",
        "round_snapshot",
    ):
        assert expected in record_types

    restored_state = tmp_path / "imported"
    imported_store = RoundStore(restored_state)
    import_info = imported_store.import_jsonl(export_path)
    assert import_info["rounds_imported"] == 2
    assert [entry["round_id"] for entry in imported_store.list_rounds()] == [
        "TR-20261227-001",
        "TR-20261228-001",
    ]
    assert imported_store.reconstruct_round("TR-20261227-001") == first
    assert imported_store.reconstruct_round("TR-20261228-001") == second

    archive_path = tmp_path / "history_backup.zip"
    backup_info = store.backup_zip(archive_path)
    assert backup_info["path"] == str(archive_path)
    assert archive_path.is_file()
    backup_state = tmp_path / "restored_backup"
    restore_info = RoundStore.restore_zip(archive_path, backup_state)
    assert restore_info["files_restored"] >= 3
    restored_store = RoundStore(backup_state)
    assert [entry["round_id"] for entry in restored_store.list_rounds()] == [
        "TR-20261227-001",
        "TR-20261228-001",
    ]
    assert restored_store.reconstruct_round("TR-20261228-001") == second


def test_round_history_dashboard_shows_comparison_and_trends(tmp_path) -> None:
    from mamf.dashboard import render_dashboard

    config = _round_config()
    state = tmp_path / "state"
    _run_round(config, _round_input(), state)
    second = _run_round(config, _second_round_input(), state)
    html = render_dashboard(second)
    for label in (
        "Round History",
        "Round Detail",
        "Round Comparison",
        "Agent Performance Trends",
        "Version Comparison",
        "Improvement Tracking",
        "Next Round Proposal",
        "Round Improvement Tasks",
        "Detected Issues",
        "Skills executed",
        "TR-20261227-001",
        "TR-20261228-001",
        "Controlled comparison eligible",
        "Issue Tracking",
        "New issues",
        "Resolved issues",
        "Persisting issues",
        "Global Macro Cross-Asset Intelligence Agent",
        "Trader Expert Agent",
        "Self-Reinforcement Learning Evaluator",
    ):
        assert label in html
    assert "http://" not in html
    assert "https://" not in html


def test_round_cli_and_history_cli(tmp_path, capsys) -> None:
    from mamf.cli import main

    state = tmp_path / "state"
    out = tmp_path / "out"
    code = main(
        [
            "round",
            str(ROUND_SAMPLE),
            "--output-dir",
            str(out),
            "--state-dir",
            str(state),
            "--dashboard",
            "--quiet",
        ]
    )
    assert code == 0
    result = json.loads((out / "mamf_result.json").read_text(encoding="utf-8"))
    assert result["status"] == "CONDITIONAL"
    assert (out / "dashboard.html").is_file()
    assert "Round History" in (out / "dashboard.html").read_text(encoding="utf-8")

    second_path = tmp_path / "second_round.json"
    second_path.write_text(json.dumps(_second_round_input()), encoding="utf-8")
    code = main(
        [
            "start-round",
            str(second_path),
            "--output-dir",
            str(tmp_path / "out2"),
            "--state-dir",
            str(state),
            "--quiet",
        ]
    )
    assert code == 0

    for argv in (
        ["history", "list", "--state-dir", str(state)],
        ["rounds", "list", "--state-dir", str(state)],
        ["history", "show", "TR-20261227-001", "--state-dir", str(state), "--reconstruct"],
        ["history", "compare", "TR-20261227-001", "TR-20261228-001", "--state-dir", str(state)],
        ["history", "trends", "--state-dir", str(state)],
        ["history", "benchmark", "TR-20261227-001", "TR-20261228-001", "--state-dir", str(state)],
    ):
        capsys.readouterr()
        assert main(argv) == 0
        payload = json.loads(capsys.readouterr().out)
        assert payload

    capsys.readouterr()
    export_path = tmp_path / "cli_export.jsonl"
    archive_path = tmp_path / "cli_backup.zip"
    restored_state = tmp_path / "cli_restored"
    assert main(["history", "export", "--state-dir", str(state), "--out", str(export_path)]) == 0
    assert json.loads(capsys.readouterr().out)["rounds_exported"] == 2
    assert main(["history", "backup", "--state-dir", str(state), "--out", str(archive_path)]) == 0
    capsys.readouterr()
    assert main(
        ["history", "restore", str(archive_path), "--state-dir", str(restored_state)]
    ) == 0
    capsys.readouterr()
    assert main(["history", "list", "--state-dir", str(restored_state)]) == 0
    assert json.loads(capsys.readouterr().out)["count"] == 2
    assert main(
        ["history", "import", str(export_path), "--state-dir", str(tmp_path / "cli_imported")]
    ) == 0
    assert json.loads(capsys.readouterr().out)["rounds_imported"] == 2


def test_postgres_schema_and_agent_report_schema(tmp_path) -> None:
    schema_sql = (ROOT / "sql" / "postgresql_schema.sql").read_text(encoding="utf-8")
    for table in (
        "analysis_round",
        "agent_registry",
        "agent_execution",
        "agent_task",
        "agent_input_reference",
        "agent_output",
        "skill_execution",
        "evaluation_result",
        "agent_issue",
        "improvement_task",
        "agent_version",
        "approval_record",
        "round_comparison",
        "agent_comparison",
    ):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in schema_sql
    report_schema = json.loads(
        (ROOT / "schemas" / "agent-report.schema.json").read_text(encoding="utf-8")
    )
    for field in (
        "agent_id",
        "agent_version",
        "model",
        "prompt_version",
        "skills_used",
        "workflow_id",
        "input_refs",
        "execution_status",
        "result",
        "advice",
        "confidence",
        "limitations",
        "issues",
        "improvement_suggestions",
        "evidence_refs",
        "started_at",
        "completed_at",
    ):
        assert field in report_schema["required"]
