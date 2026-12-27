from __future__ import annotations

from typing import Any, Callable


class FixtureAdapter:
    """Deterministic P1 adapter that reads pre-supplied Agent outputs from the run input.

    It intentionally does not invoke a live Agent runtime. Live OpenClaw integration is
    isolated behind the same fetch() interface in OpenClawAdapter.
    """

    name = "fixture"

    def __init__(self, run_input: dict[str, Any]):
        self.run_input = run_input

    def fetch(self, envelope: dict[str, Any]) -> dict[str, Any]:
        agent_id = envelope["agent_id"]
        agent_results = self.run_input.get("agent_results")
        if not isinstance(agent_results, dict) or agent_id not in agent_results:
            return {"present": False, "result": None}
        return {"present": True, "result": agent_results[agent_id]}


class OpenClawAdapter:
    """Adapter boundary around an OpenClaw runtime invocation.

    The P1 project cannot validate version-specific OpenClaw CLI/API details. Integrators
    must supply a runner that matches their installed OpenClaw release and verify it
    before enabling live dispatch. This adapter makes no assumptions about CLI flags.
    """

    name = "openclaw"

    def __init__(
        self,
        runner: Callable[[dict[str, Any]], Any],
        invocation_map: dict[str, Any] | None = None,
    ):
        if not callable(runner):
            raise TypeError("OpenClawAdapter runner must be callable")
        self.runner = runner
        self.invocation_map = dict(invocation_map or {})

    def build_invocation(self, envelope: dict[str, Any]) -> dict[str, Any]:
        invocation = dict(self.invocation_map)
        invocation.setdefault("agent_id", envelope["agent_id"])
        invocation.setdefault("task_id", envelope["task_id"])
        invocation.setdefault("envelope", envelope)
        return invocation

    def fetch(self, envelope: dict[str, Any]) -> dict[str, Any]:
        outcome = self.runner(self.build_invocation(envelope))
        if isinstance(outcome, dict) and "present" in outcome:
            return {
                "present": bool(outcome.get("present")),
                "result": outcome.get("result"),
            }
        if outcome is None:
            return {"present": False, "result": None}
        return {"present": True, "result": outcome}
