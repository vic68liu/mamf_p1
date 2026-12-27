from __future__ import annotations

import json
from pathlib import Path

from mamf.cli import main
from conftest import ROOT

ROUND_SAMPLE = ROOT / "examples" / "sample_round.json"


def test_live_round_invokes_four_local_projects_sequentially(tmp_path, capsys) -> None:
    out = tmp_path / "out"
    state = tmp_path / "state"
    code = main(
        [
            "round",
            str(ROUND_SAMPLE),
            "--live",
            "--workspace",
            str(ROOT.parent),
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
    assert result["metadata"]["live_mode"] is True
    integrations = result["metadata"]["live_integrations"]
    assert [item["agent_id"] for item in integrations] == [
        "global-macro-analysis",
        "trader-expert",
        "idr-p1",
        "tava-p1",
    ]
    assert all(item["exit_code"] == 0 for item in integrations)
    assert all(item["duration_ms"] >= 1 for item in integrations)
    assert {item["project"] for item in integrations} == {
        "global-macrocross-asset-intellegence-agent",
        "trader-expert-agent",
        "idr_p1",
        "tava_p1",
    }
    assert result["status"] in {"READY_FOR_REVIEW", "CONDITIONAL"}
    assert result["publication_allowed"] is True
    assert result["waiting_for_approval"] is True
    assert [task["agent_id"] for task in result["tasks"]] == [
        "global-macro-analysis",
        "trader-expert",
        "idr-p1",
        "tava-p1",
        "self-reinforcement-evaluator",
        "management-agent",
    ]
    assert all(task["status"] == "ACCEPTED" for task in result["tasks"])
    for task in result["tasks"]:
        assert task["evaluation"]["score"] >= 70
        assert task["standard_report"] is not None
    assert result["verification"]["status"] in {"PASS", "CONDITIONAL"}
    assert result["decision"] is not None
    assert result["next_round_proposal"] is not None
    assert result["round_history"]["total_rounds"] == 1

    artifact_root = out / "live_artifacts"
    expected_artifacts = [
        artifact_root / "global-macro-analysis" / "macro_decision.json",
        artifact_root / "trader-expert" / "trader_result.json",
        artifact_root / "trader-expert" / "trader_report.md",
        artifact_root / "idr-p1" / "decision_result.json",
        artifact_root / "idr-p1" / "decision_report.md",
        artifact_root / "tava-p1" / "verification_result.json",
        artifact_root / "tava-p1" / "verification_report.md",
    ]
    for artifact in expected_artifacts:
        assert artifact.is_file(), f"missing live artifact: {artifact}"
    dashboard = out / "dashboard.html"
    assert dashboard.is_file()
    html = dashboard.read_text(encoding="utf-8")
    for label in (
        "Round History",
        "Agent Center",
        "Skills executed",
        "Next Round Proposal",
        "Round Improvement Tasks",
        "Audit &amp; Governance",
    ):
        assert label in html
    capsys.readouterr()
