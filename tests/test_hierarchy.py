from __future__ import annotations

import json
from pathlib import Path

import yaml

from mamf.hierarchy import HierarchicalCoordinator
from conftest import ROOT


def _hierarchy_config(tmp_path: Path) -> Path:
    config = {
        "version": "1.0",
        "framework": "trading-mamf",
        "governance": {
            "execution_mode": "recommendation_only",
            "human_approval_required": True,
            "broker_execution_enabled": False,
            "central_state_dir": str(tmp_path / "central_state"),
        },
        "managers": {
            "trading-daily": {
                "role": "domain_manager",
                "config_dir": str(ROOT / "config"),
                "state_dir": str(tmp_path / "daily_state"),
            },
            "trading-round": {
                "role": "domain_manager",
                "config_dir": str(ROOT / "config" / "round"),
                "state_dir": str(tmp_path / "round_state"),
            },
        },
    }
    path = tmp_path / "hierarchy.yaml"
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path


def test_hierarchy_lists_managers_and_runs_pipeline(tmp_path) -> None:
    config_path = _hierarchy_config(tmp_path)
    coordinator = HierarchicalCoordinator(config_path=config_path)
    managers = coordinator.list_managers()
    assert {item["manager_id"] for item in managers} == {"trading-daily", "trading-round"}

    daily_input = json.loads((ROOT / "examples" / "sample_run.json").read_text(encoding="utf-8"))
    round_input = json.loads((ROOT / "examples" / "sample_round.json").read_text(encoding="utf-8"))
    central = coordinator.run_pipeline(
        [
            {"manager_id": "trading-daily", "run_input": daily_input},
            {"manager_id": "trading-round", "run_input": round_input},
        ]
    )
    assert central["central_run_id"] == "HIER-RUN-20261226-001"
    assert central["status"] == "CONDITIONAL"
    assert central["human_approval_required"] is True
    assert central["governance"]["valid"] is True
    assert central["governance"]["broker_execution_enabled"] is False
    assert central["waiting_for_approval"] is True
    assert central["publication_allowed"] is False
    assert len(central["managers"]) == 2
    assert central["managers"][0]["manager_id"] == "trading-daily"
    assert central["managers"][0]["status"] == "READY_FOR_REVIEW"
    assert central["managers"][1]["manager_id"] == "trading-round"
    assert central["managers"][1]["status"] == "CONDITIONAL"
    assert len(central["results"]) == 2
    history = coordinator.history()
    assert len(history) == 3  # two domain runs + one central pipeline record
    assert history[-1]["central_run_id"] == "HIER-RUN-20261226-001"
    assert history[-1]["governance_valid"] is True


def test_hierarchy_single_manager_and_errors(tmp_path) -> None:
    config_path = _hierarchy_config(tmp_path)
    coordinator = HierarchicalCoordinator(config_path=config_path)
    round_input = json.loads((ROOT / "examples" / "sample_round.json").read_text(encoding="utf-8"))
    result = coordinator.run_manager("trading-round", round_input)
    assert result["status"] == "CONDITIONAL"
    assert len(coordinator.history()) == 1
    try:
        coordinator.run_manager("missing-manager", round_input)
        raise AssertionError("expected error")
    except Exception as exc:
        assert "Unknown hierarchy manager" in str(exc)
    try:
        coordinator.run_pipeline([])
        raise AssertionError("expected error")
    except Exception as exc:
        assert "non-empty list" in str(exc)


def test_hierarchy_cli(tmp_path, capsys) -> None:
    from mamf.cli import main

    config_path = _hierarchy_config(tmp_path)
    assert main(["hierarchy", "list", "--config", str(config_path)]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert len(listed["managers"]) == 2

    pipeline_path = tmp_path / "pipeline.json"
    pipeline_path.write_text(
        json.dumps(
            [
                {
                    "manager_id": "trading-round",
                    "input_path": str(ROOT / "examples" / "sample_round.json"),
                }
            ]
        ),
        encoding="utf-8",
    )
    assert main(["hierarchy", "pipeline", str(pipeline_path), "--config", str(config_path)]) == 0
    central = json.loads(capsys.readouterr().out)
    assert central["managers"][0]["manager_id"] == "trading-round"
    assert main(["hierarchy", "history", "--config", str(config_path)]) == 0
    history = json.loads(capsys.readouterr().out)
    assert history["count"] >= 2
