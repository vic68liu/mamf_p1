from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .errors import AuditError
from .util import canonical_json, sha256_text

GENESIS_HASH = "0" * 64


def compute_event_hash(event: dict[str, Any]) -> str:
    payload = {key: value for key, value in event.items() if key != "hash"}
    return sha256_text(canonical_json(payload))


class EventStore:
    def __init__(self, state_dir: str | Path):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.state_dir / "events.jsonl"
        self._events: list[dict[str, Any]] = []
        if self.path.is_file():
            self._events = self._load()

    def _load(self) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            raise AuditError(f"Cannot read event log {self.path}: {exc}") from exc
        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AuditError(
                    f"Event log {self.path} line {line_number} is not valid JSON: {exc}"
                ) from exc
            if not isinstance(event, dict):
                raise AuditError(
                    f"Event log {self.path} line {line_number} must contain a JSON object"
                )
            events.append(event)
        return events

    @property
    def events(self) -> list[dict[str, Any]]:
        return self._events

    @property
    def last_hash(self) -> str:
        if not self._events:
            return GENESIS_HASH
        last = self._events[-1]
        value = last.get("hash")
        return value if isinstance(value, str) and value else GENESIS_HASH

    def next_event_id(self) -> str:
        return f"EVT-{len(self._events) + 1:05d}"

    def record(
        self,
        *,
        event_type: str,
        timestamp: str,
        run_id: str,
        task_id: str | None = None,
        agent_id: str | None = None,
        agent_version: str | None = None,
        duration_ms: int | float | None = None,
        status: str | None = None,
        output_ref: str | None = None,
        error: str | None = None,
        token_usage: int | float | None = None,
        attempt: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if not isinstance(event_type, str) or not event_type.strip():
            raise AuditError("event_type must be a non-empty string")
        event: dict[str, Any] = {
            "event_id": self.next_event_id(),
            "run_id": run_id,
            "task_id": task_id,
            "agent_id": agent_id,
            "agent_version": agent_version,
            "event_type": event_type,
            "timestamp": timestamp,
            "duration_ms": duration_ms,
            "status": status,
            "output_ref": output_ref,
            "error": error,
            "token_usage": token_usage,
            "attempt": attempt,
            "details": details or {},
            "prev_hash": self.last_hash,
        }
        event["hash"] = compute_event_hash(event)
        line = json.dumps(event, sort_keys=True, ensure_ascii=True)
        try:
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line + "\n")
        except OSError as exc:
            raise AuditError(f"Cannot append to event log {self.path}: {exc}") from exc
        self._events.append(event)
        return event


def verify_event_log(path: str | Path) -> dict[str, Any]:
    log_path = Path(path)
    errors: list[str] = []
    events_checked = 0
    expected_prev = GENESIS_HASH
    last_hash = GENESIS_HASH
    broken_at: str | None = None
    if not log_path.is_file():
        return {
            "valid": False,
            "events_checked": 0,
            "errors": [f"Event log not found: {log_path}"],
            "last_hash": None,
            "broken_at": None,
        }
    try:
        lines = log_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return {
            "valid": False,
            "events_checked": 0,
            "errors": [f"Cannot read event log {log_path}: {exc}"],
            "last_hash": None,
            "broken_at": None,
        }
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        events_checked += 1
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"line {line_number}: invalid JSON ({exc})")
            broken_at = broken_at or f"line-{line_number}"
            continue
        if not isinstance(event, dict):
            errors.append(f"line {line_number}: event is not an object")
            broken_at = broken_at or f"line-{line_number}"
            continue
        event_id = event.get("event_id")
        expected_event_id = f"EVT-{events_checked:05d}"
        if event_id != expected_event_id:
            errors.append(
                f"line {line_number}: event_id '{event_id}' does not match expected '{expected_event_id}'"
            )
            broken_at = broken_at or str(event_id or f"line-{line_number}")
        prev_hash = event.get("prev_hash")
        if prev_hash != expected_prev:
            errors.append(
                f"line {line_number}: prev_hash mismatch for {event_id} (log chain broken)"
            )
            broken_at = broken_at or str(event_id or f"line-{line_number}")
        recorded_hash = event.get("hash")
        recomputed = compute_event_hash(event)
        if recorded_hash != recomputed:
            errors.append(
                f"line {line_number}: hash mismatch for {event_id} (event content modified)"
            )
            broken_at = broken_at or str(event_id or f"line-{line_number}")
        expected_prev = recomputed
        last_hash = recomputed
    return {
        "valid": not errors,
        "events_checked": events_checked,
        "errors": errors,
        "last_hash": last_hash,
        "broken_at": broken_at,
    }


class StateStore:
    def __init__(self, state_dir: str | Path):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.path = self.state_dir / "state.json"
        self.data: dict[str, Any] = {
            "version": 1,
            "tasks": {},
            "runs": {},
            "improvements": {},
        }
        if self.path.is_file():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise AuditError(f"Cannot read state file {self.path}: {exc}") from exc
            if not isinstance(loaded, dict):
                raise AuditError(f"State file {self.path} must contain a JSON object")
            self.data = loaded
            for key in ("tasks", "runs", "improvements"):
                if not isinstance(self.data.get(key), dict):
                    self.data[key] = {}

    def save(self) -> None:
        payload = json.dumps(self.data, indent=2, sort_keys=True, ensure_ascii=True)
        temp_path = self.path.with_suffix(".json.tmp")
        try:
            temp_path.write_text(payload + "\n", encoding="utf-8")
            temp_path.replace(self.path)
        except OSError as exc:
            raise AuditError(f"Cannot write state file {self.path}: {exc}") from exc

    def get_task(self, idempotency_key: str) -> dict[str, Any] | None:
        record = self.data.get("tasks", {}).get(idempotency_key)
        return record if isinstance(record, dict) else None

    def save_task(self, idempotency_key: str, record: dict[str, Any]) -> None:
        self.data.setdefault("tasks", {})[idempotency_key] = record
        self.save()

    def get_improvement(self, proposal_id: str) -> dict[str, Any] | None:
        record = self.data.get("improvements", {}).get(proposal_id)
        return record if isinstance(record, dict) else None

    def save_improvement(self, proposal_id: str, outcome: dict[str, Any]) -> None:
        self.data.setdefault("improvements", {})[proposal_id] = outcome
        self.save()

    def save_run(self, run_key: str, record: dict[str, Any]) -> None:
        self.data.setdefault("runs", {})[run_key] = record
        self.save()
