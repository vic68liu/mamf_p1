from __future__ import annotations

import json
from pathlib import Path

from mamf.audit import audit_event_log, audit_result_invariants
from mamf.event_store import EventStore, verify_event_log
from mamf.manager import AgentManager


def _run_sample(config: dict, sample_run: dict, state_dir: Path) -> dict:
    return AgentManager(config, state_dir=state_dir).run(sample_run)


def test_event_log_hash_chain_is_valid(config: dict, sample_run: dict, tmp_path: Path) -> None:
    _run_sample(config, sample_run, tmp_path)
    log_path = tmp_path / "events.jsonl"
    assert log_path.is_file()
    report = audit_event_log(log_path)
    assert report["valid"] is True
    assert report["events_checked"] > 0
    assert report["errors"] == []
    assert report["broken_at"] is None
    assert report["audit_type"] == "event_log_integrity"


def test_event_log_tampering_detected(config: dict, sample_run: dict, tmp_path: Path) -> None:
    _run_sample(config, sample_run, tmp_path)
    log_path = tmp_path / "events.jsonl"
    lines = log_path.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[0])
    tampered["status"] = "TAMPERED"
    lines[0] = json.dumps(tampered, sort_keys=True)
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report = verify_event_log(log_path)
    assert report["valid"] is False
    assert any("hash mismatch" in error for error in report["errors"])
    assert report["broken_at"] is not None


def test_event_log_chain_break_detected(config: dict, sample_run: dict, tmp_path: Path) -> None:
    _run_sample(config, sample_run, tmp_path)
    log_path = tmp_path / "events.jsonl"
    lines = log_path.read_text(encoding="utf-8").splitlines()
    del lines[1]
    log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    report = verify_event_log(log_path)
    assert report["valid"] is False
    assert any("prev_hash mismatch" in error for error in report["errors"])


def test_event_log_missing_is_invalid(tmp_path: Path) -> None:
    report = verify_event_log(tmp_path / "missing.jsonl")
    assert report["valid"] is False
    assert report["events_checked"] == 0


def test_events_have_standard_fields(config: dict, sample_run: dict, tmp_path: Path) -> None:
    _run_sample(config, sample_run, tmp_path)
    events = EventStore(tmp_path).events
    assert events
    required = {
        "event_id",
        "run_id",
        "task_id",
        "agent_id",
        "agent_version",
        "event_type",
        "timestamp",
        "duration_ms",
        "status",
        "output_ref",
        "error",
        "token_usage",
        "prev_hash",
        "hash",
    }
    for event in events:
        assert required.issubset(event.keys())
        assert event["event_id"].startswith("EVT-")
    event_types = {event["event_type"] for event in events}
    for expected in (
        "RUN_STARTED",
        "DATA_VALIDATION",
        "TASK_CREATED",
        "TASK_ASSIGNED",
        "TASK_STARTED",
        "TASK_COMPLETED",
        "TASK_REVIEWING",
        "TASK_ACCEPTED",
    ):
        assert expected in event_types


def test_audit_result_invariants(config: dict, sample_run: dict, tmp_path: Path) -> None:
    result = _run_sample(config, sample_run, tmp_path)
    report = audit_result_invariants(result)
    assert report["valid"] is True
    assert all(check["passed"] for check in report["checks"])

    broken = json.loads(json.dumps(result))
    broken["execution_mode"] = "automatic_trading"
    assert audit_result_invariants(broken)["valid"] is False

    broken = json.loads(json.dumps(result))
    broken["publication_allowed"] = True
    broken["risk_gate"]["veto"] = True
    assert audit_result_invariants(broken)["valid"] is False

    broken = json.loads(json.dumps(result))
    broken["status"] = "BLOCKED"
    broken["publication_allowed"] = True
    assert audit_result_invariants(broken)["valid"] is False

    broken = json.loads(json.dumps(result))
    broken["verification"]["status"] = "FAIL"
    broken["publication_allowed"] = True
    assert audit_result_invariants(broken)["valid"] is False
