from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError, InputError
from .loader import load_config
from .util import sha256_data

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = ROOT / "release-manifest.yaml"
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
CONFIG_DIRS = (ROOT / "config", ROOT / "config" / "round")
EXPECTED_AGENT_DIRS = (
    "manager-agent",
    "global-macro-cross-asset",
    "trader-expert",
    "idr-p1",
    "tava-p1",
    "self-reinforcement-evaluator",
)
EXPECTED_SKILL_DIRS = (
    "orchestration",
    "execution-logging",
    "agent-evaluation",
    "round-comparison",
    "self-reinforcement",
)


def _run_git(repo_root: Path, *args: str) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return completed.returncode, completed.stdout.strip()


def get_git_info(repo_root: str | Path = ROOT) -> dict[str, Any]:
    root = Path(repo_root)
    code, inside = _run_git(root, "rev-parse", "--is-inside-work-tree")
    if code != 0 or inside.lower() != "true":
        return {
            "is_git_repo": False,
            "commit_sha": None,
            "short_sha": None,
            "branch": None,
            "dirty": None,
            "commit_timestamp": None,
            "remote_urls": [],
            "modified": [],
            "untracked": [],
            "latest_tag": None,
        }
    _, commit_sha = _run_git(root, "rev-parse", "HEAD")
    _, short_sha = _run_git(root, "rev-parse", "--short", "HEAD")
    _, branch = _run_git(root, "branch", "--show-current")
    _, timestamp = _run_git(root, "show", "-s", "--format=%cI", "HEAD")
    _, status_text = _run_git(root, "status", "--porcelain")
    modified: list[str] = []
    untracked: list[str] = []
    for line in status_text.splitlines():
        if not line.strip():
            continue
        status = line[:2]
        path = line[3:].strip()
        if "??" in status:
            untracked.append(path)
        else:
            modified.append(path)
    _, remote_text = _run_git(root, "remote", "-v")
    remotes: list[str] = []
    for line in remote_text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[1] not in remotes:
            remotes.append(parts[1])
    _, latest_tag = _run_git(root, "describe", "--tags", "--abbrev=0", "HEAD")
    return {
        "is_git_repo": True,
        "commit_sha": commit_sha or None,
        "short_sha": short_sha or None,
        "branch": branch or None,
        "dirty": bool(modified or untracked),
        "commit_timestamp": timestamp or None,
        "remote_urls": remotes,
        "modified": modified,
        "untracked": untracked,
        "latest_tag": latest_tag or None,
    }


def load_release_manifest(path: str | Path | None = None) -> dict[str, Any]:
    manifest_path = Path(path) if path else Path(
        os.getenv("MAMF_RELEASE_MANIFEST") or DEFAULT_MANIFEST
    )
    if not manifest_path.is_file():
        raise ConfigError(f"Release manifest not found: {manifest_path}")
    try:
        data = yaml.safe_load(manifest_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"Cannot read release manifest {manifest_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError("Release manifest must be a mapping")
    return data


def _validate_skills(skills: Any, label: str, errors: list[str]) -> None:
    if skills is None:
        return
    if not isinstance(skills, list):
        errors.append(f"{label}.skills must be a list")
        return
    for index, item in enumerate(skills):
        if isinstance(item, str):
            if not item.strip():
                errors.append(f"{label}.skills[{index}] must be a non-empty string")
            continue
        if not isinstance(item, dict):
            errors.append(f"{label}.skills[{index}] must be a string or object")
            continue
        skill = item.get("skill") or item.get("name")
        version = item.get("version")
        if not isinstance(skill, str) or not skill.strip():
            errors.append(f"{label}.skills[{index}].skill must be a non-empty string")
        if not isinstance(version, str) or not SEMVER_RE.match(version):
            errors.append(f"{label}.skills[{index}].version must be SemVer")

    _ = label


def validate_release_manifest(
    manifest: Any,
    *,
    configs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(manifest, dict):
        return {
            "valid": False,
            "errors": ["Release manifest must be a mapping"],
            "warnings": [],
            "release_id": None,
            "release_version": None,
            "manifest_hash": None,
        }

    release_id = manifest.get("release_id")
    if not isinstance(release_id, str) or not release_id.strip():
        errors.append("release_id must be a non-empty string")
    release_version = manifest.get("release_version")
    if not isinstance(release_version, str) or not SEMVER_RE.match(release_version):
        errors.append("release_version must be SemVer (MAJOR.MINOR.PATCH)")
    evaluation_rules_version = manifest.get("evaluation_rules_version")
    if not isinstance(evaluation_rules_version, str) or not SEMVER_RE.match(
        evaluation_rules_version
    ):
        errors.append("evaluation_rules_version must be SemVer (MAJOR.MINOR.PATCH)")

    agents = manifest.get("agents")
    if not isinstance(agents, dict) or not agents:
        errors.append("agents must be a non-empty mapping")
        agents = {}
    for agent_id, spec in agents.items():
        label = f"agents.{agent_id}"
        if not isinstance(spec, dict):
            errors.append(f"{label} must be a mapping")
            continue
        version = spec.get("version")
        prompt_version = spec.get("prompt_version")
        if not isinstance(version, str) or not SEMVER_RE.match(version):
            errors.append(f"{label}.version must be SemVer")
        if not isinstance(prompt_version, str) or not SEMVER_RE.match(prompt_version):
            errors.append(f"{label}.prompt_version must be SemVer")
        if "model_config_ref" in spec and not isinstance(spec.get("model_config_ref"), str):
            errors.append(f"{label}.model_config_ref must be a string")
        _validate_skills(spec.get("skills"), label, errors)

    workflow_versions = manifest.get("workflow_versions")
    if not isinstance(workflow_versions, dict) or not workflow_versions:
        errors.append("workflow_versions must be a non-empty mapping")
        workflow_versions = {}
    for workflow_id, version in workflow_versions.items():
        if not isinstance(version, str) or not version.strip():
            errors.append(f"workflow_versions.{workflow_id} must be a non-empty string")

    if configs:
        loaded_workflows: set[str] = set()
        for config in configs:
            workflow_id = str((config.get("workflow") or {}).get("id") or "")
            loaded_workflows.add(workflow_id)
            expected_workflow_version = workflow_versions.get(workflow_id)
            actual_workflow_version = str((config.get("versions") or {}).get("workflow") or "")
            if expected_workflow_version is None:
                warnings.append(
                    f"Workflow '{workflow_id}' is not listed in manifest workflow_versions"
                )
            elif str(expected_workflow_version) != actual_workflow_version:
                errors.append(
                    f"Workflow '{workflow_id}' version mismatch: manifest={expected_workflow_version}, config={actual_workflow_version}"
                )
            evaluator_version = str(
                ((config.get("policies") or {}).get("evaluation") or {}).get(
                    "evaluator_version", ""
                )
            )
            if evaluator_version and evaluation_rules_version != evaluator_version:
                errors.append(
                    f"Evaluation rules version mismatch for '{workflow_id}': manifest={evaluation_rules_version}, config={evaluator_version}"
                )
            for agent in (config.get("agents") or {}).get("agents") or []:
                agent_id = agent["id"]
                spec = manifest_agent = agents.get(agent_id)
                if not isinstance(manifest_agent, dict):
                    errors.append(
                        f"Registered Agent '{agent_id}' is missing from release manifest"
                    )
                    continue
                if str(spec.get("version")) != str(agent.get("version")):
                    errors.append(
                        f"Agent '{agent_id}' version mismatch: manifest={spec.get('version')}, config={agent.get('version')}"
                    )
                actual_prompt = str(agent.get("prompt_version") or agent.get("version"))
                if str(spec.get("prompt_version")) != actual_prompt:
                    errors.append(
                        f"Agent '{agent_id}' prompt_version mismatch: manifest={spec.get('prompt_version')}, config={actual_prompt}"
                    )
                manifest_model = spec.get("model_config_ref")
                if manifest_model and str(manifest_model) != str(agent.get("model_config_ref")):
                    errors.append(
                        f"Agent '{agent_id}' model_config_ref mismatch: manifest={manifest_model}, config={agent.get('model_config_ref')}"
                    )
                if isinstance(agent.get("skills"), list):
                    manifest_skills = {
                        (item.get("skill") if isinstance(item, dict) else str(item))
                        for item in (spec.get("skills") or [])
                    }
                    missing_skills = [
                        skill for skill in agent["skills"] if skill not in manifest_skills
                    ]
                    if missing_skills:
                        errors.append(
                            f"Agent '{agent_id}' skills missing from manifest: {', '.join(missing_skills)}"
                        )
        extra_workflows = sorted(set(workflow_versions) - loaded_workflows)
        if extra_workflows:
            warnings.append(
                "Manifest lists workflows not present in configured registries: "
                + ", ".join(extra_workflows)
            )

    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "release_id": release_id if isinstance(release_id, str) else None,
        "release_version": release_version if isinstance(release_version, str) else None,
        "evaluation_rules_version": (
            evaluation_rules_version if isinstance(evaluation_rules_version, str) else None
        ),
        "agent_count": len(agents),
        "workflow_versions": workflow_versions,
        "manifest_hash": sha256_data(manifest),
    }


def _load_configs(config_dirs: list[Path] | None = None) -> list[tuple[Path, dict[str, Any]]]:
    loaded: list[tuple[Path, dict[str, Any]]] = []
    for config_dir in config_dirs or list(CONFIG_DIRS):
        if (Path(config_dir) / "agents.yaml").is_file() and (
            Path(config_dir) / "policies.yaml"
        ).is_file():
            loaded.append((Path(config_dir), load_config(config_dir)))
    return loaded


def release_metadata(
    config: dict[str, Any] | None = None,
    *,
    repo_root: str | Path = ROOT,
    manifest_path: str | Path | None = None,
    git_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    root = Path(repo_root)
    git = git_info if git_info is not None else get_git_info(root)
    manifest_file = Path(
        manifest_path or os.getenv("MAMF_RELEASE_MANIFEST") or root / "release-manifest.yaml"
    )
    manifest: dict[str, Any] | None = None
    validation: dict[str, Any] = {
        "valid": False,
        "errors": [],
        "warnings": [],
        "manifest_hash": None,
        "release_id": None,
        "release_version": None,
    }
    if manifest_file.is_file():
        try:
            manifest = load_release_manifest(manifest_file)
            validation = validate_release_manifest(
                manifest, configs=[config] if config is not None else None
            )
        except ConfigError as exc:
            validation = {
                "valid": False,
                "errors": [str(exc)],
                "warnings": [],
                "manifest_hash": None,
                "release_id": None,
                "release_version": None,
            }
    else:
        validation["errors"] = [f"Release manifest not found: {manifest_file}"]
    version_file = root / "VERSION"
    version_file_value = (
        version_file.read_text(encoding="utf-8").strip() if version_file.is_file() else None
    )
    return {
        "release_id": validation.get("release_id") or (
            manifest.get("release_id") if isinstance(manifest, dict) else None
        ),
        "release_version": validation.get("release_version")
        or version_file_value,
        "version_file": version_file_value,
        "manifest_path": (
            str(manifest_file.relative_to(root))
            if manifest_file.is_relative_to(root)
            else str(manifest_file)
        ),
        "manifest_hash": validation.get("manifest_hash"),
        "manifest_valid": bool(validation.get("valid")),
        "manifest_errors": list(validation.get("errors") or []),
        "manifest_warnings": list(validation.get("warnings") or []),
        "manifest": manifest,
        "git": git,
        "git_commit_sha": git.get("commit_sha"),
        "git_short_sha": git.get("short_sha"),
        "git_branch": git.get("branch"),
        "git_dirty": git.get("dirty"),
        "evaluation_rules_version": validation.get("evaluation_rules_version"),
        "agent_versions": (
            {
                agent_id: {
                    "version": spec.get("version"),
                    "prompt_version": spec.get("prompt_version"),
                    "model_config_ref": spec.get("model_config_ref"),
                    "skills": spec.get("skills"),
                }
                for agent_id, spec in (manifest.get("agents") or {}).items()
                if isinstance(spec, dict)
            }
            if isinstance(manifest, dict)
            else {}
        ),
    }


def requires_release_manifest(config: dict[str, Any]) -> bool:
    if os.getenv("MAMF_ENFORCE_RELEASE_MANIFEST", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return True
    rules = (config.get("policies") or {}).get("framework_rules") or {}
    return bool(rules.get("require_release_manifest", False))


def _tracked_files(repo_root: Path) -> set[str]:
    code, output = _run_git(repo_root, "ls-files")
    if code != 0:
        return set()
    return {line.strip().replace("\\", "/") for line in output.splitlines() if line.strip()}


def expected_versioned_files(repo_root: Path = ROOT) -> list[str]:
    files: list[str] = [
        "README.md",
        "AGENTS.md",
        "CONTRIBUTING.md",
        "CHANGELOG.md",
        "VERSION",
        "release-manifest.yaml",
        "SKILL.md",
        "pyproject.toml",
        "requirements.txt",
        ".gitignore",
        "schemas/release-manifest.schema.json",
        "sql/postgresql_schema.sql",
        ".github/workflows/ci.yml",
        ".github/workflows/release.yml",
        ".github/pull_request_template.md",
        ".github/CODEOWNERS",
    ]
    for agent_dir in EXPECTED_AGENT_DIRS:
        files.extend(
            [
                f"agents/{agent_dir}/AGENT.md",
                f"agents/{agent_dir}/prompts/system.md",
                f"agents/{agent_dir}/config.yaml",
            ]
        )
    for skill_dir in EXPECTED_SKILL_DIRS:
        files.append(f"skills/{skill_dir}/SKILL.md")
    for path in sorted((repo_root / "workflows").glob("*.yaml")):
        files.append(f"workflows/{path.name}")
    for path in sorted((repo_root / "schemas").glob("*.json")):
        files.append(f"schemas/{path.name}")
    for path in sorted((repo_root / "migrations").glob("*.sql")):
        files.append(f"migrations/{path.name}")
    for path in sorted((repo_root / "tests").glob("test_*.py")):
        files.append(f"tests/{path.name}")
    return sorted(dict.fromkeys(files))


def audit_repository(
    repo_root: str | Path = ROOT,
    *,
    manifest_path: str | Path | None = None,
    config_dirs: list[str | Path] | None = None,
) -> dict[str, Any]:
    root = Path(repo_root)
    git = get_git_info(root)
    tracked = _tracked_files(root)
    expected = expected_versioned_files(root)
    missing_from_git = [path for path in expected if path not in tracked] if git["is_git_repo"] else expected
    loaded_configs = _load_configs(
        [Path(item) for item in config_dirs] if config_dirs else None
    )
    manifest_file = Path(
        manifest_path or os.getenv("MAMF_RELEASE_MANIFEST") or root / "release-manifest.yaml"
    )
    manifest_errors: list[str] = []
    manifest: dict[str, Any] | None = None
    if manifest_file.is_file():
        try:
            manifest = load_release_manifest(manifest_file)
        except ConfigError as exc:
            manifest_errors.append(str(exc))
    else:
        manifest_errors.append(f"Release manifest not found: {manifest_file}")
    validation = (
        validate_release_manifest(
            manifest, configs=[config for _, config in loaded_configs]
        )
        if manifest is not None
        else {
            "valid": False,
            "errors": manifest_errors,
            "warnings": [],
            "manifest_hash": None,
            "release_id": None,
            "release_version": None,
            "agent_count": 0,
        }
    )
    schemas_valid = True
    schema_errors: list[str] = []
    schema_files = sorted((root / "schemas").glob("*.json"))
    for schema_file in schema_files:
        try:
            json.loads(schema_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            schemas_valid = False
            schema_errors.append(f"{schema_file.name}: {exc}")
    test_files = sorted((root / "tests").glob("test_*.py"))
    version_file = root / "VERSION"
    version_value = (
        version_file.read_text(encoding="utf-8").strip() if version_file.is_file() else None
    )
    version_file_matches = bool(
        version_value and validation.get("release_version") == version_value
    )
    sensitive_tracked = [
        path
        for path in tracked
        if (
            Path(path).name == ".env"
            or Path(path).suffix in {".pem", ".key", ".db", ".sqlite3"}
            or "secret" in Path(path).name.lower()
        )
    ]
    findings: list[str] = []
    if not git["is_git_repo"]:
        findings.append("Repository is not a Git repository.")
    if missing_from_git:
        findings.append(
            f"{len(missing_from_git)} expected Agent/governance file(s) are not tracked in Git."
        )
    if git["is_git_repo"] and git["dirty"]:
        findings.append("Working tree has uncommitted or untracked changes.")
    if not validation["valid"]:
        findings.extend(validation["errors"])
    if not version_file_matches:
        findings.append(
            f"VERSION ({version_value}) does not match release manifest release_version ({validation.get('release_version')})."
        )
    if not schemas_valid:
        findings.extend(schema_errors)
    if not test_files:
        findings.append("No regression tests found under tests/.")
    if sensitive_tracked:
        findings.append(
            "Sensitive/runtime files are tracked in Git: " + ", ".join(sensitive_tracked)
        )
    passed = (
        git["is_git_repo"]
        and not missing_from_git
        and not git["dirty"]
        and bool(validation["valid"])
        and version_file_matches
        and schemas_valid
        and bool(test_files)
        and not sensitive_tracked
    )
    return {
        "audit_version": "1.0",
        "repository": str(root),
        "git": git,
        "release": {
            "release_id": validation.get("release_id"),
            "release_version": validation.get("release_version"),
            "manifest_hash": validation.get("manifest_hash"),
            "manifest_valid": bool(validation["valid"]),
            "agent_count": validation.get("agent_count"),
            "errors": validation["errors"],
            "warnings": validation.get("warnings", []),
            "version_file": version_value,
            "version_file_matches_manifest": version_file_matches,
        },
        "files": {
            "tracked_count": len(tracked),
            "expected_count": len(expected),
            "expected_missing_from_git": missing_from_git,
            "modified": git.get("modified", []),
            "untracked": git.get("untracked", []),
            "sensitive_tracked": sensitive_tracked,
        },
        "agents": {
            "definition_dirs_present": [
                agent_dir
                for agent_dir in EXPECTED_AGENT_DIRS
                if (root / "agents" / agent_dir / "AGENT.md").is_file()
            ],
            "skills_present": [
                skill_dir
                for skill_dir in EXPECTED_SKILL_DIRS
                if (root / "skills" / skill_dir / "SKILL.md").is_file()
            ],
        },
        "configs_checked": [str(path) for path, _ in loaded_configs],
        "schemas": {"valid": schemas_valid, "count": len(schema_files), "errors": schema_errors},
        "regression_tests": {"present": bool(test_files), "count": len(test_files)},
        "governance": {"passed": passed, "findings": findings},
    }


def generate_release_notes(
    *,
    repo_root: str | Path = ROOT,
    manifest_path: str | Path | None = None,
    limit_commits: int = 10,
) -> str:
    root = Path(repo_root)
    manifest_file = Path(
        manifest_path or os.getenv("MAMF_RELEASE_MANIFEST") or root / "release-manifest.yaml"
    )
    manifest = load_release_manifest(manifest_file)
    validation = validate_release_manifest(manifest)
    git = get_git_info(root)
    _, commits = _run_git(root, "log", f"-{limit_commits}", "--oneline")
    lines = [
        f"# Release {manifest.get('release_id', 'unknown')}",
        "",
        f"- **Release version:** {manifest.get('release_version')}",
        f"- **Released at:** {manifest.get('released_at', 'N/A')}",
        f"- **Git commit:** {git.get('commit_sha') or 'N/A'}",
        f"- **Git branch:** {git.get('branch') or 'N/A'}",
        f"- **Manifest hash:** {validation.get('manifest_hash')}",
        f"- **Evaluation rules version:** {manifest.get('evaluation_rules_version')}",
        f"- **Workflow versions:** {json.dumps(manifest.get('workflow_versions') or {}, sort_keys=True)}",
        "",
        "## Agent Versions",
        "",
        "| Agent | Version | Prompt | Model | Skills |",
        "| --- | --- | --- | --- | --- |",
    ]
    for agent_id, spec in (manifest.get("agents") or {}).items():
        if not isinstance(spec, dict):
            continue
        skills = [
            (item.get("skill") if isinstance(item, dict) else str(item))
            for item in (spec.get("skills") or [])
        ]
        lines.append(
            f"| {agent_id} | {spec.get('version')} | {spec.get('prompt_version')} | "
            f"{spec.get('model_config_ref', 'N/A')} | {', '.join(skills) or 'N/A'} |"
        )
    lines.extend(["", "## Recent Commits", ""])
    lines.append("```text")
    lines.append(commits or "No Git history available.")
    lines.append("```")
    changelog = root / "CHANGELOG.md"
    if changelog.is_file():
        lines.extend(["", "## Changelog Reference", "", "See `CHANGELOG.md`.", ""])
    return "\n".join(lines) + "\n"


def validate_round_release(
    snapshot_or_result: dict[str, Any],
    *,
    manifest: dict[str, Any] | None = None,
    manifest_path: str | Path | None = None,
) -> dict[str, Any]:
    result = snapshot_or_result.get("result") if isinstance(snapshot_or_result.get("result"), dict) else snapshot_or_result
    metadata = result.get("metadata") or {}
    round_meta = snapshot_or_result.get("round") or {}
    release = (
        round_meta.get("release")
        if isinstance(round_meta, dict)
        else None
    ) or metadata.get("release") or {}
    recorded_manifest = release.get("manifest") if isinstance(release, dict) else None
    if manifest is None:
        manifest = recorded_manifest or load_release_manifest(manifest_path)
    release_id = metadata.get("release_id") or release.get("release_id")
    mismatches: list[str] = []
    if isinstance(manifest, dict):
        manifest_agents = manifest.get("agents") or {}
        recorded_agents = {}
        configuration = (result.get("metadata") or {}).get("configuration_snapshot") or {}
        recorded_agents = configuration.get("agent_versions") or {}
        if not recorded_agents:
            # Fall back to task executions in snapshot/result.
            for task in result.get("tasks") or []:
                agent_id = task.get("agent_id")
                if agent_id:
                    recorded_agents[agent_id] = {
                        "version": task.get("agent_version"),
                        "prompt_version": task.get("prompt_version"),
                    }
        for agent_id, recorded in recorded_agents.items():
            spec = manifest_agents.get(agent_id)
            if not isinstance(spec, dict):
                mismatches.append(f"Agent '{agent_id}' missing from release manifest")
                continue
            if str(spec.get("version")) != str(recorded.get("version")):
                mismatches.append(
                    f"Agent '{agent_id}' version mismatch: round={recorded.get('version')}, manifest={spec.get('version')}"
                )
            if str(spec.get("prompt_version")) != str(recorded.get("prompt_version")):
                mismatches.append(
                    f"Agent '{agent_id}' prompt_version mismatch: round={recorded.get('prompt_version')}, manifest={spec.get('prompt_version')}"
                )
    return {
        "valid": not mismatches,
        "release_id": release_id,
        "manifest_release_id": (
            manifest.get("release_id") if isinstance(manifest, dict) else None
        ),
        "git_commit_sha": metadata.get("git_commit_sha") or release.get("git_commit_sha"),
        "mismatches": mismatches,
    }
