from __future__ import annotations

from typing import Any

from .errors import ConfigError
from .util import sha256_data

VALID_ROLES = {
    "specialist",
    "risk_gate",
    "decision",
    "independent_verifier",
    "evaluator",
    "report",
}
REQUIRED_AGENT_FIELDS = (
    "id",
    "name",
    "version",
    "role",
    "enabled",
    "responsibility",
    "dependencies",
    "output_schema",
    "model_config_ref",
    "execution",
    "governance",
    "owner",
)
REQUIRED_POLICY_FIELDS = ("execution_mode", "evaluation", "governance", "improvement")
WEIGHT_KEYS = (
    "evidence_traceability",
    "completeness",
    "reasoning_consistency",
    "uncertainty_calibration",
    "reproducibility",
    "efficiency",
)


def _require_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{label} must be a mapping")
    return value


def _require_string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{label} must be a non-empty string")
    return value.strip()


def _require_string_list(value: Any, label: str, *, allow_empty: bool = True) -> list[str]:
    if not isinstance(value, list):
        raise ConfigError(f"{label} must be a list")
    if not allow_empty and not value:
        raise ConfigError(f"{label} must be a non-empty list")
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            raise ConfigError(f"{label}[{index}] must be a non-empty string")
    return value


def _require_number(value: Any, label: str, *, minimum: float | None = None, exclusive_minimum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"{label} must be a number")
    if minimum is not None and value < minimum:
        raise ConfigError(f"{label} must be >= {minimum}")
    if exclusive_minimum is not None and value <= exclusive_minimum:
        raise ConfigError(f"{label} must be > {exclusive_minimum}")
    return float(value)


def _validate_agent(agent: Any, index: int) -> dict[str, Any]:
    agent = _require_mapping(agent, f"agents[{index}]")
    for field in REQUIRED_AGENT_FIELDS:
        if field not in agent:
            raise ConfigError(f"agents[{index}] missing required field '{field}'")
    _require_string(agent["id"], f"agents[{index}].id")
    _require_string(agent["name"], f"agents[{index}].name")
    _require_string(agent["version"], f"agents[{index}].version")
    role = _require_string(agent["role"], f"agents[{index}].role")
    if role not in VALID_ROLES:
        raise ConfigError(f"agents[{index}].role '{role}' is not a valid role")
    if not isinstance(agent["enabled"], bool):
        raise ConfigError(f"agents[{index}].enabled must be a boolean")
    _require_string_list(agent["responsibility"], f"agents[{index}].responsibility", allow_empty=False)
    _require_string_list(agent["dependencies"], f"agents[{index}].dependencies")
    _require_string(agent["output_schema"], f"agents[{index}].output_schema")
    _require_string(agent["model_config_ref"], f"agents[{index}].model_config_ref")
    if "prompt_version" in agent:
        _require_string(agent["prompt_version"], f"agents[{index}].prompt_version")
    if "skills" in agent:
        _require_string_list(agent["skills"], f"agents[{index}].skills")
    _require_string(agent["owner"], f"agents[{index}].owner")

    execution = _require_mapping(agent["execution"], f"agents[{index}].execution")
    _require_string(execution.get("mode"), f"agents[{index}].execution.mode")
    _require_number(execution.get("timeout_seconds"), f"agents[{index}].execution.timeout_seconds", exclusive_minimum=0)
    max_retries = execution.get("max_retries")
    if isinstance(max_retries, bool) or not isinstance(max_retries, int) or max_retries < 0:
        raise ConfigError(f"agents[{index}].execution.max_retries must be a non-negative integer")
    _require_number(execution.get("retry_backoff_seconds"), f"agents[{index}].execution.retry_backoff_seconds", minimum=0)

    governance = _require_mapping(agent["governance"], f"agents[{index}].governance")
    if not isinstance(governance.get("require_validation"), bool):
        raise ConfigError(f"agents[{index}].governance.require_validation must be a boolean")
    if not isinstance(governance.get("allow_self_modification"), bool):
        raise ConfigError(f"agents[{index}].governance.allow_self_modification must be a boolean")
    _require_string_list(governance.get("allowed_tools"), f"agents[{index}].governance.allowed_tools")
    if "forbidden_operations" in governance:
        _require_string_list(
            governance["forbidden_operations"],
            f"agents[{index}].governance.forbidden_operations",
        )
    return agent


def _validate_policies(policies: dict[str, Any]) -> None:
    for field in REQUIRED_POLICY_FIELDS:
        if field not in policies:
            raise ConfigError(f"policies.yaml missing required section '{field}'")
    if policies["execution_mode"] != "recommendation_only":
        raise ConfigError("policies execution_mode must be 'recommendation_only' unless governed otherwise")

    evaluation = _require_mapping(policies["evaluation"], "policies.evaluation")
    weights = _require_mapping(evaluation.get("weights"), "policies.evaluation.weights")
    total = 0.0
    for key in WEIGHT_KEYS:
        if key not in weights:
            raise ConfigError(f"policies.evaluation.weights missing '{key}'")
        value = _require_number(weights[key], f"policies.evaluation.weights.{key}", minimum=0)
        total += value
    if abs(total - 1.0) > 1e-6:
        raise ConfigError("policies.evaluation.weights must sum to 1.0")
    accept = _require_number(evaluation.get("accept_threshold"), "policies.evaluation.accept_threshold", minimum=0)
    conditional = _require_number(
        evaluation.get("conditional_threshold"),
        "policies.evaluation.conditional_threshold",
        minimum=0,
    )
    if conditional > accept:
        raise ConfigError("policies.evaluation.conditional_threshold must be <= accept_threshold")
    if accept > 100 or conditional > 100:
        raise ConfigError("policies.evaluation thresholds must be <= 100")
    budgets = _require_mapping(evaluation.get("budgets"), "policies.evaluation.budgets")
    _require_number(budgets.get("max_duration_ms"), "policies.evaluation.budgets.max_duration_ms", exclusive_minimum=0)
    _require_number(budgets.get("max_tokens"), "policies.evaluation.budgets.max_tokens", exclusive_minimum=0)

    result_contract = _require_mapping(policies.get("result_contract"), "policies.result_contract")
    _require_string_list(result_contract.get("required_fields"), "policies.result_contract.required_fields", allow_empty=False)
    _require_string_list(result_contract.get("allowed_statuses"), "policies.result_contract.allowed_statuses", allow_empty=False)

    data_quality = _require_mapping(policies.get("data_quality"), "policies.data_quality")
    for key in ("missing_statuses", "stale_statuses", "degraded_statuses", "healthy_statuses"):
        _require_string_list(data_quality.get(key), f"policies.data_quality.{key}", allow_empty=False)

    governance = _require_mapping(policies["governance"], "policies.governance")
    _require_string_list(governance.get("forbidden_operations"), "policies.governance.forbidden_operations", allow_empty=False)
    _require_string_list(governance.get("immutable_rules"), "policies.governance.immutable_rules", allow_empty=False)

    improvement = _require_mapping(policies["improvement"], "policies.improvement")
    _require_string_list(improvement.get("allowed_authors"), "policies.improvement.allowed_authors", allow_empty=False)
    _require_string_list(improvement.get("allowed_targets"), "policies.improvement.allowed_targets", allow_empty=False)


def _validate_workflow(workflow: dict[str, Any], agents_by_id: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(workflow, dict):
        raise ConfigError("Workflow must be a mapping")
    _require_string(workflow.get("id"), "workflow.id")
    steps = workflow.get("steps")
    if not isinstance(steps, list) or not steps:
        raise ConfigError("workflow.steps must be a non-empty list")

    seen_task_ids: set[str] = set()
    seen_agents: set[str] = set()
    steps_by_agent: dict[str, dict[str, Any]] = {}
    for index, step in enumerate(steps):
        step = _require_mapping(step, f"workflow.steps[{index}]")
        task_id = _require_string(step.get("task_id"), f"workflow.steps[{index}].task_id")
        agent_id = _require_string(step.get("agent_id"), f"workflow.steps[{index}].agent_id")
        _require_string(step.get("task_type"), f"workflow.steps[{index}].task_type")
        depends_on = _require_string_list(step.get("depends_on", []), f"workflow.steps[{index}].depends_on")
        if task_id in seen_task_ids:
            raise ConfigError(f"Duplicate workflow task_id '{task_id}'")
        if agent_id in seen_agents:
            raise ConfigError(f"Agent '{agent_id}' appears more than once in the workflow")
        if agent_id not in agents_by_id:
            raise ConfigError(f"Workflow references unregistered agent '{agent_id}'")
        seen_task_ids.add(task_id)
        seen_agents.add(agent_id)
        steps_by_agent[agent_id] = step

    for agent_id, step in steps_by_agent.items():
        agent = agents_by_id[agent_id]
        for dep in step.get("depends_on", []):
            if dep not in agents_by_id:
                raise ConfigError(f"Workflow step for '{agent_id}' depends on unknown agent '{dep}'")
        if set(step.get("depends_on", [])) != set(agent["dependencies"]):
            raise ConfigError(
                f"Dependencies for agent '{agent_id}' differ between registry and workflow"
            )

    missing = [agent_id for agent_id in agents_by_id if agent_id not in seen_agents]
    if missing:
        raise ConfigError(
            "Registered agents missing from workflow: " + ", ".join(sorted(missing))
        )

    dependency_graph = {
        agent_id: list(step.get("depends_on", [])) for agent_id, step in steps_by_agent.items()
    }
    _topological_agent_ids(dependency_graph)
    return steps


def _topological_agent_ids(dependency_graph: dict[str, list[str]]) -> list[str]:
    ordered_keys = list(dependency_graph.keys())
    index = {key: idx for idx, key in enumerate(ordered_keys)}
    remaining = {key: set(dependencies) for key, dependencies in dependency_graph.items()}
    resolved: list[str] = []
    while remaining:
        ready = sorted(
            [key for key, deps in remaining.items() if not deps],
            key=lambda key: index[key],
        )
        if not ready:
            cyclic = ", ".join(sorted(remaining))
            raise ConfigError(f"Cyclic agent dependencies detected: {cyclic}")
        for key in ready:
            resolved.append(key)
            del remaining[key]
        for deps in remaining.values():
            deps.difference_update(ready)
    return resolved


def validate_config(config: dict[str, Any]) -> None:
    config = _require_mapping(config, "config")
    agents_doc = _require_mapping(config.get("agents"), "config.agents")
    policies = _require_mapping(config.get("policies"), "config.policies")
    workflow = _require_mapping(config.get("workflow"), "config.workflow")

    framework = _require_mapping(agents_doc.get("framework"), "agents.yaml framework")
    _require_string(framework.get("name"), "framework.name")
    _require_string(framework.get("version"), "framework.version")
    _require_string(framework.get("workflow"), "framework.workflow")

    agents = agents_doc.get("agents")
    if not isinstance(agents, list) or not agents:
        raise ConfigError("agents.yaml must define a non-empty 'agents' list")

    agents_by_id: dict[str, dict[str, Any]] = {}
    for index, agent in enumerate(agents):
        validated = _validate_agent(agent, index)
        agent_id = validated["id"].strip()
        if agent_id in agents_by_id:
            raise ConfigError(f"Duplicate agent id '{agent_id}'")
        agents_by_id[agent_id] = validated

    for agent in agents_by_id.values():
        for dependency in agent["dependencies"]:
            if dependency not in agents_by_id:
                raise ConfigError(
                    f"Agent '{agent['id']}' depends on unregistered agent '{dependency}'"
                )
            if dependency == agent["id"]:
                raise ConfigError(f"Agent '{agent['id']}' cannot depend on itself")

    dependency_graph = {
        agent_id: list(agent["dependencies"]) for agent_id, agent in agents_by_id.items()
    }
    _topological_agent_ids(dependency_graph)

    roles = {agent["role"] for agent in agents_by_id.values()}
    framework_rules = policies.get("framework_rules") or {}
    require_risk_gate = bool(framework_rules.get("require_risk_gate_agent", True))
    required_roles = ["decision", "independent_verifier"]
    if require_risk_gate:
        required_roles.insert(0, "risk_gate")
    for required_role in required_roles:
        if required_role not in roles:
            raise ConfigError(f"Registry must contain at least one '{required_role}' agent")
    for role in ("risk_gate", "decision", "independent_verifier"):
        matching = [agent_id for agent_id, agent in agents_by_id.items() if agent["role"] == role]
        if len(matching) > 1:
            raise ConfigError(f"Registry must contain exactly one '{role}' agent (found {len(matching)})")

    _validate_workflow(workflow, agents_by_id)
    workflow_id = _require_string(workflow.get("id"), "workflow.id")
    if workflow_id != framework["workflow"].strip():
        raise ConfigError(
            f"Workflow id '{workflow_id}' does not match framework.workflow '{framework['workflow']}'"
        )
    _validate_policies(policies)


def compute_registry_hash(config: dict[str, Any]) -> str:
    return sha256_data(
        {
            "agents": config["agents"],
            "policies": config["policies"],
            "workflow": config["workflow"],
        }
    )


class Registry:
    def __init__(self, config: dict[str, Any]):
        validate_config(config)
        self.config = config
        self.agents_doc: dict[str, Any] = config["agents"]
        self.policies: dict[str, Any] = config["policies"]
        self.workflow: dict[str, Any] = config["workflow"]
        self.framework: dict[str, Any] = config["agents"]["framework"]
        self.agents: list[dict[str, Any]] = list(config["agents"]["agents"])
        self.by_id: dict[str, dict[str, Any]] = {
            agent["id"]: agent for agent in self.agents
        }
        self.steps: list[dict[str, Any]] = list(self.workflow["steps"])
        self.steps_by_agent: dict[str, dict[str, Any]] = {
            step["agent_id"]: step for step in self.steps
        }
        self.workflow_id: str = self.workflow["id"]
        self.registry_hash: str = compute_registry_hash(config)

    def get(self, agent_id: str) -> dict[str, Any] | None:
        return self.by_id.get(agent_id)

    def require_agent(self, agent_id: str) -> dict[str, Any]:
        agent = self.by_id.get(agent_id)
        if agent is None:
            raise ConfigError(f"Agent is not registered: {agent_id}")
        return agent

    def step_for(self, agent_id: str) -> dict[str, Any]:
        step = self.steps_by_agent.get(agent_id)
        if step is None:
            raise ConfigError(f"No workflow step for agent '{agent_id}'")
        return step

    def enabled_agents(self) -> list[dict[str, Any]]:
        return [agent for agent in self.agents if agent.get("enabled")]

    def topological_agent_ids(self) -> list[str]:
        dependency_graph = {
            step["agent_id"]: list(step.get("depends_on", [])) for step in self.steps
        }
        return _topological_agent_ids(dependency_graph)

    def topological_steps(self) -> list[dict[str, Any]]:
        ordered = self.topological_agent_ids()
        return [dict(self.steps_by_agent[agent_id]) for agent_id in ordered]

    def topological_agents(self) -> list[dict[str, Any]]:
        return [self.require_agent(agent_id) for agent_id in self.topological_agent_ids()]

    def role_agents(self, role: str) -> list[dict[str, Any]]:
        return [agent for agent in self.agents if agent["role"] == role]

    def policy(self, *path: str, default: Any = None) -> Any:
        current: Any = self.policies
        for key in path:
            if not isinstance(current, dict) or key not in current:
                return default
            current = current[key]
        return current
