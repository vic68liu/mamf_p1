from __future__ import annotations

import json
import threading
from pathlib import Path

from mamf.round_store import RoundStore
from mamf.scheduler import RoundScheduler
from conftest import ROOT

SAMPLE_ROUND = ROOT / "examples" / "sample_round.json"


def test_scheduler_runs_bounded_iterations(tmp_path) -> None:
    scheduler = RoundScheduler(
        input_path=SAMPLE_ROUND,
        config_dir=ROOT / "config" / "round",
        state_dir=tmp_path / "state",
        output_dir=tmp_path / "reports",
        interval_seconds=0,
        dashboard=True,
    )
    results = scheduler.run(max_iterations=2)
    assert len(results) == 2
    assert [result["run_id"] for result in results] == [
        "TR-20261227-001",
        "TR-20261227-001-R02",
    ]
    store = RoundStore(tmp_path / "state")
    rounds = store.list_rounds()
    assert [entry["round_id"] for entry in rounds] == [
        "TR-20261227-001",
        "TR-20261227-001-R02",
    ]
    for result in results:
        out_dir = tmp_path / "reports" / result["run_id"]
        assert (out_dir / "mamf_result.json").is_file()
        assert (out_dir / "mamf_report.md").is_file()
        assert (out_dir / "dashboard.html").is_file()
        assert store.reconstruct_round(result["run_id"]) == result
    assert results[1]["round_history"]["total_rounds"] == 2
    assert results[1]["round_history"]["comparison_with_previous"]["base_round_id"] == "TR-20261227-001"
    assert not scheduler.lock_path.exists()


def test_scheduler_stops_on_event(tmp_path) -> None:
    stop = threading.Event()
    stop.set()
    scheduler = RoundScheduler(
        input_path=SAMPLE_ROUND,
        config_dir=ROOT / "config" / "round",
        state_dir=tmp_path / "state",
        output_dir=tmp_path / "reports",
        stop_event=stop,
    )
    results = scheduler.run(max_iterations=0)
    assert results == []
    assert not scheduler.lock_path.exists()


def test_scheduler_cli(tmp_path, capsys) -> None:
    from mamf.cli import main

    code = main(
        [
            "schedule",
            str(SAMPLE_ROUND),
            "--config-dir",
            str(ROOT / "config" / "round"),
            "--state-dir",
            str(tmp_path / "state"),
            "--output-dir",
            str(tmp_path / "reports"),
            "--iterations",
            "2",
            "--interval",
            "0",
            "--dashboard",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    lines = [line for line in captured.out.splitlines() if line.strip()]
    assert len(lines) == 2
    assert "CONDITIONAL" in lines[0]
    assert "-R02" in lines[1]
    assert len(RoundStore(tmp_path / "state").list_rounds()) == 2
