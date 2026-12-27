from __future__ import annotations

import copy

import pytest

from mamf.errors import ConfigError
from mamf.registry import Registry, validate_config


def _agents(config: dict) -> list[dict]:
    return config["agents"]["agents"]


def _agent(config: dict, agent_id: str) -> dict:
    return next(agent for agent in _agents(config) if agent["id"] == agent_id)


def test_registry_loads_nine_roles_and_workflow(config: dict) -> None:
    registry = Registry(config)
    assert registry.framework["name"] == "trading-mamf"
    assert registry.workflow_id == "daily-trading-run"
    assert len(registry.agents) == 9
    assert len(registry.enabled_agents()) == 9
    role_counts: dict[str, int] = {}
    for agent in registry.agents:
        role_counts[agent["role"]] = role_counts.get(agent["role"], 0) + 1
    assert role_counts == {
        "specialist": 5,
        "risk_gate": 1,
        "decision": 1,
        "independent_verifier": 1,
        "report": 1,
    }
    order = [agent["id"] for agent in registry.topological_agents()]
    assert order[:5] == [
        "macro-analysis",
        "liquidity-analysis",
        "bond-analysis",
        "equity-analysis",
        "technical-analysis",
    ]
    assert order[5:] == ["risk-analysis", "investment-decision", "tava-auditor", "research-report"]
    assert len(registry.registry_hash) == 64
    assert registry.registry_hash == Registry(copy.deepcopy(config)).registry_hash


def test_registry_unknown_agent(config: dict) -> None:
    registry = Registry(config)
    assert registry.get("missing-agent") is None
    with pytest.raises(ConfigError):
        registry.require_agent("missing-agent")


def test_registry_cycle_is_rejected(config: dict) -> None:
    broken = copy.deepcopy(config)
    _agent(broken, "macro-analysis")["dependencies"] = ["technical-analysis"]
    _agent(broken, "technical-analysis")["dependencies"] = ["macro-analysis"]
    with pytest.raises(ConfigError, match="[Cc]yclic"):
        validate_config(broken)


def test_registry_unknown_dependency_is_rejected(config: dict) -> None:
    broken = copy.deepcopy(config)
    _agent(broken, "risk-analysis")["dependencies"].append("missing-agent")
    with pytest.raises(ConfigError, match="unregistered agent"):
        validate_config(broken)


def test_registry_duplicate_agent_id_is_rejected(config: dict) -> None:
    broken = copy.deepcopy(config)
    duplicate = copy.deepcopy(_agent(broken, "bond-analysis"))
    broken["agents"]["agents"].append(duplicate)
    with pytest.raises(ConfigError, match="Duplicate agent id"):
        validate_config(broken)


def test_workflow_references_must_match_registry(config: dict) -> None:
    broken = copy.deepcopy(config)
    step = next(item for item in broken["workflow"]["steps"] if item["agent_id"] == "risk-analysis")
    step["depends_on"] = ["macro-analysis", "liquidity-analysis"]
    with pytest.raises(ConfigError, match="differ between registry and workflow"):
        validate_config(broken)


def test_workflow_unregistered_agent_is_rejected(config: dict) -> None:
    broken = copy.deepcopy(config)
    broken["workflow"]["steps"][0]["agent_id"] = "ghost-agent"
    with pytest.raises(ConfigError, match="unregistered agent"):
        validate_config(broken)


def test_policy_weights_must_sum_to_one(config: dict) -> None:
    broken = copy.deepcopy(config)
    broken["policies"]["evaluation"]["weights"]["efficiency"] = 0.5
    with pytest.raises(ConfigError, match="sum to 1.0"):
        validate_config(broken)


def test_policy_execution_mode_must_be_recommendation_only(config: dict) -> None:
    broken = copy.deepcopy(config)
    broken["policies"]["execution_mode"] = "autonomous_trading"
    with pytest.raises(ConfigError, match="recommendation_only"):
        validate_config(broken)


def test_required_roles_must_exist(config: dict) -> None:
    broken = copy.deepcopy(config)
    _agent(broken, "risk-analysis")["role"] = "specialist"
    with pytest.raises(ConfigError, match="risk_gate"):
        validate_config(broken)


def test_disabled_agent_still_validates(config: dict) -> None:
    modified = copy.deepcopy(config)
    _agent(modified, "bond-analysis")["enabled"] = False
    validate_config(modified)
    registry = Registry(modified)
    assert len(registry.enabled_agents()) == 8
