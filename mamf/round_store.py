from __future__ import annotations

import copy
import json
import zipfile
from pathlib import Path
from typing import Any

from .errors import AuditError, InputError
from .timeutil import parse_datetime, format_timestamp
from .util import canonical_json, sha256_data, sha256_text

SNAPSHOT_VERSION = "1.0"


def _safe_name(value: str) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch in ("-", "_", ".") else "_" for ch in value)
    return cleaned.strip("._") or "round"


def _quality_average(result: dict[str, Any]) -> float | None:
    """Execution acceptance average (contract/execution quality only)."""
    scores = []
    for task in result.get("tasks") or []:
        value = task.get("execution_acceptance_score", (task.get("evaluation") or {}).get("score") if isinstance(task.get("evaluation"), dict) else task.get("score"))
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            scores.append(float(value))
    if not scores:
        return None
    return round(sum(scores) / len(scores), 2)


def _domain_quality_average(result: dict[str, Any]) -> float | None:
    scorecards = result.get("quality_scorecards")
    scores: list[float] = []
    if isinstance(scorecards, dict):
        for item in scorecards.values():
            if isinstance(item, dict):
                value = item.get("domain_quality_score")
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    scores.append(float(value))
    if not scores:
        for task in result.get("tasks") or []:
            value = task.get("domain_quality_score")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                scores.append(float(value))
    if not scores:
        return None
    return round(sum(scores) / len(scores), 2)


def _market_date(result: dict[str, Any], run_input: dict[str, Any] | None) -> str | None:
    if isinstance(run_input, dict):
        explicit = run_input.get("market_date")
        if isinstance(explicit, str) and explicit.strip():
            return explicit.strip()[:10]
        as_of = run_input.get("as_of") or run_input.get("run_timestamp")
        if isinstance(as_of, str) and len(as_of.strip()) >= 10:
            return as_of.strip()[:10]
    data_validation = result.get("data_validation") or {}
    as_of = data_validation.get("as_of")
    if isinstance(as_of, str) and len(as_of.strip()) >= 10:
        return as_of.strip()[:10]
    run_timestamp = result.get("run_timestamp")
    if isinstance(run_timestamp, str) and len(run_timestamp.strip()) >= 10:
        return run_timestamp.strip()[:10]
    return None


def _execution_status(task: dict[str, Any]) -> str:
    standard_report = task.get("standard_report")
    if isinstance(standard_report, dict) and standard_report.get("execution_status"):
        value = str(standard_report["execution_status"]).strip().lower()
        if value == "completed":
            value = "success"
        return value
    agent_result = task.get("agent_result")
    if isinstance(agent_result, dict) and agent_result.get("execution_status"):
        return str(agent_result["execution_status"]).strip().lower()
    status = str(task.get("status") or "").upper()
    mapping = {
        "ACCEPTED": "success",
        "BLOCKED": "blocked",
        "FAILED": "failed",
        "TIMED_OUT": "failed",
        "REJECTED": "failed",
        "PENDING": "pending",
        "ASSIGNED": "pending",
        "RUNNING": "running",
        "REVIEWING": "running",
    }
    return mapping.get(status, status.lower() or "unknown")


def build_round_snapshot(
    result: dict[str, Any],
    *,
    run_input: dict[str, Any] | None = None,
    workflow_version: str | None = None,
) -> dict[str, Any]:
    metadata = result.get("metadata") or {}
    round_id = result["run_id"]
    round_info = result.get("round_info") or {}
    round_number = round_info.get("round_number")
    tasks = result.get("tasks") or []
    configuration_snapshot = metadata.get("configuration_snapshot") or {}
    if not configuration_snapshot:
        configuration_snapshot = {
            "registry_hash": metadata.get("registry_hash"),
            "config_versions": metadata.get("config_versions"),
            "workflow_id": result.get("workflow_id"),
            "workflow_version": workflow_version
            or (metadata.get("config_versions") or {}).get("workflow"),
            "execution_mode": result.get("execution_mode"),
            "evaluator_version": metadata.get("evaluator_version"),
        }
    configuration = copy.deepcopy(configuration_snapshot)
    inputs = {}
    if isinstance(run_input, dict) and isinstance(run_input.get("inputs"), dict):
        inputs = copy.deepcopy(run_input["inputs"])
    inputs_hash = metadata.get("inputs_hash") or sha256_data(inputs)
    market_data = {
        "as_of": (
            run_input.get("as_of")
            if isinstance(run_input, dict) and run_input.get("as_of")
            else result.get("run_timestamp")
        ),
        "inputs": inputs,
        "inputs_hash": inputs_hash,
        "input_refs": sorted(inputs.keys()),
    }

    agent_executions: list[dict[str, Any]] = []
    execution_by_task: dict[str, str] = {}
    skill_executions: list[dict[str, Any]] = []
    agent_outputs: list[dict[str, Any]] = []
    evaluation_results: list[dict[str, Any]] = []
    input_references: list[dict[str, Any]] = []
    for index, task in enumerate(tasks, start=1):
        task_id = task.get("task_id")
        execution_id = f"EXEC-{round_id}-{index:02d}"
        execution_by_task[str(task_id)] = execution_id
        agent_result = task.get("agent_result")
        model = (
            task.get("model")
            or (agent_result.get("model") if isinstance(agent_result, dict) else None)
            or task.get("model_config_ref")
        )
        prompt_version = (
            task.get("prompt_version")
            or (agent_result.get("prompt_version") if isinstance(agent_result, dict) else None)
        )
        skills_used = task.get("skills_used")
        if not isinstance(skills_used, list):
            if isinstance(agent_result, dict) and isinstance(agent_result.get("skills_used"), list):
                skills_used = agent_result["skills_used"]
            else:
                skills_used = []
        agent_execution = {
            "execution_id": execution_id,
            "round_id": round_id,
            "task_id": task_id,
            "agent_id": task.get("agent_id"),
            "agent_name": task.get("agent_name"),
            "agent_version": task.get("agent_version"),
            "model_name": model,
            "prompt_version": prompt_version,
            "skills_used": skills_used,
            "status": task.get("status"),
            "execution_status": _execution_status(task),
            "priority": task.get("priority"),
            "task_type": task.get("task_type"),
            "dependencies": list(task.get("dependencies") or []),
            "responsibility": list(task.get("responsibility") or []),
            "allowed_tools": list(task.get("allowed_tools") or []),
            "started_at": task.get("started_at") or metadata.get("completed_at") or result.get("run_timestamp"),
            "completed_at": task.get("completed_at") or metadata.get("completed_at") or result.get("run_timestamp"),
            "duration_ms": task.get("duration_ms"),
            "attempts": task.get("attempts", 0),
            "input_hash": task.get("input_hash"),
            "output_hash": task.get("output_hash"),
            "input_ref": task.get("input_ref"),
            "output_ref": task.get("output_ref"),
            "error_details": task.get("error"),
            "evaluation_verdict": task.get("evaluation_verdict"),
            "evaluation_score": task.get("score"),
            "skills_executed": [
                str(item.get("skill_id"))
                for item in (task.get("skill_executions") or [])
                if isinstance(item, dict)
                and str(item.get("invocation_status", "")).upper() == "EXECUTED"
            ],
        }
        agent_executions.append(agent_execution)

        for skill in task.get("skill_executions") or []:
            if not isinstance(skill, dict):
                continue
            record = copy.deepcopy(skill)
            record.setdefault("round_id", round_id)
            record["execution_id"] = execution_id
            skill_executions.append(record)

        input_references.append(
            {
                "reference_id": f"INREF-{round_id}-{index:02d}",
                "round_id": round_id,
                "execution_id": execution_id,
                "task_id": task_id,
                "agent_id": task.get("agent_id"),
                "input_ref": task.get("input_ref"),
                "input_hash": task.get("input_hash"),
                "upstream_task_ids": list(task.get("dependencies") or []),
                "upstream_output_refs": [
                    item.get("output_ref")
                    for item in tasks
                    if item.get("agent_id") in (task.get("dependencies") or [])
                    and item.get("output_ref")
                ],
            }
        )

        standard_report = task.get("standard_report")
        agent_outputs.append(
            {
                "output_id": f"OUT-{round_id}-{index:02d}",
                "round_id": round_id,
                "execution_id": execution_id,
                "task_id": task_id,
                "agent_id": task.get("agent_id"),
                "agent_version": task.get("agent_version"),
                "output_ref": task.get("output_ref"),
                "output_hash": task.get("output_hash"),
                "result": copy.deepcopy(agent_result),
                "standard_report": copy.deepcopy(standard_report),
                "evidence_refs": (
                    agent_result.get("evidence_refs")
                    if isinstance(agent_result, dict)
                    else None
                ),
                "advice": (
                    None
                    if not isinstance(agent_result, dict)
                    else agent_result.get("advice", agent_result.get("recommendation"))
                ),
                "limitations": (
                    agent_result.get("limitations")
                    if isinstance(agent_result, dict)
                    else None
                ),
                "issues": (
                    task.get("issues")
                    if task.get("issues") is not None
                    else (
                        agent_result.get("issues")
                        if isinstance(agent_result, dict)
                        else None
                    )
                ),
                "improvement_suggestions": (
                    agent_result.get("improvement_suggestions")
                    if isinstance(agent_result, dict)
                    else None
                ),
            }
        )

        evaluation = task.get("evaluation")
        if isinstance(evaluation, dict):
            evaluation_record = copy.deepcopy(evaluation)
            evaluation_record["round_id"] = round_id
            evaluation_record["quality_score"] = evaluation.get("score")
            dimensions = evaluation.get("dimensions") or {}
            evaluation_record["evidence_score"] = dimensions.get("evidence_traceability")
            evaluation_record["completeness_score"] = dimensions.get("completeness")
            evaluation_record["reliability_score"] = 100.0 if task.get("accepted") else 0.0
            evaluation_results.append(evaluation_record)

    human_approval = result.get("human_approval") or {}
    approval_records: list[dict[str, Any]] = []
    if isinstance(human_approval, dict):
        approval_records.append(
            {
                "approval_id": f"APPROVAL-{round_id}-01",
                "round_id": round_id,
                "approval_type": "round_release_or_action",
                "subject_id": round_id,
                "approver": human_approval.get("approver"),
                "role": "human",
                "approved": bool(human_approval.get("approved")),
                "status": "APPROVED" if human_approval.get("approved") else "PENDING",
                "timestamp": human_approval.get("timestamp"),
                "note": human_approval.get("note"),
            }
        )
    improvement_center = result.get("improvement_center") or {}
    for record in improvement_center.get("records") or []:
        if not isinstance(record, dict):
            continue
        approval = record.get("human_approval_record") or {}
        approved_by = approval.get("approved_by") if isinstance(approval, dict) else None
        if isinstance(approved_by, list):
            for approver_index, approver in enumerate(approved_by, start=1):
                approval_records.append(
                    {
                        "approval_id": f"APPROVAL-{record.get('proposal_id')}-{approver_index:02d}",
                        "round_id": round_id,
                        "approval_type": "improvement_deployment",
                        "subject_id": record.get("proposal_id"),
                        "approver": approver,
                        "role": "human",
                        "approved": True,
                        "status": "APPROVED",
                        "timestamp": record.get("evaluated_at"),
                        "note": record.get("summary"),
                    }
                )

    evaluation_versions = sorted(
        {
            str(item.get("evaluator_version"))
            for item in evaluation_results
            if item.get("evaluator_version")
        }
    )

    summary = {
        "overall_assessment": result.get("status"),
        "publication_allowed": result.get("publication_allowed"),
        "agent_execution_count": len(agent_executions),
        "accepted_agent_count": sum(1 for task in tasks if task.get("accepted")),
        "issue_count": len(result.get("issues") or []),
        "improvement_task_count": len(result.get("improvement_tasks") or []),
        "findings_count": len(result.get("findings") or []),
        "tava_status": (result.get("verification") or {}).get("status"),
        "risk_gate_status": (result.get("risk_gate") or {}).get("status"),
        "execution_acceptance_average": _quality_average(result),
        "domain_quality_average": _domain_quality_average(result),
        "governance_pass_rate": (result.get("metrics") or {}).get("governance_pass_rate"),
        "waiting_for_approval": bool(result.get("waiting_for_approval", True)),
        "next_round_proposed": isinstance(result.get("next_round_proposal"), dict),
    }
    release = metadata.get("release")
    if not isinstance(release, dict):
        release = {
            "release_id": metadata.get("release_id"),
            "release_version": metadata.get("release_version"),
            "manifest_hash": metadata.get("release_manifest_hash"),
            "manifest_valid": metadata.get("release_manifest_valid"),
            "git_commit_sha": metadata.get("git_commit_sha"),
            "git_short_sha": metadata.get("git_short_sha"),
            "git_branch": metadata.get("git_branch"),
            "git_dirty": metadata.get("git_dirty"),
            "manifest": None,
        }
    release = copy.deepcopy(release)
    round_meta = {
        "round_id": round_id,
        "round_number": round_number,
        "workflow_id": result.get("workflow_id"),
        "workflow_version": configuration.get("workflow_version")
        or (metadata.get("config_versions") or {}).get("workflow"),
        "market_date": _market_date(result, run_input),
        "status": result.get("status"),
        "started_at": result.get("run_timestamp"),
        "completed_at": metadata.get("completed_at") or result.get("run_timestamp"),
        "configuration": configuration,
        "release": release,
        "release_id": release.get("release_id"),
        "git_commit_sha": release.get("git_commit_sha"),
        "git_branch": release.get("git_branch"),
        "git_dirty": release.get("git_dirty"),
        "evaluation_versions": evaluation_versions,
        "summary": summary,
        "round_info": copy.deepcopy(round_info),
    }
    snapshot = {
        "snapshot_version": SNAPSHOT_VERSION,
        "round": round_meta,
        "summary": summary,
        "configuration": copy.deepcopy(configuration),
        "release": release,
        "market_data": market_data,
        "agent_executions": agent_executions,
        "skill_executions": skill_executions,
        "agent_outputs": agent_outputs,
        "evaluation_results": evaluation_results,
        "agent_issues": copy.deepcopy(result.get("issues") or []),
        "improvement_tasks": copy.deepcopy(result.get("improvement_tasks") or []),
        "approval_records": approval_records,
        "agent_input_references": input_references,
        "next_round_proposal": copy.deepcopy(result.get("next_round_proposal")),
        "result": copy.deepcopy(result),
    }
    return snapshot


def snapshot_hash(snapshot: dict[str, Any]) -> str:
    payload = {key: value for key, value in snapshot.items() if key != "content_hash"}
    return sha256_data(payload)


class RoundStore:
    def __init__(self, state_dir: str | Path):
        self.state_dir = Path(state_dir)
        self.history_dir = self.state_dir / "round_history"
        self.snapshots_dir = self.history_dir / "snapshots"
        self.index_path = self.history_dir / "rounds.jsonl"
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)

    def _read_index(self) -> list[dict[str, Any]]:
        if not self.index_path.is_file():
            return []
        entries: list[dict[str, Any]] = []
        for line_number, line in enumerate(
            self.index_path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AuditError(
                    f"Round history index line {line_number} is invalid JSON: {exc}"
                ) from exc
            if isinstance(entry, dict):
                entries.append(entry)
        return entries

    def _latest_by_round(self) -> dict[str, dict[str, Any]]:
        latest: dict[str, dict[str, Any]] = {}
        for entry in self._read_index():
            round_id = entry.get("round_id")
            if isinstance(round_id, str):
                latest[round_id] = entry
        return latest

    def round_identity(self, round_id: str) -> dict[str, Any]:
        latest = self._latest_by_round()
        existing = latest.get(round_id)
        if existing is not None:
            return {
                "round_id": round_id,
                "round_number": existing.get("round_number"),
                "revision": existing.get("revision", 1),
                "exists": True,
            }
        next_number = max(
            (int(entry.get("round_number") or 0) for entry in latest.values()),
            default=0,
        ) + 1
        return {
            "round_id": round_id,
            "round_number": next_number,
            "revision": 1,
            "exists": False,
        }

    def next_round_number(self) -> int:
        latest = self._latest_by_round()
        return max(
            (int(entry.get("round_number") or 0) for entry in latest.values()),
            default=0,
        ) + 1

    def save_snapshot(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        snapshot = copy.deepcopy(snapshot)
        round_meta = snapshot.get("round") or {}
        round_id = str(round_meta.get("round_id") or snapshot.get("result", {}).get("run_id"))
        if not round_id:
            raise AuditError("Round snapshot has no round_id")
        latest = self._latest_by_round()
        existing = latest.get(round_id)
        round_info = round_meta.get("round_info") or {}

        if existing is not None:
            round_number = existing.get("round_number") or round_meta.get("round_number")
            candidate_revision = int(existing.get("revision") or 1)
        else:
            round_number = round_meta.get("round_number")
            if round_number is None:
                round_number = round_info.get("round_number")
            if round_number is None:
                round_number = self.next_round_number()
            candidate_revision = int(
                round_meta.get("revision")
                or round_info.get("revision")
                or 1
            )

        snapshot["round"]["round_id"] = round_id
        snapshot["round"]["round_number"] = round_number
        snapshot["round"]["revision"] = candidate_revision
        candidate_hash = snapshot_hash(snapshot)

        if existing is not None and existing.get("content_hash") == candidate_hash:
            return {
                "saved": False,
                "reused": True,
                "round_id": round_id,
                "round_number": existing.get("round_number"),
                "revision": existing.get("revision", 1),
                "snapshot_file": existing.get("snapshot_file"),
                "content_hash": candidate_hash,
            }

        if existing is not None:
            revision = int(existing.get("revision") or 1) + 1
            snapshot["round"]["revision"] = revision
            content_hash = snapshot_hash(snapshot)
            snapshot_file = f"{_safe_name(round_id)}-rev{revision}-{content_hash[:8]}.json"
        else:
            revision = candidate_revision
            content_hash = candidate_hash
            snapshot_file = f"{_safe_name(round_id)}.json"
            candidate = self.snapshots_dir / snapshot_file
            if candidate.exists():
                snapshot_file = f"{_safe_name(round_id)}-{content_hash[:8]}.json"

        snapshot["content_hash"] = content_hash
        snapshot_path = self.snapshots_dir / snapshot_file
        snapshot_path.write_text(
            json.dumps(snapshot, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        summary = snapshot.get("summary") or round_meta.get("summary") or {}
        entry = {
            "round_id": round_id,
            "round_number": round_number,
            "revision": revision,
            "snapshot_file": snapshot_file,
            "content_hash": content_hash,
            "status": round_meta.get("status"),
            "workflow_id": round_meta.get("workflow_id"),
            "workflow_version": round_meta.get("workflow_version"),
            "market_date": round_meta.get("market_date"),
            "started_at": round_meta.get("started_at"),
            "completed_at": round_meta.get("completed_at"),
            "agent_execution_count": summary.get("agent_execution_count", 0),
            "issue_count": summary.get("issue_count", 0),
            "improvement_task_count": summary.get("improvement_task_count", 0),
            "findings_count": summary.get("findings_count", 0),
            "tava_status": summary.get("tava_status"),
            "risk_gate_status": summary.get("risk_gate_status"),
            "execution_acceptance_average": summary.get("execution_acceptance_average"),
            "domain_quality_average": summary.get("domain_quality_average"),
            "governance_pass_rate": summary.get("governance_pass_rate"),
            "quality_average": summary.get("execution_acceptance_average"),
            "accepted_agent_count": summary.get("accepted_agent_count", 0),
            "waiting_for_approval": summary.get("waiting_for_approval"),
            "release_id": (round_meta.get("release") or {}).get("release_id")
            or round_meta.get("release_id"),
            "release_version": (round_meta.get("release") or {}).get("release_version"),
            "git_commit_sha": (round_meta.get("release") or {}).get("git_commit_sha")
            or round_meta.get("git_commit_sha"),
            "git_branch": (round_meta.get("release") or {}).get("git_branch")
            or round_meta.get("git_branch"),
            "git_dirty": (round_meta.get("release") or {}).get("git_dirty")
            if "git_dirty" in (round_meta.get("release") or {})
            else round_meta.get("git_dirty"),
            "release_manifest_valid": (round_meta.get("release") or {}).get(
                "manifest_valid"
            ),
        }
        with self.index_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True, ensure_ascii=True) + "\n")
        return {
            "saved": True,
            "reused": False,
            "round_id": round_id,
            "round_number": round_number,
            "revision": revision,
            "snapshot_file": snapshot_file,
            "content_hash": content_hash,
        }

    def import_snapshot(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        return self.save_snapshot(snapshot)

    def list_rounds(self) -> list[dict[str, Any]]:
        latest = self._latest_by_round()
        return sorted(
            latest.values(),
            key=lambda entry: (int(entry.get("round_number") or 0), str(entry.get("round_id"))),
        )

    def load_latest_snapshot(self, round_id: str) -> dict[str, Any] | None:
        latest = self._latest_by_round()
        entry = latest.get(round_id)
        if entry is None:
            return None
        path = self.snapshots_dir / str(entry.get("snapshot_file"))
        if not path.is_file():
            raise AuditError(f"Round snapshot file not found: {path}")
        try:
            snapshot = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise AuditError(f"Cannot read round snapshot {path}: {exc}") from exc
        if not isinstance(snapshot, dict):
            raise AuditError(f"Round snapshot {path} must be a JSON object")
        return snapshot

    def load_round(self, round_id: str) -> dict[str, Any]:
        snapshot = self.load_latest_snapshot(round_id)
        if snapshot is None:
            raise InputError(f"Round not found: {round_id}")
        return snapshot

    def reconstruct_round(self, round_id: str) -> dict[str, Any]:
        snapshot = self.load_round(round_id)
        recorded = snapshot.get("content_hash")
        if recorded and recorded != snapshot_hash(snapshot):
            raise AuditError(f"Round snapshot integrity check failed for '{round_id}'")
        result = snapshot.get("result")
        if not isinstance(result, dict):
            raise AuditError(f"Round snapshot '{round_id}' does not contain a reconstructable result")
        return copy.deepcopy(result)

    def export_jsonl(self, out_path: str | Path) -> dict[str, Any]:
        path = Path(out_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        records = 0
        rounds_exported = 0
        lines: list[str] = []
        for entry in self.list_rounds():
            snapshot = self.load_latest_snapshot(str(entry["round_id"]))
            if snapshot is None:
                continue
            rounds_exported += 1
            round_meta = snapshot.get("round") or {}
            record_sets: list[tuple[str, list[dict[str, Any]]]] = [
                ("analysis_round", [round_meta]),
                ("agent_execution", snapshot.get("agent_executions") or []),
                ("skill_execution", snapshot.get("skill_executions") or []),
                ("evaluation_result", snapshot.get("evaluation_results") or []),
                ("agent_output", snapshot.get("agent_outputs") or []),
                (
                    "agent_input_reference",
                    snapshot.get("agent_input_references") or [],
                ),
                ("agent_issue", snapshot.get("agent_issues") or []),
                ("improvement_task", snapshot.get("improvement_tasks") or []),
                ("approval_record", snapshot.get("approval_records") or []),
            ]
            for record_type, items in record_sets:
                for item in items:
                    line = {
                        "record_type": record_type,
                        "round_id": entry["round_id"],
                        "data": item,
                    }
                    lines.append(json.dumps(line, sort_keys=True, ensure_ascii=True))
                    records += 1
            lines.append(
                json.dumps(
                    {
                        "record_type": "round_snapshot",
                        "round_id": entry["round_id"],
                        "data": snapshot,
                    },
                    sort_keys=True,
                    ensure_ascii=True,
                )
            )
            records += 1
        path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return {
            "path": str(path),
            "rounds_exported": rounds_exported,
            "records": records,
        }

    def import_jsonl(self, in_path: str | Path) -> dict[str, Any]:
        path = Path(in_path)
        if not path.is_file():
            raise InputError(f"Export file not found: {path}")
        imported = 0
        skipped = 0
        for line_number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise InputError(
                    f"Invalid JSONL at line {line_number} in {path}: {exc}"
                ) from exc
            if not isinstance(record, dict):
                continue
            if record.get("record_type") != "round_snapshot":
                continue
            snapshot = record.get("data")
            if not isinstance(snapshot, dict):
                continue
            outcome = self.save_snapshot(snapshot)
            if outcome.get("saved"):
                imported += 1
            else:
                skipped += 1
        return {"rounds_imported": imported, "rounds_skipped": skipped}

    def backup_zip(self, zip_path: str | Path) -> dict[str, Any]:
        path = Path(zip_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for file_path in sorted(self.history_dir.rglob("*")):
                if file_path.is_file():
                    archive.write(file_path, file_path.relative_to(self.state_dir))
        return {"path": str(path)}

    @staticmethod
    def restore_zip(zip_path: str | Path, state_dir: str | Path) -> dict[str, Any]:
        path = Path(zip_path)
        if not path.is_file():
            raise InputError(f"Backup archive not found: {path}")
        target = Path(state_dir)
        target.mkdir(parents=True, exist_ok=True)
        extracted = 0
        with zipfile.ZipFile(path, "r") as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                member = Path(info.filename)
                if member.is_absolute() or ".." in member.parts:
                    raise AuditError(f"Unsafe path in backup archive: {info.filename}")
                destination = target / member
                destination.parent.mkdir(parents=True, exist_ok=True)
                data = archive.read(info)
                if destination.exists():
                    continue
                destination.write_bytes(data)
                extracted += 1
        return {"path": str(target), "files_restored": extracted}
