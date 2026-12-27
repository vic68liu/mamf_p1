from __future__ import annotations

import copy
from datetime import datetime
from pathlib import Path
from typing import Any

from . import (
    EVALUATOR_VERSION,
    FRAMEWORK_NAME,
    FRAMEWORK_VERSION,
    MANAGER_VERSION,
    PHASE,
)
from .audit import audit_result_invariants
from .comparison import build_round_history_data
from .conflicts import collect_upstream_blockers, detect_conflicts, format_blockers
from .errors import InputError
from .evaluator import evaluate_result
from .event_store import EventStore, StateStore
from .findings import assign_finding_ids, make_finding
from .git_governance import release_metadata, requires_release_manifest
from .improvement import evaluate_proposal
from .improvement_tasks import build_round_improvement_records
from .metrics import compute_metrics
from .openclaw_adapter import FixtureAdapter
from .orchestrator import Clock, Orchestrator, build_task_envelopes
from .registry import Registry
from .round_store import RoundStore, build_round_snapshot
from .standard_report import (
    extract_skill_executions,
    looks_like_standard_report,
    normalize_standard_report,
)
from .timeutil import age_hours, format_timestamp, parse_datetime
from .util import sha256_data
from .validator import validate_result

DATA_BLOCK_CODES = {"CRITICAL_DATA_MISSING", "CRITICAL_STALE_DATA"}
DEFAULT_INPUT_REF = "inputs/global-market.json"


def _is_number(value: Any) -> bool:
    return not isinstance(value, bool) and isinstance(value, (int, float))


def _resolve_timestamp(run_input: dict[str, Any], override: str | None) -> datetime:
    candidates = [
        run_input.get("run_timestamp"),
        run_input.get("timestamp"),
        run_input.get("as_of"),
        override,
    ]
    for candidate in candidates:
        if candidate in (None, ""):
            continue
        try:
            return parse_datetime(candidate)
        except (TypeError, ValueError):
            continue
    raise InputError("No parseable run timestamp is available")


def _string_list(value: Any, label: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise InputError(f"{label} must be a list of strings")
    result: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise InputError(f"{label}[{index}] must be a non-empty string")
        result.append(item.strip())
    return result


def _normalize_data_validation(run_input: dict[str, Any]) -> dict[str, Any]:
    raw = run_input.get("data_validation")
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise InputError("data_validation must be an object")
    reported_status = str(raw.get("status", "PASS")).strip().upper()
    status_map = {
        "PASS": "PASS",
        "OK": "PASS",
        "CONDITIONAL": "CONDITIONAL",
        "FAIL": "FAIL",
        "FAILED": "FAIL",
        "BLOCKED": "FAIL",
    }
    if reported_status not in status_map:
        raise InputError(f"Unsupported data_validation.status: {raw.get('status')!r}")
    status = status_map[reported_status]
    critical_missing = _string_list(raw.get("critical_missing"), "data_validation.critical_missing")
    stale_sources = _string_list(raw.get("stale_sources"), "data_validation.stale_sources")
    degraded_sources = _string_list(raw.get("degraded_sources"), "data_validation.degraded_sources")
    critical_stale_raw = raw.get("critical_stale", False)
    if not isinstance(critical_stale_raw, bool):
        raise InputError("data_validation.critical_stale must be a boolean")
    critical_stale = critical_stale_raw
    sources = raw.get("sources")
    if sources is None:
        sources = []
    if not isinstance(sources, list):
        raise InputError("data_validation.sources must be a list when present")
    effective_fail = (
        status == "FAIL"
        or bool(critical_missing)
        or (critical_stale and bool(stale_sources))
    )
    effective_conditional = (
        status == "CONDITIONAL"
        or bool(stale_sources)
        or bool(degraded_sources)
    ) and not effective_fail
    effective_status = "FAIL" if effective_fail else ("CONDITIONAL" if effective_conditional else "PASS")
    return {
        "status": effective_status,
        "reported_status": status,
        "as_of": raw.get("as_of"),
        "critical_missing": critical_missing,
        "stale_sources": stale_sources,
        "degraded_sources": degraded_sources,
        "critical_stale": critical_stale,
        "sources": copy.deepcopy(sources),
    }


class AgentManager:
    def __init__(
        self,
        config: dict[str, Any],
        *,
        state_dir: str | Path | None = None,
        adapter: Any | None = None,
    ):
        self.config = config
        self.registry = Registry(config)
        self.policies = config["policies"]
        self.framework = self.registry.framework
        self.state_dir = Path(state_dir) if state_dir is not None else Path(".mamf_state")
        self.event_store = EventStore(self.state_dir)
        self.state_store = StateStore(self.state_dir)
        self.round_store = RoundStore(self.state_dir)
        self.custom_adapter = adapter

    # ------------------------------------------------------------------ helpers
    def _validate_run_input(self, run_input: Any) -> dict[str, Any]:
        if not isinstance(run_input, dict):
            raise InputError("Run input must be a JSON object")
        run_id = run_input.get("run_id")
        if not isinstance(run_id, str) or not run_id.strip():
            raise InputError("run_input.run_id must be a non-empty string")
        workflow_id = run_input.get("workflow_id")
        if workflow_id is not None:
            if not isinstance(workflow_id, str) or not workflow_id.strip():
                raise InputError("run_input.workflow_id must be a non-empty string")
            if workflow_id.strip() != self.registry.workflow_id:
                raise InputError(
                    f"Unsupported workflow_id '{workflow_id}' (available: {self.registry.workflow_id})"
                )
        inputs = run_input.get("inputs", {})
        if not isinstance(inputs, dict):
            raise InputError("run_input.inputs must be an object")
        execution = run_input.get("execution", {})
        if not isinstance(execution, dict):
            raise InputError("run_input.execution must be an object")
        for agent_id, value in execution.items():
            if not isinstance(value, dict):
                raise InputError(f"run_input.execution['{agent_id}'] must be an object")
        agent_results = run_input.get("agent_results", {})
        if not isinstance(agent_results, dict):
            raise InputError("run_input.agent_results must be an object")
        simulation = run_input.get("simulation", {})
        if not isinstance(simulation, dict):
            raise InputError("run_input.simulation must be an object")
        stop_after = simulation.get("stop_after_task")
        if stop_after is not None and (
            not isinstance(stop_after, str) or not stop_after.strip()
        ):
            raise InputError("run_input.simulation.stop_after_task must be a non-empty string")
        proposal = run_input.get("improvement_proposal")
        if proposal is not None and not isinstance(proposal, dict):
            raise InputError("run_input.improvement_proposal must be an object when present")
        human_approval = run_input.get("human_approval")
        if human_approval is not None:
            if not isinstance(human_approval, dict):
                raise InputError("run_input.human_approval must be an object when present")
            approved_value = human_approval.get("approved", False)
            if not isinstance(approved_value, bool):
                raise InputError("run_input.human_approval.approved must be a boolean")
            approver_value = human_approval.get("approver")
            if approver_value is not None and not isinstance(approver_value, str):
                raise InputError("run_input.human_approval.approver must be a string")
            if approved_value and not (isinstance(approver_value, str) and approver_value.strip()):
                raise InputError(
                    "run_input.human_approval.approver is required when approved=true"
                )
            for field in ("timestamp", "note"):
                value = human_approval.get(field)
                if value is not None and not isinstance(value, str):
                    raise InputError(f"run_input.human_approval.{field} must be a string")
        agent_input_refs = run_input.get("agent_input_refs")
        if agent_input_refs is not None and not isinstance(agent_input_refs, dict):
            raise InputError("run_input.agent_input_refs must be an object")
        default_input_ref = run_input.get("default_input_ref", DEFAULT_INPUT_REF)
        if not isinstance(default_input_ref, str) or not default_input_ref.strip():
            raise InputError("run_input.default_input_ref must be a non-empty string")
        return run_input

    # --------------------------------------------------------------------- run
    def run(
        self,
        run_input: dict[str, Any],
        *,
        run_timestamp: str | None = None,
    ) -> dict[str, Any]:
        run_input = self._validate_run_input(run_input)
        base_dt = _resolve_timestamp(run_input, run_timestamp)
        run_id = run_input["run_id"].strip()
        data_validation = _normalize_data_validation(run_input)
        execution_map: dict[str, Any] = run_input.get("execution", {})
        simulation = run_input.get("simulation", {})
        stop_after_task = simulation.get("stop_after_task")

        clock = Clock(base_dt)
        adapter = self.custom_adapter
        if adapter is None:
            adapter = FixtureAdapter(run_input)
        adapter_name = str(getattr(adapter, "name", adapter.__class__.__name__))
        orchestrator = Orchestrator(self.registry, adapter, self.event_store, clock)

        def emit(event_type: str, **kwargs: Any) -> dict[str, Any]:
            return self.event_store.record(
                event_type=event_type,
                timestamp=clock.timestamp(),
                run_id=run_id,
                **kwargs,
            )

        manager_findings: list[dict[str, Any]] = []
        conditions: list[str] = []

        def add_condition(code: str) -> None:
            if code and code not in conditions:
                conditions.append(code)

        def add_manager_finding(
            finding: dict[str, Any],
            *,
            agent_id: str | None = None,
            task_id: str | None = None,
        ) -> None:
            item = dict(finding)
            item.setdefault("source", "manager")
            item["human_approval_required"] = bool(item.get("human_approval_required", True))
            if agent_id is not None:
                item["agent_id"] = agent_id
            if task_id is not None:
                item["task_id"] = task_id
            manager_findings.append(item)

        risk_agents = self.registry.role_agents("risk_gate")
        risk_agent = risk_agents[0] if risk_agents else None
        verifier_agents = self.registry.role_agents("independent_verifier")
        verifier_agent = verifier_agents[0] if verifier_agents else None
        decision_agents = self.registry.role_agents("decision")
        decision_agent = decision_agents[0] if decision_agents else None
        macro_candidates = [
            agent
            for agent in self.registry.agents
            if "macro" in str(agent.get("id", "")).lower()
            or "macro" in str(agent.get("name", "")).lower()
            or any(
                "macro" in str(item).lower()
                for item in (agent.get("responsibility") or [])
            )
        ]
        macro_agent = (
            macro_candidates[0]
            if macro_candidates
            else next(
                (agent for agent in self.registry.agents if agent["role"] == "specialist"),
                None,
            )
        )
        is_round_workflow = (
            self.registry.workflow_id == "trading-analysis-round"
            or any(agent["role"] == "evaluator" for agent in self.registry.agents)
        )

        risk_veto = False
        risk_hard_breach = False
        if risk_agent is not None:
            risk_gate: dict[str, Any] = {
                "status": "PENDING",
                "veto": False,
                "hard_breach": False,
                "agent_id": risk_agent["id"],
                "task_id": self.registry.step_for(risk_agent["id"])["task_id"],
            }
        else:
            risk_gate = {
                "status": "NOT_APPLICABLE",
                "veto": False,
                "hard_breach": False,
                "agent_id": None,
                "task_id": None,
                "reason": "No separate risk_gate Agent is registered for this workflow; IDR/TAVA controls apply.",
            }
        if verifier_agent is not None:
            verification: dict[str, Any] = {
                "status": "PENDING",
                "score": None,
                "verified": False,
                "human_review_required": False,
                "agent_id": verifier_agent["id"],
                "task_id": self.registry.step_for(verifier_agent["id"])["task_id"],
            }
        else:
            verification = {
                "status": "UNAVAILABLE",
                "score": None,
                "verified": False,
                "human_review_required": False,
                "agent_id": None,
                "task_id": None,
                "reason": "No independent_verifier Agent is registered for this workflow.",
            }
        decision: dict[str, Any] | None = None
        decision_accepted = False
        research_report: dict[str, Any] | None = None
        governance_block = False
        publication_block_emitted = False
        interrupted = False
        release_info = release_metadata(self.config)
        if requires_release_manifest(self.config) and not release_info.get("manifest_valid"):
            governance_block = True
            add_manager_finding(
                make_finding(
                    "RELEASE_MANIFEST_INVALID",
                    "CRITICAL",
                    "GOVERNANCE",
                    "Release manifest does not match the runtime Agent registry; production round is blocked.",
                    "; ".join(release_info.get("manifest_errors") or ["release manifest missing or invalid"]),
                    "The round cannot be attributed to an approved release of Agent, prompt and Skill versions.",
                    "Update release-manifest.yaml and VERSION through the approved Git release process.",
                    source="governance",
                )
            )

        envelopes = build_task_envelopes(
            run_input,
            self.registry,
            as_of=format_timestamp(base_dt),
        )
        tasks: list[dict[str, Any]] = []
        tasks_by_agent: dict[str, dict[str, Any]] = {}
        inputs_payload = run_input.get("inputs") if isinstance(run_input.get("inputs"), dict) else {}
        for envelope in envelopes:
            agent = self.registry.require_agent(envelope["agent_id"])
            step = self.registry.step_for(envelope["agent_id"])
            input_payload = inputs_payload.get(envelope["input_ref"])
            entry: dict[str, Any] = {
                "task_id": envelope["task_id"],
                "agent_id": envelope["agent_id"],
                "agent_name": agent["name"],
                "agent_version": envelope["agent_version"],
                "role": agent["role"],
                "task_type": envelope["task_type"],
                "priority": str(step.get("priority") or "medium"),
                "dependencies": list(envelope["dependencies"]),
                "idempotency_key": envelope["idempotency_key"],
                "input_ref": envelope["input_ref"],
                "input_refs": [envelope["input_ref"]],
                "input_hash": sha256_data(input_payload) if input_payload is not None else None,
                "as_of": envelope["as_of"],
                "deadline_seconds": envelope["deadline_seconds"],
                "output_schema": agent["output_schema"],
                "model_config_ref": agent["model_config_ref"],
                "model": agent["model_config_ref"],
                "prompt_version": str(agent.get("prompt_version") or agent["version"]),
                "skills": list(agent.get("skills") or agent.get("responsibility") or []),
                "skills_used": [],
                "skill_executions": [],
                "responsibility": list(agent.get("responsibility") or []),
                "allowed_tools": list(agent["governance"].get("allowed_tools") or []),
                "owner": agent["owner"],
                "status": "PENDING",
                "evaluation_verdict": None,
                "accepted": False,
                "score": None,
                "evaluation": None,
                "agent_result": None,
                "standard_report": None,
                "execution_status": None,
                "issues": [],
                "improvement_suggestions": [],
                "started_at": None,
                "completed_at": None,
                "attempts": 0,
                "duration_ms": None,
                "token_usage": None,
                "clock_advance_ms": None,
                "output_hash": None,
                "error": None,
                "output_ref": None,
                "executed": False,
                "completed": False,
            }
            tasks.append(entry)
            tasks_by_agent[envelope["agent_id"]] = entry

        emit(
            "RUN_STARTED",
            status="RUNNING",
            details={
                "workflow_id": self.registry.workflow_id,
                "registry_hash": self.registry.registry_hash,
                "execution_mode": self.framework.get("execution_mode", "recommendation_only"),
                "config_versions": self.config.get("versions", {}),
                "data_validation": data_validation,
                "agent_count": len(self.registry.agents),
                "enabled_agent_count": len(self.registry.enabled_agents()),
                "adapter": adapter_name,
                "release_id": release_info.get("release_id"),
                "git_commit_sha": release_info.get("git_commit_sha"),
                "git_branch": release_info.get("git_branch"),
                "git_dirty": release_info.get("git_dirty"),
                "release_manifest_hash": release_info.get("manifest_hash"),
                "release_manifest_valid": release_info.get("manifest_valid"),
            },
        )
        emit(
            "DATA_VALIDATION",
            status=data_validation["status"],
            details={"data_validation": data_validation},
        )

        global_block = False
        global_error_code: str | None = None
        if data_validation["status"] == "FAIL":
            global_block = True
            if data_validation["stale_sources"] and data_validation["critical_stale"]:
                global_error_code = "CRITICAL_MARKET_DATA_STALE"
                add_manager_finding(
                    make_finding(
                        "CRITICAL_MARKET_DATA_STALE",
                        "CRITICAL",
                        "DATA_QUALITY",
                        "Critical market data is stale; the run is blocked.",
                        "stale_sources="
                        + ", ".join(data_validation["stale_sources"])
                        + ", critical_stale=true",
                        "Decisions based on stale critical market data are not reliable.",
                        "Refresh critical market data and re-run the workflow.",
                        source="manager",
                    )
                )
            elif data_validation["critical_missing"]:
                global_error_code = "CRITICAL_DATA_MISSING"
                add_manager_finding(
                    make_finding(
                        "CRITICAL_DATA_MISSING",
                        "CRITICAL",
                        "DATA_QUALITY",
                        "Critical data sources are missing; the run is blocked.",
                        "critical_missing=" + ", ".join(data_validation["critical_missing"]),
                        "The required analysis inputs are incomplete.",
                        "Restore the missing critical data and re-run the workflow.",
                        source="manager",
                    )
                )
            else:
                global_error_code = "DATA_VALIDATION_FAILED"
                add_manager_finding(
                    make_finding(
                        "DATA_VALIDATION_FAILED",
                        "CRITICAL",
                        "DATA_QUALITY",
                        "Data validation failed; the run is blocked.",
                        "data_validation.status=FAIL",
                        "The run cannot proceed with invalid input data.",
                        "Resolve the data validation failure and re-run the workflow.",
                        source="manager",
                    )
                )
        elif data_validation["status"] == "CONDITIONAL":
            add_condition("DATA_VALIDATION_CONDITIONAL")
            add_manager_finding(
                make_finding(
                    "DATA_VALIDATION_CONDITIONAL",
                    "MAJOR",
                    "DATA_QUALITY",
                    "Data validation returned CONDITIONAL.",
                    "stale_sources="
                    + (", ".join(data_validation["stale_sources"]) or "none")
                    + "; degraded_sources="
                    + (", ".join(data_validation["degraded_sources"]) or "none"),
                    "Outputs require disclosure and human review.",
                    "Review data-quality limitations before releasing results.",
                    source="manager",
                )
            )

        def apply_accepted_effects(
            agent: dict[str, Any],
            entry: dict[str, Any],
            *,
            emit_events: bool,
        ) -> None:
            nonlocal risk_veto, risk_hard_breach, risk_gate, verification
            nonlocal decision, decision_accepted, research_report
            nonlocal publication_block_emitted
            result = entry.get("agent_result")
            task_id = entry["task_id"]
            agent_id = entry["agent_id"]
            role = agent["role"]
            if not isinstance(result, dict):
                return

            if role == "risk_gate":
                veto = result.get("veto") is True
                hard_breach = result.get("hard_breach") is True
                effective_veto = veto or hard_breach
                risk_gate = {
                    "status": "VETOED" if effective_veto else "APPROVED",
                    "veto": effective_veto,
                    "hard_breach": hard_breach,
                    "agent_id": agent_id,
                    "task_id": task_id,
                    "summary": result.get("summary"),
                    "confidence": result.get("confidence"),
                    "evidence_refs": result.get("evidence_refs") or [],
                }
                if effective_veto:
                    risk_veto = True
                    risk_hard_breach = risk_hard_breach or hard_breach
                    code = "RISK_HARD_BREACH" if hard_breach else "RISK_VETO"
                    add_manager_finding(
                        make_finding(
                            code,
                            "CRITICAL",
                            "RISK",
                            "Risk Agent issued a veto on the recommendation."
                            if not hard_breach
                            else "Risk Agent detected a hard risk breach and issued a veto.",
                            f"task_id='{task_id}', veto={veto}, hard_breach={hard_breach}",
                            "The recommendation cannot be published or acted upon.",
                            "Honor the risk veto; do not publish or execute the recommendation.",
                            source="manager",
                        ),
                        agent_id=agent_id,
                        task_id=task_id,
                    )
                    if emit_events:
                        emit(
                            "RISK_VETO",
                            status="VETOED",
                            task_id=task_id,
                            agent_id=agent_id,
                            agent_version=entry["agent_version"],
                            details={"veto": veto, "hard_breach": hard_breach},
                        )

            elif role == "independent_verifier":
                raw_verification = result.get("verification") or {}
                status_value = str(raw_verification.get("status", "")).strip().upper()
                score_value = raw_verification.get("score")
                overall_release = str(
                    raw_verification.get("overall_release_verdict") or ""
                ).strip().upper()
                effective_status = (
                    overall_release
                    if overall_release in {"PASS", "CONDITIONAL", "FAIL"}
                    else status_value
                )
                if status_value == "PASS" and effective_status == "FAIL":
                    add_manager_finding(
                        make_finding(
                            "TAVA_VERDICT_INCONSISTENT",
                            "CRITICAL",
                            "VERIFICATION",
                            "TAVA reported status PASS while overall_release_verdict is FAIL.",
                            f"task_id='{task_id}', status='PASS', overall_release_verdict='FAIL'",
                            "Overall release verdict must not be PASS when data freshness or cross-Agent consistency fails.",
                            "Use the overall release verdict and block publication; correct TAVA verdict logic.",
                            source="manager",
                        ),
                        agent_id=agent_id,
                        task_id=task_id,
                    )
                    add_condition("TAVA_VERDICT_INCONSISTENT")
                status_value = effective_status
                verification = {
                    "status": status_value or "INVALID",
                    "score": score_value if _is_number(score_value) else None,
                    "calculation_score": raw_verification.get("calculation_score"),
                    "overall_release_verdict": overall_release or status_value or "INVALID",
                    "dimensions": copy.deepcopy(raw_verification.get("dimensions") or {}),
                    "data_age_hours": raw_verification.get("data_age_hours"),
                    "max_age_hours": raw_verification.get("max_age_hours"),
                    "cross_agent_conflict_detected": raw_verification.get(
                        "cross_agent_conflict_detected"
                    ),
                    "verified": False,
                    "human_review_required": status_value == "CONDITIONAL",
                    "agent_id": agent_id,
                    "task_id": task_id,
                    "report_ref": raw_verification.get("report_ref"),
                }
                if status_value == "FAIL":
                    add_manager_finding(
                        make_finding(
                            "TAVA_VERIFICATION_FAILED",
                            "CRITICAL",
                            "VERIFICATION",
                            "TAVA independent verification returned FAIL.",
                            f"task_id='{task_id}', verification_status='FAIL', score={score_value!r}",
                            "Publication is blocked; the result is not verified.",
                            "Resolve the TAVA findings and obtain a new independent verification.",
                            source="manager",
                        ),
                        agent_id=agent_id,
                        task_id=task_id,
                    )
                    if emit_events:
                        emit(
                            "PUBLICATION_BLOCKED",
                            status="BLOCKED",
                            task_id=task_id,
                            agent_id=agent_id,
                            agent_version=entry["agent_version"],
                            error="TAVA_FAIL",
                            details={"tava_status": "FAIL", "score": score_value},
                        )
                        publication_block_emitted = True
                elif status_value == "CONDITIONAL":
                    add_condition("TAVA_CONDITIONAL")
                    add_manager_finding(
                        make_finding(
                            "TAVA_VERIFICATION_CONDITIONAL",
                            "MAJOR",
                            "VERIFICATION",
                            "TAVA independent verification returned CONDITIONAL.",
                            f"task_id='{task_id}', verification_status='CONDITIONAL', score={score_value!r}",
                            "Outstanding verification issues require disclosure and human review.",
                            "Disclose unresolved verification issues and require named human approval.",
                            source="manager",
                        ),
                        agent_id=agent_id,
                        task_id=task_id,
                    )
                    if emit_events:
                        emit(
                            "TAVA_CONDITIONAL",
                            status="CONDITIONAL",
                            task_id=task_id,
                            agent_id=agent_id,
                            agent_version=entry["agent_version"],
                            details={"tava_status": "CONDITIONAL", "score": score_value},
                        )

            elif role == "decision":
                recommendation = result.get("recommendation") or {}
                action = (
                    str(recommendation.get("action", "")).strip().upper()
                    if isinstance(recommendation, dict)
                    else ""
                )
                disagreements = result.get("disagreements")
                decision = {
                    "agent_id": agent_id,
                    "task_id": task_id,
                    "action": action,
                    "recommendation": recommendation,
                    "summary": result.get("summary"),
                    "confidence": result.get("confidence"),
                    "disagreements": disagreements if isinstance(disagreements, list) else [],
                    "evidence_refs": result.get("evidence_refs") or [],
                    "accepted": True,
                    "rejection_reasons": [],
                }
                decision_accepted = True

            elif role == "report":
                report = result.get("report")
                research_report = {
                    "agent_id": agent_id,
                    "task_id": task_id,
                    "report": report if isinstance(report, dict) else {},
                    "summary": result.get("summary"),
                    "evidence_refs": result.get("evidence_refs") or [],
                    "accepted": True,
                }

        for envelope in envelopes:
            task_id = envelope["task_id"]
            agent_id = envelope["agent_id"]
            agent = self.registry.require_agent(agent_id)
            entry = tasks_by_agent[agent_id]

            emit("TASK_CREATED", task_id=task_id, agent_id=agent_id, agent_version=agent["version"], status="PENDING")

            if global_block:
                entry["status"] = "BLOCKED"
                entry["error"] = global_error_code or "DATA_VALIDATION_FAILED"
                emit(
                    "TASK_BLOCKED",
                    task_id=task_id,
                    agent_id=agent_id,
                    agent_version=agent["version"],
                    status="BLOCKED",
                    error=entry["error"],
                )
                if stop_after_task == task_id:
                    interrupted = True
                    break
                continue

            stored = self.state_store.get_task(envelope["idempotency_key"])
            if stored is not None and stored.get("status") == "ACCEPTED":
                stored_result = stored.get("agent_result")
                stored_quality = (
                    stored_result.get("data_quality")
                    if isinstance(stored_result, dict)
                    and isinstance(stored_result.get("data_quality"), dict)
                    else {}
                )
                stored_as_of = stored_quality.get("as_of")
                max_age_hours = float(
                    ((self.policies.get("data_quality") or {}).get("max_age_hours", 48))
                )
                stale_reuse = False
                if isinstance(stored_as_of, str) and stored_as_of.strip():
                    try:
                        stale_reuse = (
                            age_hours(parse_datetime(stored_as_of), base_dt)
                            > max_age_hours
                        )
                    except (TypeError, ValueError):
                        stale_reuse = False
                if stale_reuse:
                    entry["status"] = "BLOCKED"
                    entry["error"] = "STALE_STORED_OUTPUT"
                    add_manager_finding(
                        make_finding(
                            "STALE_STORED_OUTPUT",
                            "CRITICAL",
                            "DATA_QUALITY",
                            f"Stored accepted output for '{agent_id}' is stale and was rejected for reuse.",
                            f"task_id='{task_id}', stored data_quality.as_of='{stored_as_of}', max_age_hours={max_age_hours:g}",
                            "Reusing stale upstream outputs would propagate invalid dependencies.",
                            "Refresh data and re-run the Agent instead of reusing stale stored output.",
                            source="manager",
                        ),
                        agent_id=agent_id,
                        task_id=task_id,
                    )
                    emit(
                        "TASK_BLOCKED",
                        task_id=task_id,
                        agent_id=agent_id,
                        agent_version=agent["version"],
                        status="BLOCKED",
                        error="STALE_STORED_OUTPUT",
                        details={
                            "stored_as_of": stored_as_of,
                            "max_age_hours": max_age_hours,
                        },
                    )
                    if stop_after_task == task_id:
                        interrupted = True
                        break
                    continue
                for field in (
                    "status",
                    "evaluation_verdict",
                    "accepted",
                    "score",
                    "evaluation",
                    "agent_result",
                    "attempts",
                    "duration_ms",
                    "token_usage",
                    "error",
                    "output_ref",
                    "executed",
                    "completed",
                    "started_at",
                    "completed_at",
                    "standard_report",
                    "execution_status",
                    "model",
                    "prompt_version",
                    "skills_used",
                    "skill_executions",
                    "issues",
                    "improvement_suggestions",
                    "output_hash",
                    "input_hash",
                    "input_refs",
                    "clock_advance_ms",
                ):
                    entry[field] = copy.deepcopy(stored.get(field))
                reuse_advance = entry.get("clock_advance_ms")
                if reuse_advance is None:
                    reuse_advance = entry.get("duration_ms")
                clock.advance_ms(reuse_advance)
                evaluation = entry.get("evaluation") or {}
                for condition in evaluation.get("conditions") or []:
                    add_condition(condition)
                emit(
                    "TASK_REUSED",
                    task_id=task_id,
                    agent_id=agent_id,
                    agent_version=agent["version"],
                    status="ACCEPTED",
                    attempt=entry.get("attempts"),
                    duration_ms=entry.get("duration_ms"),
                    token_usage=entry.get("token_usage"),
                    output_ref=entry.get("output_ref"),
                    details={
                        "verdict": entry.get("evaluation_verdict"),
                        "score": entry.get("score"),
                        "idempotency_key": envelope["idempotency_key"],
                    },
                )
                apply_accepted_effects(agent, entry, emit_events=False)
                if stop_after_task == task_id:
                    interrupted = True
                    break
                continue

            if not agent.get("enabled", True):
                entry["status"] = "BLOCKED"
                entry["error"] = "AGENT_DISABLED"
                add_manager_finding(
                    make_finding(
                        "AGENT_DISABLED",
                        "CRITICAL",
                        "ORCHESTRATION",
                        f"Agent '{agent_id}' is disabled in the registry.",
                        f"agent_id='{agent_id}', enabled=false",
                        "The required workflow task cannot be executed.",
                        "Enable the registered Agent or remove it from the governed workflow.",
                        source="manager",
                    ),
                    agent_id=agent_id,
                    task_id=task_id,
                )
                emit(
                    "TASK_BLOCKED",
                    task_id=task_id,
                    agent_id=agent_id,
                    agent_version=agent["version"],
                    status="BLOCKED",
                    error="AGENT_DISABLED",
                )
                if stop_after_task == task_id:
                    interrupted = True
                    break
                continue

            failed_dependencies = []
            for dependency in envelope["dependencies"]:
                dep_entry = tasks_by_agent[dependency]
                if dep_entry.get("status") != "ACCEPTED":
                    failed_dependencies.append(f"{dependency}:{dep_entry.get('status')}")
            if failed_dependencies:
                entry["status"] = "BLOCKED"
                entry["error"] = "DEPENDENCY_FAILED"
                emit(
                    "TASK_BLOCKED",
                    task_id=task_id,
                    agent_id=agent_id,
                    agent_version=agent["version"],
                    status="BLOCKED",
                    error="DEPENDENCY_FAILED",
                    details={"failed_dependencies": failed_dependencies},
                )
                if stop_after_task == task_id:
                    interrupted = True
                    break
                continue

            if agent["role"] == "report":
                report_block_reasons: list[str] = []
                if risk_veto:
                    report_block_reasons.append("RISK_VETO")
                if verification.get("status") in {"FAIL", "UNAVAILABLE", "INVALID"}:
                    report_block_reasons.append(f"TAVA_{verification.get('status')}")
                if not decision_accepted:
                    report_block_reasons.append("NO_FINAL_DECISION")
                if report_block_reasons:
                    entry["status"] = "BLOCKED"
                    entry["error"] = "UPSTREAM_GATE_BLOCKED"
                    emit(
                        "TASK_BLOCKED",
                        task_id=task_id,
                        agent_id=agent_id,
                        agent_version=agent["version"],
                        status="BLOCKED",
                        error="UPSTREAM_GATE_BLOCKED",
                        details={"reasons": report_block_reasons},
                    )
                    if stop_after_task == task_id:
                        interrupted = True
                        break
                    continue

            emit(
                "TASK_ASSIGNED",
                task_id=task_id,
                agent_id=agent_id,
                agent_version=agent["version"],
                status="ASSIGNED",
            )

            execution_config = execution_map.get(agent_id)
            if not isinstance(execution_config, dict):
                execution_config = {}
            outcome = orchestrator.dispatch(envelope, agent, execution_config)
            entry["attempts"] = outcome["attempts"]
            entry["duration_ms"] = outcome["duration_ms"]
            entry["token_usage"] = outcome["token_usage"]
            entry["clock_advance_ms"] = outcome.get("clock_advance_ms")
            entry["error"] = outcome["error"]
            entry["output_ref"] = outcome["output_ref"]
            entry["executed"] = bool(outcome["executed"])
            entry["completed"] = bool(outcome["completed"])
            entry["started_at"] = outcome.get("started_at")
            entry["completed_at"] = outcome.get("completed_at")

            if outcome["status"] == "TIMED_OUT":
                entry["status"] = "TIMED_OUT"
                add_manager_finding(
                    make_finding(
                        "AGENT_TIMEOUT",
                        "CRITICAL",
                        "EXECUTION",
                        f"Agent '{agent_id}' timed out after {outcome['attempts']} attempt(s).",
                        f"task_id='{task_id}', attempts={outcome['attempts']}, error='AGENT_TIMEOUT'",
                        "The required task did not complete and downstream tasks cannot proceed.",
                        "Retry within budget or escalate; do not publish results dependent on this task.",
                        source="manager",
                    ),
                    agent_id=agent_id,
                    task_id=task_id,
                )
                if stop_after_task == task_id:
                    interrupted = True
                    break
                continue

            if outcome["status"] == "FAILED":
                entry["status"] = "FAILED"
                code = "AGENT_UNAVAILABLE" if outcome["error"] == "AGENT_UNAVAILABLE" else "AGENT_FAILED"
                add_manager_finding(
                    make_finding(
                        code,
                        "CRITICAL",
                        "EXECUTION",
                        f"Agent '{agent_id}' failed during execution ({outcome['error']}).",
                        f"task_id='{task_id}', error='{outcome['error']}'",
                        "No valid output was produced; dependent tasks and publication are blocked.",
                        "Restore the Agent runtime and re-run the governed workflow.",
                        source="manager",
                    ),
                    agent_id=agent_id,
                    task_id=task_id,
                )
                if stop_after_task == task_id:
                    interrupted = True
                    break
                continue

            result = outcome["result"]
            standard_report = None
            if looks_like_standard_report(result):
                standard_report = copy.deepcopy(result)
                normalized, standard_errors = normalize_standard_report(
                    result,
                    envelope=envelope,
                    agent=agent,
                    run_input=run_input,
                    workflow_id=self.registry.workflow_id,
                )
                entry["standard_report"] = standard_report
                if standard_errors or normalized is None:
                    entry["standard_report_errors"] = standard_errors
                    result = {
                        "run_id": envelope["run_id"],
                        "task_id": envelope["task_id"],
                        "agent_id": envelope["agent_id"],
                        "status": "COMPLETED",
                    }
                else:
                    result = normalized
            entry["agent_result"] = result
            report_source: dict[str, Any] = (
                standard_report
                if isinstance(standard_report, dict)
                else (result if isinstance(result, dict) else {})
            )
            entry["model"] = (
                report_source.get("model")
                or entry.get("model")
                or agent.get("model_config_ref")
            )
            entry["prompt_version"] = (
                report_source.get("prompt_version")
                or entry.get("prompt_version")
                or agent.get("prompt_version")
                or agent.get("version")
            )
            entry["skills_used"] = (
                list(report_source.get("skills_used"))
                if isinstance(report_source.get("skills_used"), list)
                else []
            )
            entry["issues"] = (
                list(report_source.get("issues"))
                if isinstance(report_source.get("issues"), list)
                else []
            )
            entry["improvement_suggestions"] = (
                list(report_source.get("improvement_suggestions"))
                if isinstance(report_source.get("improvement_suggestions"), list)
                else []
            )
            entry["execution_status"] = report_source.get("execution_status")
            entry["input_refs"] = (
                list(report_source.get("input_refs"))
                if isinstance(report_source.get("input_refs"), list)
                else entry.get("input_refs") or [envelope["input_ref"]]
            )
            entry["skill_executions"] = extract_skill_executions(
                report_source,
                task_id=task_id,
                run_id=run_id,
                agent=agent,
                input_ref=envelope["input_ref"],
                output_ref=entry.get("output_ref"),
                started_at=entry.get("started_at"),
                completed_at=entry.get("completed_at"),
            )
            try:
                entry["output_hash"] = sha256_data(result)
            except (TypeError, ValueError):
                entry["output_hash"] = None
            emit(
                "TASK_REVIEWING",
                task_id=task_id,
                agent_id=agent_id,
                agent_version=agent["version"],
                status="REVIEWING",
            )
            macro_entry = tasks_by_agent.get(macro_agent["id"]) if macro_agent else None
            macro_result = macro_entry.get("agent_result") if macro_entry else None
            macro_direction = (
                macro_result.get("direction") if isinstance(macro_result, dict) else None
            )
            if macro_direction is None and isinstance(macro_result, dict):
                macro_result_body = macro_result.get("result")
                if isinstance(macro_result_body, dict):
                    macro_direction = macro_result_body.get("direction") or macro_result_body.get("outlook")
            upstream_blockers = collect_upstream_blockers(tasks)
            validation = validate_result(
                result,
                envelope=envelope,
                agent=agent,
                registry=self.registry,
                config=self.config,
                run_input=run_input,
                context={
                    "risk_veto": risk_veto,
                    "run_timestamp": base_dt,
                    "macro_direction": macro_direction,
                    "upstream_blockers": upstream_blockers,
                },
            )
            if validation.get("governance_violation"):
                governance_block = True
            evaluation = evaluate_result(
                result if isinstance(result, dict) else {},
                validation,
                envelope=envelope,
                agent=agent,
                config=self.config,
                execution_metrics={
                    "duration_ms": outcome["duration_ms"],
                    "token_usage": outcome["token_usage"],
                },
                run_input=run_input,
                context={"evaluated_at": clock.timestamp()},
            )
            entry["evaluation"] = evaluation
            entry["evaluation_verdict"] = evaluation["verdict"]
            entry["accepted"] = bool(evaluation["accepted"])
            entry["score"] = evaluation["score"]
            for condition in evaluation.get("conditions") or []:
                add_condition(condition)

            hard_violations = evaluation.get("hard_policy_violations") or []
            if not evaluation["accepted"]:
                if any(code in DATA_BLOCK_CODES for code in hard_violations):
                    entry["status"] = "BLOCKED"
                    entry["error"] = next(
                        code for code in hard_violations if code in DATA_BLOCK_CODES
                    )
                    emit(
                        "TASK_BLOCKED",
                        task_id=task_id,
                        agent_id=agent_id,
                        agent_version=agent["version"],
                        status="BLOCKED",
                        error=entry["error"],
                        details={
                            "verdict": evaluation["verdict"],
                            "score": evaluation["score"],
                            "hard_policy_violations": hard_violations,
                        },
                    )
                else:
                    entry["status"] = "REJECTED"
                    entry["error"] = hard_violations[0] if hard_violations else "EVALUATION_REJECTED"
                    emit(
                        "TASK_REJECTED",
                        task_id=task_id,
                        agent_id=agent_id,
                        agent_version=agent["version"],
                        status="REJECTED",
                        error=entry["error"],
                        details={
                            "verdict": evaluation["verdict"],
                            "score": evaluation["score"],
                            "hard_policy_violations": hard_violations,
                        },
                    )
            else:
                entry["status"] = "ACCEPTED"
                entry["error"] = None
                emit(
                    "TASK_ACCEPTED",
                    task_id=task_id,
                    agent_id=agent_id,
                    agent_version=agent["version"],
                    status="ACCEPTED",
                    output_ref=entry["output_ref"],
                    details={
                        "verdict": evaluation["verdict"],
                        "score": evaluation["score"],
                        "conditions": evaluation.get("conditions") or [],
                    },
                )

            if not entry.get("execution_status") or entry["status"] != "ACCEPTED":
                execution_status_map = {
                    "ACCEPTED": "success",
                    "BLOCKED": "blocked",
                    "FAILED": "failed",
                    "TIMED_OUT": "failed",
                    "REJECTED": "failed",
                }
                entry["execution_status"] = execution_status_map.get(entry["status"], "unknown")

            if entry["status"] == "ACCEPTED":
                self.state_store.save_task(envelope["idempotency_key"], copy.deepcopy(entry))
                apply_accepted_effects(agent, entry, emit_events=True)
            else:
                if agent["role"] == "risk_gate" and isinstance(result, dict):
                    safety_veto = result.get("veto") is True or result.get("hard_breach") is True
                    if safety_veto:
                        hard_breach = result.get("hard_breach") is True
                        risk_veto = True
                        risk_hard_breach = risk_hard_breach or hard_breach
                        risk_gate = {
                            "status": "VETOED",
                            "veto": True,
                            "hard_breach": hard_breach,
                            "agent_id": agent_id,
                            "task_id": task_id,
                            "summary": result.get("summary"),
                            "confidence": result.get("confidence"),
                            "evidence_refs": result.get("evidence_refs") or [],
                        }
                        code = "RISK_HARD_BREACH" if hard_breach else "RISK_VETO"
                        add_manager_finding(
                            make_finding(
                                code,
                                "CRITICAL",
                                "RISK",
                                "Risk Agent issued an effective veto even though its output failed evaluation.",
                                f"task_id='{task_id}', veto={result.get('veto')}, hard_breach={result.get('hard_breach')}",
                                "The recommendation cannot be published or acted upon.",
                                "Honor the risk veto and reject the affected output.",
                                source="manager",
                            ),
                            agent_id=agent_id,
                            task_id=task_id,
                        )
                        emit(
                            "RISK_VETO",
                            status="VETOED",
                            task_id=task_id,
                            agent_id=agent_id,
                            agent_version=agent["version"],
                            details={"veto": True, "hard_breach": hard_breach, "after_evaluation_failure": True},
                        )
                elif agent["role"] == "decision" and isinstance(result, dict):
                    recommendation = result.get("recommendation")
                    if isinstance(recommendation, dict):
                        action = str(recommendation.get("action", "")).strip().upper()
                        disagreements = result.get("disagreements")
                        decision = {
                            "agent_id": agent_id,
                            "task_id": task_id,
                            "action": action,
                            "recommendation": recommendation,
                            "summary": result.get("summary"),
                            "confidence": result.get("confidence"),
                            "disagreements": disagreements if isinstance(disagreements, list) else [],
                            "evidence_refs": result.get("evidence_refs") or [],
                            "accepted": False,
                            "rejection_reasons": hard_violations or ["EVALUATION_REJECTED"],
                        }
                        decision_accepted = False

            if stop_after_task == task_id:
                interrupted = True
                break

        # Controlled improvement proposal (separate from normal execution).
        improvement_outcome: dict[str, Any] | None = None
        proposal = run_input.get("improvement_proposal")
        if proposal is not None:
            improvement_outcome = evaluate_proposal(
                proposal,
                self.config,
                timestamp=clock.timestamp(),
            )
            emit(
                "IMPROVEMENT_EVALUATED",
                status=improvement_outcome.get("status"),
                details={
                    "proposal_id": improvement_outcome.get("proposal_id"),
                    "status": improvement_outcome.get("status"),
                    "deployed": improvement_outcome.get("deployed"),
                    "reasons": improvement_outcome.get("reasons"),
                    "violations": improvement_outcome.get("violations"),
                },
            )
            self.state_store.save_improvement(
                str(improvement_outcome.get("proposal_id")),
                improvement_outcome,
            )
            if improvement_outcome.get("governance_violation"):
                governance_block = True
                violations = improvement_outcome.get("violations") or []
                add_manager_finding(
                    make_finding(
                        "GOVERNANCE_VIOLATION",
                        "CRITICAL",
                        "GOVERNANCE",
                        "Improvement proposal violated governance controls and was blocked.",
                        "proposal_id='{}', violations={}, reasons={}".format(
                            improvement_outcome.get("proposal_id"),
                            ", ".join(violations) if violations else "none",
                            ", ".join(improvement_outcome.get("reasons") or []) or "none",
                        ),
                        "Unauthorized production modification cannot be accepted.",
                        "Route improvements through the Improvement Agent and named human approval.",
                        source="governance",
                    )
                )
                emit(
                    "GOVERNANCE_VIOLATION",
                    status="BLOCKED",
                    details={
                        "proposal_id": improvement_outcome.get("proposal_id"),
                        "violations": violations,
                    },
                )

        improvement_records = [
            copy.deepcopy(self.state_store.data.get("improvements", {})[key])
            for key in sorted(self.state_store.data.get("improvements", {}))
            if isinstance(self.state_store.data.get("improvements", {}).get(key), dict)
        ]
        open_statuses = {
            "PROPOSED",
            "DETECTED",
            "DIAGNOSED",
            "BENCHMARKED",
            "SHADOWED",
            "PENDING_APPROVAL",
            "AWAITING_HUMAN_APPROVAL",
        }
        improvement_open = [
            record for record in improvement_records if record.get("status") in open_statuses
        ]
        improvement_pipeline = {
            "identified": sum(
                1
                for record in improvement_records
                if record.get("status") in {"PROPOSED", "DETECTED", "DIAGNOSED"}
            ),
            "under_testing": sum(
                1
                for record in improvement_records
                if record.get("status") in {"BENCHMARKED", "SHADOWED", "TESTING"}
            ),
            "awaiting_approval": sum(
                1
                for record in improvement_records
                if record.get("status") == "PENDING_APPROVAL"
            ),
            "released": sum(
                1 for record in improvement_records if record.get("status") == "DEPLOYED"
            ),
            "rejected_or_blocked": sum(
                1
                for record in improvement_records
                if record.get("status") in {"REJECTED", "BLOCKED"}
            ),
        }
        improvement_center = {
            "records": improvement_records,
            "open_items": improvement_open,
            "open_count": len(improvement_open),
            "pipeline": improvement_pipeline,
        }

        next_round_proposal: dict[str, Any] | None = None
        for entry in tasks:
            if entry.get("role") != "report":
                continue
            agent_result = entry.get("agent_result")
            if not isinstance(agent_result, dict) or not entry.get("accepted"):
                continue
            candidate = agent_result.get("next_round_proposal")
            report_payload = agent_result.get("report")
            if not isinstance(candidate, dict) and isinstance(report_payload, dict):
                candidate = report_payload.get("next_round_proposal")
            if isinstance(candidate, dict):
                next_round_proposal = copy.deepcopy(candidate)
                break

        if is_round_workflow:
            round_records = build_round_improvement_records(
                tasks,
                round_id=run_id,
                timestamp=clock.timestamp(),
            )
            round_issues = round_records["issues"]
            round_improvement_tasks = round_records["improvement_tasks"]
        else:
            round_issues = []
            round_improvement_tasks = []

        round_improvement_records: list[dict[str, Any]] = []
        for task in round_improvement_tasks:
            if not isinstance(task, dict):
                continue
            round_improvement_records.append(
                {
                    "proposal_id": task.get("task_id"),
                    "agent_id": task.get("agent_id"),
                    "from_version": task.get("agent_version"),
                    "to_version": None,
                    "author": "management-agent",
                    "author_role": "improvement",
                    "target": str(task.get("category") or "workflow").lower(),
                    "summary": task.get("problem"),
                    "priority": task.get("priority"),
                    "category": task.get("category"),
                    "problem": task.get("problem"),
                    "evidence": task.get("evidence"),
                    "root_cause": task.get("root_cause"),
                    "proposed_solution": task.get("proposed_change"),
                    "expected_improvement": task.get("expected_improvement"),
                    "evaluated_at": task.get("created_at"),
                    "status": "PENDING_APPROVAL",
                    "deployed": False,
                    "deployment_authorized": False,
                    "production_change_applied": False,
                    "governance_violation": False,
                    "benchmark_passed": False,
                    "shadow_passed": False,
                    "human_approved": False,
                    "approved_by": [],
                    "reasons": ["HUMAN_APPROVAL_REQUIRED"],
                    "violations": [],
                    "lifecycle": ["PROPOSED", "AWAITING_HUMAN_APPROVAL"],
                    "rollback_to": task.get("agent_version"),
                    "next_version": task.get("agent_version"),
                    "monitor_required": False,
                    "human_approval_required": True,
                    "issue_id": task.get("issue_id"),
                    "linked_issue_ids": task.get("linked_issue_ids") or [],
                    "proposed_change": task.get("proposed_change"),
                    "acceptance_criteria": task.get("acceptance_criteria"),
                    "regression_tests": task.get("regression_tests"),
                    "approval_status": task.get("approval_status"),
                    "source": "round_improvement_task",
                    "human_approval_record": {
                        "approved": False,
                        "approved_by": [],
                        "approvals": [],
                    },
                    "deployment_history": [],
                }
            )
        improvement_records = improvement_records + round_improvement_records
        improvement_open = [
            record for record in improvement_records if record.get("status") in open_statuses
        ]
        improvement_pipeline = {
            "identified": sum(
                1
                for record in improvement_records
                if record.get("status") in {"PROPOSED", "DETECTED", "DIAGNOSED"}
            ),
            "under_testing": sum(
                1
                for record in improvement_records
                if record.get("status") in {"BENCHMARKED", "SHADOWED", "TESTING"}
            ),
            "awaiting_approval": sum(
                1
                for record in improvement_records
                if record.get("status") == "PENDING_APPROVAL"
            ),
            "released": sum(
                1 for record in improvement_records if record.get("status") == "DEPLOYED"
            ),
            "rejected_or_blocked": sum(
                1
                for record in improvement_records
                if record.get("status") in {"REJECTED", "BLOCKED"}
            ),
        }
        improvement_center = {
            "records": improvement_records,
            "open_items": improvement_open,
            "open_count": len(improvement_open),
            "pipeline": improvement_pipeline,
            "round_issues": round_issues,
            "round_improvement_tasks": round_improvement_tasks,
        }

        # Finalize run-level state for tasks that did not complete.
        risk_entry = tasks_by_agent.get(risk_agent["id"]) if risk_agent else None
        if risk_entry is not None and risk_gate.get("status") == "PENDING":
            if risk_entry["status"] in {"FAILED", "TIMED_OUT", "REJECTED"}:
                risk_gate.update(
                    {
                        "status": "UNAVAILABLE",
                        "veto": False,
                        "hard_breach": False,
                        "reason": risk_entry.get("error"),
                    }
                )
            elif risk_entry["status"] in {"BLOCKED", "PENDING"}:
                risk_gate.update(
                    {
                        "status": "BLOCKED" if risk_entry["status"] == "BLOCKED" else "PENDING",
                        "veto": False,
                        "hard_breach": False,
                        "reason": risk_entry.get("error"),
                    }
                )

        tava_entry = tasks_by_agent.get(verifier_agent["id"]) if verifier_agent else None
        if tava_entry is not None and verification.get("status") == "PENDING":
            if tava_entry["status"] in {"FAILED", "TIMED_OUT"}:
                verification.update(
                    {
                        "status": "UNAVAILABLE",
                        "verified": False,
                        "human_review_required": False,
                        "reason": tava_entry.get("error"),
                    }
                )
                add_manager_finding(
                    make_finding(
                        "TAVA_UNAVAILABLE",
                        "CRITICAL",
                        "VERIFICATION",
                        "TAVA independent verification agent is unavailable.",
                        f"task_id='{tava_entry['task_id']}', status='{tava_entry['status']}', error={tava_entry.get('error')!r}",
                        "Publication is blocked because independent verification could not be completed.",
                        "Restore TAVA availability and re-run verification before publication.",
                        source="manager",
                    ),
                    agent_id=tava_entry["agent_id"],
                    task_id=tava_entry["task_id"],
                )
            elif tava_entry["status"] == "REJECTED":
                verification.update(
                    {
                        "status": "INVALID",
                        "verified": False,
                        "human_review_required": False,
                        "reason": tava_entry.get("error"),
                    }
                )
                add_manager_finding(
                    make_finding(
                        "TAVA_INVALID",
                        "CRITICAL",
                        "VERIFICATION",
                        "TAVA independent verification output is invalid.",
                        f"task_id='{tava_entry['task_id']}', error={tava_entry.get('error')!r}",
                        "Publication is blocked because verification output failed evaluation.",
                        "Correct the verification output contract and re-run TAVA.",
                        source="manager",
                    ),
                    agent_id=tava_entry["agent_id"],
                    task_id=tava_entry["task_id"],
                )
            elif tava_entry["status"] == "BLOCKED":
                verification.update(
                    {
                        "status": "BLOCKED",
                        "verified": False,
                        "human_review_required": False,
                        "reason": tava_entry.get("error"),
                    }
                )

        conflicts = detect_conflicts(tasks, verification=verification)
        critical_conflicts = [
            item
            for item in conflicts
            if str(item.get("severity") or "").upper() == "CRITICAL"
        ]
        for item in conflicts:
            severity = str(item.get("severity") or "MAJOR").upper()
            add_manager_finding(
                make_finding(
                    str(item.get("type") or "CROSS_AGENT_CONFLICT"),
                    severity,
                    "CROSS_AGENT",
                    str(item.get("description") or "Cross-Agent contradiction detected."),
                    f"conflict_id='{item.get('conflict_id')}', agents={item.get('agents')}, evidence_refs={item.get('evidence_refs')}",
                    "Cross-Agent contradictions must be resolved before investment recommendation release.",
                    "Reject/block the affected recommendation, refresh data and run a corrective governed round.",
                    source="evaluator",
                )
            )

        domain_evaluations: dict[str, dict[str, Any]] = {}
        for entry in tasks:
            if entry.get("role") != "evaluator":
                continue
            evaluator_result = entry.get("agent_result")
            if isinstance(evaluator_result, dict):
                for item in evaluator_result.get("agent_evaluations") or []:
                    if isinstance(item, dict) and item.get("agent_id"):
                        domain_evaluations[str(item["agent_id"])] = item
        quality_scorecards: dict[str, dict[str, Any]] = {}
        for entry in tasks:
            evaluation = entry.get("evaluation") if isinstance(entry.get("evaluation"), dict) else {}
            acceptance_score = evaluation.get("score", entry.get("score"))
            domain_item = domain_evaluations.get(str(entry.get("agent_id")), {})
            entry["execution_acceptance_score"] = acceptance_score
            entry["domain_quality_score"] = domain_item.get("quality_score")
            entry["domain_quality_assessment"] = domain_item.get("assessment")
            entry["domain_quality_main_issue"] = domain_item.get("main_issue")
            if entry["status"] == "BLOCKED":
                governance_verdict = "BLOCKED"
            elif entry["status"] in {"REJECTED", "FAILED", "TIMED_OUT"}:
                governance_verdict = "FAIL"
            elif evaluation.get("conditions"):
                governance_verdict = "CONDITIONAL"
            elif evaluation:
                governance_verdict = "PASS"
            else:
                governance_verdict = "NOT_EVALUATED"
            entry["governance_verdict"] = governance_verdict
            entry["efficiency_incomplete"] = any(
                isinstance(finding, dict)
                and finding.get("code") == "MISSING_EXECUTION_METRICS"
                for finding in (evaluation.get("findings") or [])
            )
            quality_scorecards[str(entry.get("agent_id"))] = {
                "agent_id": entry.get("agent_id"),
                "agent_version": entry.get("agent_version"),
                "execution_acceptance_score": acceptance_score,
                "domain_quality_score": entry.get("domain_quality_score"),
                "domain_quality_assessment": entry.get("domain_quality_assessment"),
                "domain_quality_main_issue": entry.get("domain_quality_main_issue"),
                "governance_verdict": governance_verdict,
                "efficiency_incomplete": entry.get("efficiency_incomplete"),
            }

        all_tasks_accepted = all(entry["status"] == "ACCEPTED" for entry in tasks)
        tava_status = verification.get("status")
        tava_overall_release = str(
            verification.get("overall_release_verdict") or tava_status or ""
        ).upper()
        risk_gate_status = risk_gate.get("status")
        publication_blocked = bool(
            global_block
            or governance_block
            or risk_veto
            or not decision_accepted
            or not all_tasks_accepted
            or tava_status in {"FAIL", "UNAVAILABLE", "INVALID", "BLOCKED", "PENDING"}
            or tava_overall_release in {"FAIL", "BLOCKED", "INVALID", "UNAVAILABLE", "PENDING"}
            or (
                risk_agent is not None
                and not risk_veto
                and risk_gate_status != "APPROVED"
            )
            or bool(critical_conflicts)
        )

        if interrupted:
            status = "INCOMPLETE"
        elif governance_block:
            status = "BLOCKED"
        elif risk_veto:
            status = "VETOED"
        elif publication_blocked:
            status = "BLOCKED"
        elif conditions:
            status = "CONDITIONAL"
        else:
            status = "READY_FOR_REVIEW"

        review_allowed = status in {"READY_FOR_REVIEW", "CONDITIONAL"}
        raw_human_approval_gate = run_input.get("human_approval") or {}
        human_approved = raw_human_approval_gate.get("approved") is True
        publication_block_reasons: list[str] = []
        if status == "CONDITIONAL":
            publication_block_reasons.append("OVERALL_STATUS_CONDITIONAL")
        elif status != "READY_FOR_REVIEW":
            publication_block_reasons.append(f"OVERALL_STATUS_{status}")
        if tava_status != "PASS" or tava_overall_release != "PASS":
            publication_block_reasons.append("TAVA_VERIFICATION_NOT_PASS")
        if risk_veto:
            publication_block_reasons.append("RISK_VETO")
        if global_block:
            publication_block_reasons.append("DATA_VALIDATION_BLOCKED")
        if governance_block:
            publication_block_reasons.append("GOVERNANCE_BLOCKED")
        if not all_tasks_accepted:
            publication_block_reasons.append("REQUIRED_TASKS_NOT_ACCEPTED")
        if not decision_accepted:
            publication_block_reasons.append("NO_ACCEPTED_DECISION")
        if critical_conflicts:
            publication_block_reasons.append("CROSS_AGENT_CONFLICT")
        if not human_approved:
            publication_block_reasons.append("HUMAN_APPROVAL_NOT_RECORDED")
        publication_block_reasons = list(dict.fromkeys(publication_block_reasons))
        publication_allowed = bool(
            review_allowed
            and status == "READY_FOR_REVIEW"
            and tava_status == "PASS"
            and tava_overall_release == "PASS"
            and human_approved
            and all_tasks_accepted
            and decision_accepted
            and not global_block
            and not governance_block
            and not risk_veto
            and not publication_blocked
            and not critical_conflicts
            and not publication_block_reasons
        )
        if publication_allowed:
            release_status = "RELEASE_AUTHORIZED"
        elif review_allowed:
            release_status = "INTERNAL_REVIEW_ONLY"
        else:
            release_status = "NOT_PERMITTED"

        verification["verified"] = bool(
            tava_status == "PASS"
            and tava_overall_release == "PASS"
            and not risk_veto
            and not publication_blocked
            and not critical_conflicts
        )
        verification["human_review_required"] = bool(
            verification.get("human_review_required") or status == "CONDITIONAL"
        )
        verification["overall_release_verdict"] = tava_overall_release or tava_status

        if status in {"BLOCKED", "VETOED"} and not publication_block_emitted:
            emit(
                "PUBLICATION_BLOCKED",
                status=status,
                error="PUBLICATION_BLOCKED",
                details={
                    "status": status,
                    "risk_veto": risk_veto,
                    "tava_status": tava_status,
                },
            )
            publication_block_emitted = True

        # Merge findings with stable global IDs.
        merged_findings: list[dict[str, Any]] = []
        for finding in manager_findings:
            item = dict(finding)
            merged_findings.append(item)
        for entry in tasks:
            evaluation = entry.get("evaluation")
            if not isinstance(evaluation, dict):
                continue
            for finding in evaluation.get("findings") or []:
                item = dict(finding)
                old_id = item.get("finding_id")
                if old_id:
                    item["evaluation_finding_id"] = old_id
                item.setdefault("agent_id", entry["agent_id"])
                item.setdefault("task_id", entry["task_id"])
                item.setdefault("source", "evaluator")
                merged_findings.append(item)
        merged_findings = assign_finding_ids(merged_findings, prefix="F", start=1)

        if status == "READY_FOR_REVIEW":
            recommendations = [
                "Obtain named human approval before releasing the research report.",
                "The framework is recommendation-only; no trades were executed.",
            ]
        elif status == "CONDITIONAL":
            recommendations = [
                "Internal review only: publication as an approved investment recommendation is not permitted while overall status is CONDITIONAL.",
                "Resolve conditional findings and cross-Agent conflicts in a corrective round before requesting human release approval.",
                "The framework is recommendation-only; no trades were executed.",
            ]
        elif status == "VETOED":
            recommendations = [
                "Do not publish or act on a vetoed recommendation.",
                "Resolve the risk hard veto through a new governed run.",
                "The framework is recommendation-only; no trades were executed.",
            ]
        elif status == "INCOMPLETE":
            recommendations = [
                "Resume the workflow with the same run input and idempotency key.",
                "The framework is recommendation-only; no trades were executed.",
            ]
        else:
            recommendations = [
                "Resolve blocking findings and re-run the governed workflow.",
                "Do not publish a blocked research report.",
                "The framework is recommendation-only; no trades were executed.",
            ]

        metrics = compute_metrics(tasks, improvement_outcome)
        acceptance_scores = [
            float(item["execution_acceptance_score"])
            for item in quality_scorecards.values()
            if _is_number(item.get("execution_acceptance_score"))
        ]
        domain_scores = [
            float(item["domain_quality_score"])
            for item in quality_scorecards.values()
            if _is_number(item.get("domain_quality_score"))
        ]
        governance_values = [
            str(item.get("governance_verdict") or "")
            for item in quality_scorecards.values()
        ]
        metrics.update(
            {
                "execution_acceptance_average": round(
                    sum(acceptance_scores) / len(acceptance_scores), 2
                )
                if acceptance_scores
                else None,
                "domain_quality_average": round(
                    sum(domain_scores) / len(domain_scores), 2
                )
                if domain_scores
                else None,
                "governance_pass_rate": round(
                    sum(1 for value in governance_values if value == "PASS")
                    / len(governance_values),
                    4,
                )
                if governance_values
                else 0.0,
                "quality_score_definitions": {
                    "execution_acceptance_score": "Did the Agent execute and satisfy its output contract?",
                    "domain_quality_score": "Independent evaluator domain quality score",
                    "governance_verdict": "PASS / CONDITIONAL / FAIL / BLOCKED governance eligibility for downstream use",
                },
            }
        )
        framework_section = {
            "name": FRAMEWORK_NAME,
            "version": FRAMEWORK_VERSION,
            "phase": PHASE,
        }
        completed_at = clock.timestamp()
        round_identity = self.round_store.round_identity(run_id)
        round_info = {
            "round_id": run_id,
            "round_number": round_identity.get("round_number"),
            "revision": round_identity.get("revision"),
            "workflow_id": self.registry.workflow_id,
            "workflow_version": str((self.config.get("versions") or {}).get("workflow")),
        }
        inputs_payload = run_input.get("inputs") if isinstance(run_input.get("inputs"), dict) else {}
        inputs_hash = sha256_data(inputs_payload)
        market_data_meta = {
            "as_of": run_input.get("as_of") or format_timestamp(base_dt),
            "inputs_hash": inputs_hash,
            "input_refs": sorted(inputs_payload.keys()),
        }
        evaluation_policy = self.policies.get("evaluation") or {}
        configuration_snapshot = {
            "registry_hash": self.registry.registry_hash,
            "config_versions": self.config.get("versions", {}),
            "workflow_id": self.registry.workflow_id,
            "workflow_version": str((self.config.get("versions") or {}).get("workflow")),
            "execution_mode": self.framework.get("execution_mode", "recommendation_only"),
            "evaluator_version": str(
                evaluation_policy.get("evaluator_version", EVALUATOR_VERSION)
            ),
            "evaluation_policy": {
                "weights": dict(evaluation_policy.get("weights") or {}),
                "accept_threshold": evaluation_policy.get("accept_threshold"),
                "conditional_threshold": evaluation_policy.get("conditional_threshold"),
                "budgets": dict(evaluation_policy.get("budgets") or {}),
            },
            "agent_versions": {
                agent["id"]: {
                    "version": agent["version"],
                    "prompt_version": str(agent.get("prompt_version") or agent["version"]),
                    "model_config_ref": agent["model_config_ref"],
                    "skills": list(agent.get("skills") or []),
                }
                for agent in self.registry.agents
            },
        }
        raw_human_approval = run_input.get("human_approval") or {}
        approval_approved = raw_human_approval.get("approved") is True
        human_approval_record = {
            "required": True,
            "approved": approval_approved,
            "approver": (
                raw_human_approval.get("approver").strip()
                if isinstance(raw_human_approval.get("approver"), str)
                and raw_human_approval.get("approver").strip()
                else None
            ),
            "timestamp": raw_human_approval.get("timestamp"),
            "note": raw_human_approval.get("note")
            or (
                "Named human approval recorded in the run input."
                if approval_approved
                else "No human approval recorded in this run; required before release."
            ),
        }
        governance_policy = self.policies.get("governance") or {}
        governance_section = {
            "execution_mode": self.framework.get("execution_mode", "recommendation_only"),
            "broker_execution_enabled": bool(
                (self.policies.get("framework_rules") or {}).get(
                    "broker_execution_enabled", False
                )
            ),
            "human_approval_required": True,
            "immutable_rules": list(governance_policy.get("immutable_rules") or []),
            "forbidden_operations": list(
                governance_policy.get("forbidden_operations") or []
            ),
        }
        result: dict[str, Any] = {
            "framework": framework_section,
            "run_id": run_id,
            "workflow_id": self.registry.workflow_id,
            "run_timestamp": format_timestamp(base_dt),
            "round_info": round_info,
            "status": status,
            "publication_allowed": publication_allowed,
            "review_allowed": review_allowed,
            "release_status": release_status,
            "publication_block_reasons": publication_block_reasons,
            "human_approval_required": True,
            "human_approval": human_approval_record,
            "waiting_for_approval": True,
            "next_round_approval_required": True,
            "execution_mode": self.framework.get("execution_mode", "recommendation_only"),
            "governance": governance_section,
            "risk_gate": risk_gate,
            "verification": verification,
            "decision": decision,
            "research_report": research_report,
            "next_round_proposal": next_round_proposal,
            "data_validation": data_validation,
            "conditions": conditions,
            "conflicts": conflicts,
            "quality_scorecards": quality_scorecards,
            "tasks": tasks,
            "issues": round_issues,
            "improvement_tasks": round_improvement_tasks,
            "findings": merged_findings,
            "recommendations": recommendations,
            "metrics": metrics,
            "improvement": improvement_outcome,
            "improvement_center": improvement_center,
            "metadata": {
                "framework": FRAMEWORK_NAME,
                "framework_version": FRAMEWORK_VERSION,
                "phase": PHASE,
                "manager_version": MANAGER_VERSION,
                "evaluator_version": str(
                    (self.policies.get("evaluation") or {}).get(
                        "evaluator_version", EVALUATOR_VERSION
                    )
                ),
                "agent_count": len(self.registry.agents),
                "enabled_agent_count": len(self.registry.enabled_agents()),
                "workflow_id": self.registry.workflow_id,
                "registry_hash": self.registry.registry_hash,
                "config_versions": self.config.get("versions", {}),
                "adapter": adapter_name,
                "event_log_ref": "events.jsonl",
                "state_ref": "state.json",
                "deterministic": True,
                "live_mode": bool(run_input.get("live_mode", False)),
                "live_integrations": copy.deepcopy(run_input.get("live_integrations") or []),
                "release_id": release_info.get("release_id"),
                "release_version": release_info.get("release_version"),
                "release_manifest_hash": release_info.get("manifest_hash"),
                "release_manifest_valid": release_info.get("manifest_valid"),
                "release_manifest_errors": list(release_info.get("manifest_errors") or []),
                "git_commit_sha": release_info.get("git_commit_sha"),
                "git_short_sha": release_info.get("git_short_sha"),
                "git_branch": release_info.get("git_branch"),
                "git_dirty": release_info.get("git_dirty"),
                "release": release_info,
                "completed_at": completed_at,
                "inputs_hash": inputs_hash,
                "market_data": market_data_meta,
                "configuration_snapshot": configuration_snapshot,
            },
        }
        invariants = audit_result_invariants(result)
        result["metadata"]["invariants_valid"] = invariants["valid"]
        if not invariants["valid"]:
            result["metadata"]["invariant_errors"] = invariants["errors"]

        previous_snapshots: list[dict[str, Any]] = []
        for summary_entry in self.round_store.list_rounds():
            prior_round_id = str(summary_entry.get("round_id"))
            if prior_round_id == run_id:
                continue
            snapshot = self.round_store.load_latest_snapshot(prior_round_id)
            if snapshot is not None:
                previous_snapshots.append(snapshot)
        result["round_history"] = build_round_history_data(
            previous_snapshots,
            result,
            current_round_number=round_info.get("round_number"),
        )
        if status != "INCOMPLETE":
            snapshot = build_round_snapshot(
                result,
                run_input=run_input,
                workflow_version=round_info.get("workflow_version"),
            )
            save_info = self.round_store.save_snapshot(snapshot)
            emit(
                "ROUND_SAVED",
                status=status,
                details={
                    "round_id": run_id,
                    "round_number": save_info.get("round_number"),
                    "revision": save_info.get("revision"),
                    "saved": save_info.get("saved"),
                    "reused": save_info.get("reused"),
                    "snapshot_file": save_info.get("snapshot_file"),
                    "content_hash": save_info.get("content_hash"),
                },
            )

        run_key = str(run_input.get("idempotency_key") or run_id)
        self.state_store.save_run(
            run_key,
            {
                "run_id": run_id,
                "status": status,
                "publication_allowed": publication_allowed,
                "run_timestamp": format_timestamp(base_dt),
            },
        )
        return result
