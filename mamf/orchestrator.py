from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .standard_report import looks_like_standard_report
from .timeutil import format_timestamp
from .util import artifact_ref


class Clock:
    def __init__(self, start: datetime):
        self.now = start

    def timestamp(self) -> str:
        return format_timestamp(self.now)

    def advance_ms(self, milliseconds: int | float | None) -> None:
        if milliseconds is None:
            return
        value = float(milliseconds)
        if value <= 0:
            return
        self.now = self.now + timedelta(milliseconds=value)

    def advance_s(self, seconds: int | float | None) -> None:
        if seconds is None:
            return
        value = float(seconds)
        if value <= 0:
            return
        self.now = self.now + timedelta(seconds=value)


def _numeric_metric(value: Any) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value < 0:
        return None
    return value


def build_task_envelopes(
    run_input: dict[str, Any],
    registry: Any,
    *,
    as_of: str,
) -> list[dict[str, Any]]:
    run_id = run_input["run_id"]
    idempotency_root = run_input.get("idempotency_key") or run_id
    agent_input_refs = run_input.get("agent_input_refs")
    if not isinstance(agent_input_refs, dict):
        agent_input_refs = {}
    default_input_ref = run_input.get("default_input_ref") or "inputs/global-market.json"
    envelopes: list[dict[str, Any]] = []
    for step in registry.topological_steps():
        agent_id = step["agent_id"]
        agent = registry.require_agent(agent_id)
        version = agent["version"]
        task_id = step["task_id"]
        input_ref = agent_input_refs.get(agent_id) or default_input_ref
        execution = agent["execution"]
        envelope = {
            "run_id": run_id,
            "task_id": task_id,
            "agent_id": agent_id,
            "agent_version": version,
            "task_type": step["task_type"],
            "as_of": as_of,
            "input_ref": input_ref,
            "output_schema": agent["output_schema"],
            "deadline_seconds": execution["timeout_seconds"],
            "idempotency_key": f"{idempotency_root}:{task_id}:{agent_id}:{version}",
            "correlation_id": run_id,
            "dependencies": list(step.get("depends_on", [])),
        }
        envelopes.append(envelope)
    return envelopes


class Orchestrator:
    def __init__(self, registry: Any, adapter: Any, event_store: Any, clock: Clock):
        self.registry = registry
        self.adapter = adapter
        self.event_store = event_store
        self.clock = clock

    def dispatch(
        self,
        envelope: dict[str, Any],
        agent: dict[str, Any],
        execution_config: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        execution_config = execution_config or {}
        timeout_attempts = execution_config.get("timeout_attempts", 0)
        if isinstance(timeout_attempts, bool) or not isinstance(timeout_attempts, int):
            timeout_attempts = 0
        timeout_attempts = max(0, timeout_attempts)
        unavailable = execution_config.get("unavailable") is True

        agent_execution = agent["execution"]
        max_retries = int(agent_execution.get("max_retries", 0))
        allowed_attempts = 1 + max_retries
        backoff_seconds = float(agent_execution.get("retry_backoff_seconds", 0))
        timeout_ms = int(round(float(agent_execution.get("timeout_seconds", 1)) * 1000))

        def emit(event_type: str, **kwargs: Any) -> dict[str, Any]:
            return self.event_store.record(
                event_type=event_type,
                timestamp=self.clock.timestamp(),
                run_id=envelope["run_id"],
                task_id=envelope["task_id"],
                agent_id=envelope["agent_id"],
                agent_version=envelope["agent_version"],
                **kwargs,
            )

        started_at = self.clock.timestamp()
        clock_advance_ms: float = 0
        for attempt in range(1, allowed_attempts + 1):
            emit("TASK_STARTED", status="RUNNING", attempt=attempt)
            if attempt <= timeout_attempts:
                emit(
                    "TASK_TIMEOUT",
                    status="TIMEOUT",
                    attempt=attempt,
                    duration_ms=timeout_ms,
                    error="AGENT_TIMEOUT",
                )
                self.clock.advance_ms(timeout_ms)
                clock_advance_ms += timeout_ms
                if attempt < allowed_attempts:
                    emit(
                        "TASK_RETRY",
                        status="RETRYING",
                        attempt=attempt,
                        details={
                            "next_attempt": attempt + 1,
                            "backoff_seconds": backoff_seconds,
                        },
                    )
                    self.clock.advance_s(backoff_seconds)
                    clock_advance_ms += backoff_seconds * 1000
                    continue
                emit(
                    "TASK_TIMED_OUT",
                    status="TIMED_OUT",
                    attempt=attempt,
                    error="AGENT_TIMEOUT",
                )
                return {
                    "status": "TIMED_OUT",
                    "result": None,
                    "attempts": attempt,
                    "duration_ms": None,
                    "token_usage": None,
                    "error": "AGENT_TIMEOUT",
                    "executed": True,
                    "completed": False,
                    "output_ref": None,
                    "started_at": started_at,
                    "completed_at": self.clock.timestamp(),
                    "clock_advance_ms": clock_advance_ms,
                }

            fetched = self.adapter.fetch(envelope)
            present = bool(fetched.get("present"))
            result = fetched.get("result")
            if unavailable or not present:
                emit(
                    "TASK_FAILED",
                    status="FAILED",
                    attempt=attempt,
                    error="AGENT_UNAVAILABLE",
                )
                return {
                    "status": "FAILED",
                    "result": None,
                    "attempts": attempt,
                    "duration_ms": None,
                    "token_usage": None,
                    "error": "AGENT_UNAVAILABLE",
                    "executed": True,
                    "completed": False,
                    "output_ref": None,
                    "started_at": started_at,
                    "completed_at": self.clock.timestamp(),
                    "clock_advance_ms": clock_advance_ms,
                }

            result_metrics = (
                result.get("metrics")
                if isinstance(result, dict) and isinstance(result.get("metrics"), dict)
                else {}
            )
            duration_ms = _numeric_metric(execution_config.get("duration_ms"))
            if duration_ms is None:
                duration_ms = _numeric_metric(result_metrics.get("duration_ms"))
            token_usage = _numeric_metric(execution_config.get("token_usage"))
            if token_usage is None:
                token_usage = _numeric_metric(result_metrics.get("token_usage"))

            reported_failure = False
            if isinstance(result, dict):
                if str(result.get("status", "")).strip().upper() == "FAILED":
                    reported_failure = True
                if looks_like_standard_report(result) and str(
                    result.get("execution_status", "")
                ).strip().lower() in {"failed", "blocked"}:
                    reported_failure = True
            if reported_failure:
                self.clock.advance_ms(duration_ms)
                clock_advance_ms += float(duration_ms or 0)
                emit(
                    "TASK_FAILED",
                    status="FAILED",
                    attempt=attempt,
                    duration_ms=duration_ms,
                    token_usage=token_usage,
                    error="AGENT_REPORTED_FAILURE",
                )
                return {
                    "status": "FAILED",
                    "result": result,
                    "attempts": attempt,
                    "duration_ms": duration_ms,
                    "token_usage": token_usage,
                    "error": "AGENT_REPORTED_FAILURE",
                    "executed": True,
                    "completed": False,
                    "output_ref": None,
                    "started_at": started_at,
                    "completed_at": self.clock.timestamp(),
                    "clock_advance_ms": clock_advance_ms,
                }

            self.clock.advance_ms(duration_ms)
            clock_advance_ms += float(duration_ms or 0)
            output_ref = artifact_ref(envelope["run_id"], envelope["task_id"], envelope["agent_id"])
            emit(
                "TASK_COMPLETED",
                status="SUCCESS",
                attempt=attempt,
                duration_ms=duration_ms,
                token_usage=token_usage,
                output_ref=output_ref,
            )
            return {
                "status": "SUCCESS",
                "result": result,
                "attempts": attempt,
                "duration_ms": duration_ms,
                "token_usage": token_usage,
                "error": None,
                "executed": True,
                "completed": True,
                "output_ref": output_ref,
                "started_at": started_at,
                "completed_at": self.clock.timestamp(),
                "clock_advance_ms": clock_advance_ms,
            }

        raise RuntimeError("unreachable dispatch termination")
