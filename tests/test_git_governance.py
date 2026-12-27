from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from mamf.git_governance import (
    audit_repository,
    generate_release_notes,
    get_git_info,
    load_release_manifest,
    release_metadata,
    validate_release_manifest,
    validate_round_release,
)
from mamf.loader import load_config
from mamf.manager import AgentManager
from mamf.round_store import RoundStore
from conftest import ROOT


def test_release_manifest_validates_against_all_registries() -> None:
    manifest = load_release_manifest(ROOT / "release-manifest.yaml")
    configs = [load_config(ROOT / "config"), load_config(ROOT / "config" / "round")]
    result = validate_release_manifest(manifest, configs=configs)
    assert result["valid"] is True
    assert result["errors"] == []
    assert result["release_id"] == "trading-mamf-1.1.0"
    assert result["release_version"] == "1.1.0"
    assert result["agent_count"] == 15
    assert result["manifest_hash"]


def test_release_manifest_detects_versions_skills_and_semver_errors() -> None:
    manifest = load_release_manifest(ROOT / "release-manifest.yaml")
    broken = copy.deepcopy(manifest)
    broken["release_version"] = "1.1"
    broken["agents"]["trader-expert"]["version"] = "1.0"
    broken["agents"]["trader-expert"]["prompt_version"] = "1.0.0"
    broken["agents"]["trader-expert"]["skills"] = []
    result = validate_release_manifest(
        broken, configs=[load_config(ROOT / "config" / "round")]
    )
    assert result["valid"] is False
    assert any("release_version" in error for error in result["errors"])
    assert any("trader-expert" in error and "SemVer" in error for error in result["errors"])
    assert any("missing from manifest" in error for error in result["errors"])

    round_config = load_config(ROOT / "config" / "round")
    modified = copy.deepcopy(round_config)
    for agent in modified["agents"]["agents"]:
        if agent["id"] == "trader-expert":
            agent["version"] = "1.1.0"
            agent["prompt_version"] = "1.1.0"
    mismatch = validate_release_manifest(manifest, configs=[modified])
    assert mismatch["valid"] is False
    assert any("trader-expert" in error and "version mismatch" in error for error in mismatch["errors"])
    assert any("prompt_version mismatch" in error for error in mismatch["errors"])


def test_release_metadata_and_round_tracking(tmp_path) -> None:
    config = load_config(ROOT / "config" / "round")
    metadata = release_metadata(config)
    assert metadata["release_id"] == "trading-mamf-1.1.0"
    assert metadata["release_version"] == "1.1.0"
    assert metadata["manifest_valid"] is True
    assert metadata["manifest_hash"]
    assert "git_commit_sha" in metadata
    assert metadata["git"]["is_git_repo"] is True

    template = json.loads((ROOT / "examples" / "sample_round.json").read_text(encoding="utf-8"))
    result = AgentManager(config, state_dir=tmp_path).run(template)
    meta = result["metadata"]
    assert meta["release_id"] == "trading-mamf-1.1.0"
    assert meta["release_version"] == "1.1.0"
    assert meta["release_manifest_valid"] is True
    assert meta["release_manifest_hash"]
    assert meta["release"]["git"]["is_git_repo"] is True
    assert meta["git_commit_sha"] == get_git_info(ROOT)["commit_sha"]
    assert meta["git_branch"] == get_git_info(ROOT)["branch"]
    assert "git_dirty" in meta

    snapshot = RoundStore(tmp_path).load_round(result["run_id"])
    assert snapshot["round"]["release"]["release_id"] == "trading-mamf-1.1.0"
    assert snapshot["round"]["git_commit_sha"] == meta["git_commit_sha"]
    assert snapshot["release"]["manifest_hash"] == meta["release_manifest_hash"]
    index_rounds = RoundStore(tmp_path).list_rounds()
    assert index_rounds[0]["release_id"] == "trading-mamf-1.1.0"
    assert index_rounds[0]["git_commit_sha"] == meta["git_commit_sha"]

    release_audit = validate_round_release(snapshot, manifest=load_release_manifest())
    assert release_audit["valid"] is True
    assert release_audit["release_id"] == "trading-mamf-1.1.0"

    changed_manifest = copy.deepcopy(load_release_manifest())
    changed_manifest["agents"]["global-macro-analysis"]["version"] = "9.9.9"
    mismatch = validate_round_release(snapshot, manifest=changed_manifest)
    assert mismatch["valid"] is False
    assert any("global-macro-analysis" in item for item in mismatch["mismatches"])


def test_repository_audit_and_release_notes() -> None:
    report = audit_repository(ROOT)
    assert report["audit_version"] == "1.0"
    assert report["git"]["is_git_repo"] is True
    assert report["release"]["manifest_valid"] is True
    assert report["release"]["version_file_matches_manifest"] is True
    assert report["schemas"]["valid"] is True
    assert report["schemas"]["count"] >= 7
    assert report["regression_tests"]["present"] is True
    assert report["regression_tests"]["count"] >= 10
    assert len(report["agents"]["definition_dirs_present"]) == 6
    assert len(report["agents"]["skills_present"]) == 5
    assert "governance" in report
    assert isinstance(report["governance"]["passed"], bool)
    for expected in (
        "agents/manager-agent/AGENT.md",
        "skills/orchestration/SKILL.md",
        "release-manifest.yaml",
    ):
        assert (ROOT / expected).is_file()

    notes = generate_release_notes(repo_root=ROOT)
    assert "# Release trading-mamf-1.1.0" in notes
    assert "global-macro-analysis" in notes
    assert "trading-analysis-round" in notes
    assert "1.1.0" in notes


def test_git_governance_cli(capsys) -> None:
    from mamf.cli import main

    assert main(["release", "check"]) == 0
    check = json.loads(capsys.readouterr().out)
    assert check["valid"] is True

    assert main(["git-audit"]) == 0
    audit = json.loads(capsys.readouterr().out)
    assert audit["git"]["is_git_repo"] is True
    assert "release" in audit

    out_file = Path("release-notes-output.md")
    target = (ROOT / "reports" / "release-notes-output.md")
    try:
        assert main(["release", "notes", "--out", str(target)]) == 0
        capsys.readouterr()
        assert target.is_file()
        assert "Release trading-mamf" in target.read_text(encoding="utf-8")
    finally:
        if target.exists():
            target.unlink()
