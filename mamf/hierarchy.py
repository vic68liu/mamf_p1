from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError, InputError
from .local_agents import build_live_round_input
from .loader import load_config
from .manager import AgentManager
from .observability import record_round_metrics

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_HIERARCHY_CONFIG = ROOT / "config" / "hierarchy.yaml"
STATUS_PRIORITY = ["INCOMPLETE", "BLOCKED", "VETOED", "CONDITIONAL", "READY_FOR_REVIEW"]


class HierarchicalCoordinator:
    """Central governance coordinator for multiple domain Agent Managers."""

    def __init__(
        self,
        *,
        config_path: str | Path | None = None,
        base_dir: str | Path | None = None,
        state_dir: str | Path | None = None,
    ):
        self.config_path = Path(config_path) if config_path else DEFAULT_HIERARCHY_CONFIG
        if not self.config_path.is_file():
            raise ConfigError(f"Missing hierarchy config: {self.config_path}")
        try:
            self.config = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as exc:
            raise ConfigError(f"Cannot read hierarchy config {self.config_path}: {exc}") from exc
        if not isinstance(self.config, dict):
            raise ConfigError("Hierarchy config must be a mapping")
        self.base_dir = Path(base_dir) if base_dir else self.config_path.resolve().parent.parent
        governance = self.config.get("governance") or {}
        central_state = governance.get("central_state_dir") or ".hierarchy_state"
        if state_dir is not None:
            self.state_dir = Path(state_dir)
        else:
            central_path = Path(str(central_state))
            self.state_dir = central_path if central_path.is_absolute() else self.base_dir / central_path
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.history_path = self.state_dir / "hierarchy_history.jsonl"
        self.managers: dict[str, dict[str, Any]] = {}
        self._load_managers()

    def _resolve(self, value: Any) -> Path:
        path = Path(str(value))
        return path if path.is_absolute() else self.base_dir / path

    def _load_managers(self) -> None:
        managers = self.config.get("managers")
        if not isinstance(managers, dict) or not managers:
            raise ConfigError("Hierarchy config must define a non-empty 'managers' mapping")
        for manager_id, spec in managers.items():
            if not isinstance(spec, dict):
                raise ConfigError(f"Hierarchy manager '{manager_id}' must be a mapping")
            config_dir = spec.get("config_dir")
            if not config_dir:
                raise ConfigError(f"Hierarchy manager '{manager_id}' is missing config_dir")
            state_dir = spec.get("state_dir") or f".hierarchy_state/{manager_id}"
            self.managers[str(manager_id)] = {
                "manager_id": str(manager_id),
                "role": spec.get("role", "domain_manager"),
                "config_dir": self._resolve(config_dir),
                "state_dir": self._resolve(state_dir),
            }

    def list_managers(self) -> list[dict[str, Any]]:
        return [
            {
                "manager_id": manager_id,
                "role": spec["role"],
                "config_dir": str(spec["config_dir"]),
                "state_dir": str(spec["state_dir"]),
            }
            for manager_id, spec in self.managers.items()
        ]

    def _manager(self, manager_id: str) -> tuple[AgentManager, dict[str, Any], dict[str, Any]]:
        if manager_id not in self.managers:
            raise InputError(
                f"Unknown hierarchy manager '{manager_id}' (available: {', '.join(sorted(self.managers))})"
            )
        spec = self.managers[manager_id]
        config = load_config(spec["config_dir"])
        manager = AgentManager(config, state_dir=spec["state_dir"])
        return manager, config, spec

    def _governance_checks(self, result: dict[str, Any]) -> dict[str, Any]:
        governance = self.config.get("governance") or {}
        errors: list[str] = []
        if result.get("execution_mode") != governance.get("execution_mode", "recommendation_only"):
            errors.append("execution_mode is not recommendation_only")
        if result.get("human_approval_required") is not True:
            errors.append("human_approval_required must be true")
        run_governance = result.get("governance") or {}
        if run_governance.get("broker_execution_enabled") is True:
            errors.append("broker execution must be disabled")
        return {"valid": not errors, "errors": errors}

    def _append_history(self, record: dict[str, Any]) -> None:
        with self.history_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True, ensure_ascii=True) + "\n")

    def run_manager(
        self,
        manager_id: str,
        run_input: dict[str, Any],
        *,
        run_timestamp: str | None = None,
        live: bool = False,
        live_workspace: str | Path | None = None,
    ) -> dict[str, Any]:
        manager, config, spec = self._manager(manager_id)
        data = copy.deepcopy(run_input)
        if not isinstance(data, dict):
            raise InputError("run_input must be a JSON object")
        artifacts_dir = spec["state_dir"] / "hierarchy_outputs"
        if live:
            if config["workflow"]["id"] != "trading-analysis-round":
                raise InputError(
                    f"Live mode is only supported for the trading-analysis-round manager, not '{config['workflow']['id']}'"
                )
            data = build_live_round_input(
                config,
                data,
                workspace=live_workspace or ROOT.parent,
                artifact_dir=artifacts_dir / "live_artifacts",
                run_timestamp=run_timestamp,
            )
        result = manager.run(data, run_timestamp=run_timestamp)
        record_round_metrics(result)
        checks = self._governance_checks(result)
        self._append_history(
            {
                "manager_id": manager_id,
                "role": spec["role"],
                "run_id": result.get("run_id"),
                "workflow_id": result.get("workflow_id"),
                "status": result.get("status"),
                "publication_allowed": result.get("publication_allowed"),
                "human_approval_required": result.get("human_approval_required"),
                "governance_valid": checks["valid"],
                "governance_errors": checks["errors"],
                "registry_hash": (result.get("metadata") or {}).get("registry_hash"),
            }
        )
        return result

    def run_pipeline(
        self,
        pipeline: list[dict[str, Any]],
        *,
        live_workspace: str | Path | None = None,
    ) -> dict[str, Any]:
        if not isinstance(pipeline, list) or not pipeline:
            raise InputError("Hierarchical pipeline must be a non-empty list")
        results: list[dict[str, Any]] = []
        domain_summaries: list[dict[str, Any]] = []
        governance_ok = True
        governance_errors: list[str] = []
        for step in pipeline:
            if not isinstance(step, dict):
                raise InputError("Each pipeline step must be an object")
            manager_id = str(step.get("manager_id") or "")
            run_input = step.get("run_input")
            if not isinstance(run_input, dict):
                raise InputError("Each pipeline step requires a run_input object")
            result = self.run_manager(
                manager_id,
                run_input,
                run_timestamp=step.get("run_timestamp"),
                live=bool(step.get("live", False)),
                live_workspace=live_workspace,
            )
            checks = self._governance_checks(result)
            governance_ok = governance_ok and checks["valid"]
            governance_errors.extend(checks["errors"])
            results.append(result)
            domain_summaries.append(
                {
                    "manager_id": manager_id,
                    "run_id": result.get("run_id"),
                    "workflow_id": result.get("workflow_id"),
                    "status": result.get("status"),
                    "publication_allowed": result.get("publication_allowed"),
                    "human_approval_required": result.get("human_approval_required"),
                    "risk_veto": (result.get("risk_gate") or {}).get("veto"),
                    "tava_status": (result.get("verification") or {}).get("status"),
                    "issues": len(result.get("issues") or []),
                    "improvement_tasks": len(result.get("improvement_tasks") or []),
                    "governance_valid": checks["valid"],
                }
            )
        statuses = {str(result.get("status")) for result in results}
        if not governance_ok:
            overall_status = "BLOCKED"
        elif "BLOCKED" in statuses or "INCOMPLETE" in statuses or any(
            not result.get("publication_allowed") for result in results
        ):
            overall_status = "BLOCKED"
        elif "VETOED" in statuses:
            overall_status = "VETOED"
        elif "CONDITIONAL" in statuses:
            overall_status = "CONDITIONAL"
        else:
            overall_status = "READY_FOR_REVIEW"
        central_run_id = f"HIER-{results[0].get('run_id')}"
        central = {
            "framework": {"name": "trading-mamf", "hierarchy_version": "1.0"},
            "central_run_id": central_run_id,
            "status": overall_status,
            "publication_allowed": governance_ok
            and all(result.get("publication_allowed") for result in results),
            "human_approval_required": True,
            "execution_mode": (self.config.get("governance") or {}).get(
                "execution_mode", "recommendation_only"
            ),
            "governance": {
                "valid": governance_ok,
                "errors": governance_errors,
                "immutable_rules": (self.config.get("governance") or {}).get(
                    "immutable_rules", []
                ),
                "broker_execution_enabled": False,
            },
            "managers": domain_summaries,
            "results": results,
            "waiting_for_approval": True,
        }
        self._append_history(
            {
                "central_run_id": central_run_id,
                "status": overall_status,
                "publication_allowed": central["publication_allowed"],
                "governance_valid": governance_ok,
                "managers": [
                    {
                        "manager_id": item["manager_id"],
                        "run_id": item["run_id"],
                        "status": item["status"],
                    }
                    for item in domain_summaries
                ],
            }
        )
        return central

    def history(self) -> list[dict[str, Any]]:
        if not self.history_path.is_file():
            return []
        records: list[dict[str, Any]] = []
        for line in self.history_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                records.append(item)
        return records
