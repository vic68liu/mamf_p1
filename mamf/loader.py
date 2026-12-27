from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError, InputError
from .registry import compute_registry_hash, validate_config

DEFAULT_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise ConfigError(f"Missing config file: {path}")
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"Failed to read config file {path}: {exc}") from exc
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise ConfigError(f"Config file must contain a mapping: {path}")
    return data


def _load_workflow(base: Path, workflow_id: str) -> dict[str, Any]:
    candidates = [
        base.parent / "workflows" / f"{workflow_id}.yaml",
        base / "workflows" / f"{workflow_id}.yaml",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return _load_yaml(candidate)
    tried = ", ".join(str(path) for path in candidates)
    raise ConfigError(f"Missing workflow '{workflow_id}' (looked in: {tried})")


def load_config(config_dir: str | Path | None = None) -> dict[str, Any]:
    base = Path(config_dir) if config_dir is not None else DEFAULT_CONFIG_DIR
    agents = _load_yaml(base / "agents.yaml")
    policies = _load_yaml(base / "policies.yaml")

    framework = agents.get("framework")
    if not isinstance(framework, dict):
        raise ConfigError("agents.yaml must define a 'framework' mapping")
    workflow_id = framework.get("workflow")
    if not isinstance(workflow_id, str) or not workflow_id.strip():
        raise ConfigError("agents.yaml framework.workflow must be a non-empty string")
    workflow = _load_workflow(base, workflow_id.strip())

    config: dict[str, Any] = {
        "agents": agents,
        "policies": policies,
        "workflow": workflow,
        "versions": {
            "agents": str(agents.get("version", "unknown")),
            "policies": str(policies.get("version", "unknown")),
            "workflow": str(workflow.get("version", "unknown")),
        },
    }
    validate_config(config)
    config["registry_hash"] = compute_registry_hash(config)
    return config


def load_input(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    try:
        text = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise InputError(f"Cannot read run input file {source}: {exc}") from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise InputError(f"Run input file is not valid JSON ({source}): {exc}") from exc
    if not isinstance(data, dict):
        raise InputError("Run input must be a JSON object")
    return data
