from __future__ import annotations

import copy
import json

import pytest

from mamf.cli import main


def _write(path, data) -> str:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return str(path)


def test_cli_run_dashboard_and_artifacts(config, sample_path, tmp_path, capsys) -> None:
    out = tmp_path / "reports"
    state = tmp_path / "state"
    code = main(
        [
            "run",
            str(sample_path),
            "--output-dir",
            str(out),
            "--state-dir",
            str(state),
            "--dashboard",
        ]
    )
    captured = capsys.readouterr()
    assert code == 0
    assert "READY_FOR_REVIEW" in captured.out
    assert (out / "mamf_result.json").is_file()
    assert (out / "mamf_report.md").is_file()
    assert (out / "dashboard.html").is_file()
    result = json.loads((out / "mamf_result.json").read_text(encoding="utf-8"))
    assert result["status"] == "READY_FOR_REVIEW"
    artifacts = list((out / "artifacts").rglob("*.json"))
    assert len(artifacts) == 9
    assert (state / "events.jsonl").is_file()
    assert (state / "state.json").is_file()


def test_cli_gate_exit_code_for_blocked_run(config, sample_path, tmp_path) -> None:
    data = json.loads(sample_path.read_text(encoding="utf-8"))
    data["data_validation"].update(
        {"status": "FAIL", "stale_sources": ["market_data"], "critical_stale": True}
    )
    input_path = tmp_path / "blocked_run.json"
    _write(input_path, data)
    out = tmp_path / "reports"
    state = tmp_path / "state"
    code = main(
        [
            "run",
            str(input_path),
            "--output-dir",
            str(out),
            "--state-dir",
            str(state),
            "--gate-exit-code",
            "--quiet",
        ]
    )
    assert code == 1
    result = json.loads((out / "mamf_result.json").read_text(encoding="utf-8"))
    assert result["status"] == "BLOCKED"


def test_cli_invalid_input_returns_2(tmp_path, capsys) -> None:
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not json", encoding="utf-8")
    assert main(["run", str(bad_json), "--output-dir", str(tmp_path / "out"), "--state-dir", str(tmp_path / "state")]) == 2
    captured = capsys.readouterr()
    assert "error:" in captured.err

    missing_run_id = tmp_path / "missing_run_id.json"
    _write(missing_run_id, {"run_timestamp": "2026-12-26T10:00:00Z"})
    assert main(
        [
            "run",
            str(missing_run_id),
            "--output-dir",
            str(tmp_path / "out"),
            "--state-dir",
            str(tmp_path / "state"),
        ]
    ) == 2


def test_cli_human_approval_validation(sample_path, tmp_path) -> None:
    data = json.loads(sample_path.read_text(encoding="utf-8"))
    data["human_approval"] = {"approved": True}
    bad_approval = tmp_path / "bad_approval.json"
    _write(bad_approval, data)
    code = main(
        [
            "run",
            str(bad_approval),
            "--output-dir",
            str(tmp_path / "out"),
            "--state-dir",
            str(tmp_path / "state"),
        ]
    )
    assert code == 2


def test_cli_dashboard_command(config, sample_run, tmp_path, capsys) -> None:
    from mamf.manager import AgentManager
    from mamf.reporting import write_reports

    result = AgentManager(config, state_dir=tmp_path / "state").run(sample_run)
    paths = write_reports(result, tmp_path / "reports")
    dashboard_path = tmp_path / "custom" / "dashboard.html"
    code = main(["dashboard", "--result", str(paths["json"]), "--out", str(dashboard_path)])
    captured = capsys.readouterr()
    assert code == 0
    assert dashboard_path.is_file()
    assert "dashboard=" in captured.out
    content = dashboard_path.read_text(encoding="utf-8")
    for section in ("Overview", "Agent Details", "Execution History", "Decision Audit", "Improvement Center"):
        assert section in content


def test_cli_improve(config, examples_dir, tmp_path, capsys) -> None:
    out = tmp_path / "improvement.json"
    code = main(
        [
            "improve",
            str(examples_dir / "improvement_approved.json"),
            "--output",
            str(out),
        ]
    )
    assert code == 0
    outcome = json.loads(out.read_text(encoding="utf-8"))
    assert outcome["status"] == "DEPLOYED"
    assert outcome["deployed"] is True
    capsys.readouterr()

    code = main(
        [
            "improve",
            str(examples_dir / "improvement_unauthorized.json"),
            "--gate-exit-code",
            "--quiet",
        ]
    )
    assert code == 1
    capsys.readouterr()

    code = main(["improve", str(examples_dir / "improvement_unapproved.json"), "--quiet"])
    assert code == 0
    capsys.readouterr()


def test_cli_audit_valid_and_tampered(config, sample_path, tmp_path, capsys) -> None:
    state = tmp_path / "state"
    code = main(
        [
            "run",
            str(sample_path),
            "--output-dir",
            str(tmp_path / "reports"),
            "--state-dir",
            str(state),
            "--quiet",
        ]
    )
    assert code == 0
    capsys.readouterr()
    code = main(["audit", "--state-dir", str(state)])
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["valid"] is True
    assert payload["event_log"]["valid"] is True

    log_path = state / "events.jsonl"
    lines = log_path.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[0])
    tampered["status"] = "CHANGED"
    lines[0] = json.dumps(tampered, sort_keys=True)
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    code = main(["audit", "--state-dir", str(state), "--gate-exit-code"])
    captured = capsys.readouterr()
    assert code == 1
    payload = json.loads(captured.out)
    assert payload["valid"] is False
    assert payload["event_log"]["valid"] is False


def test_cli_registry_and_version(capsys) -> None:
    code = main(["registry"])
    captured = capsys.readouterr()
    assert code == 0
    payload = json.loads(captured.out)
    assert payload["workflow_id"] == "daily-trading-run"
    assert len(payload["agents"]) == 9
    assert len(payload["registry_hash"]) == 64
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
