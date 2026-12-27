from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .errors import ConfigError

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCHEMA_PATH = PROJECT_ROOT / "sql" / "postgresql_schema.sql"
MIGRATIONS_DIR = PROJECT_ROOT / "migrations"


def _json(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, sort_keys=True, ensure_ascii=True)


class PostgresRoundStore:
    """Optional PostgreSQL writer for the authoritative round-history database.

    P1 uses the deterministic local RoundStore (JSON/JSONL) by default. Production
    deployments can install psycopg and pass a PostgreSQL DSN to persist the same
    structured snapshot records using sql/postgresql_schema.sql.
    """

    def __init__(
        self,
        dsn: str,
        *,
        schema_path: str | Path | None = None,
    ):
        self.dsn = dsn
        self.schema_path = Path(schema_path) if schema_path else DEFAULT_SCHEMA_PATH
        self._connection: Any | None = None

    def _connect(self) -> Any:
        if self._connection is not None:
            return self._connection
        try:
            import psycopg  # type: ignore
        except ImportError as exc:  # pragma: no cover - depends on optional deployment package
            raise ConfigError(
                "PostgreSQL storage requires the optional 'psycopg' package. "
                "Install psycopg or use the local RoundStore."
            ) from exc
        self._connection = psycopg.connect(self.dsn)
        return self._connection

    def ensure_schema(self) -> None:
        connection = self._connect()
        schema_sql = self.schema_path.read_text(encoding="utf-8")
        migration_sqls: list[str] = []
        if MIGRATIONS_DIR.is_dir():
            for migration in sorted(MIGRATIONS_DIR.glob("*.sql")):
                migration_sqls.append(migration.read_text(encoding="utf-8"))
        with connection.cursor() as cursor:
            cursor.execute(schema_sql)
            for sql in migration_sqls:
                cursor.execute(sql)
        connection.commit()

    def save_snapshot(self, snapshot: dict[str, Any]) -> dict[str, Any]:
        connection = self._connect()
        round_meta = snapshot.get("round") or {}
        round_id = round_meta.get("round_id") or (snapshot.get("result") or {}).get("run_id")
        if not round_id:
            raise ConfigError("Round snapshot has no round_id")
        summary = snapshot.get("summary") or round_meta.get("summary") or {}
        configuration = snapshot.get("configuration") or round_meta.get("configuration") or {}
        market_data = snapshot.get("market_data") or {}
        release = (
            snapshot.get("release")
            or round_meta.get("release")
            or (snapshot.get("result") or {}).get("metadata", {}).get("release")
            or {}
        )
        if not isinstance(release, dict):
            release = {}
        release_id = release.get("release_id") or round_meta.get("release_id")
        git_commit_sha = release.get("git_commit_sha") or round_meta.get("git_commit_sha")
        git_branch = release.get("git_branch") or round_meta.get("git_branch")
        git_dirty = release.get("git_dirty")
        release_manifest = release.get("manifest")
        manifest_hash = release.get("manifest_hash")
        release_version = release.get("release_version")
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO analysis_round (
                        round_id, round_number, workflow_id, workflow_version, market_date,
                        status, started_at, completed_at, configuration, market_data_ref,
                        summary, release_id, git_commit_sha, git_branch, git_dirty,
                        release_manifest, content_hash
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (round_id) DO NOTHING
                    """,
                    (
                        round_id,
                        round_meta.get("round_number") or 0,
                        round_meta.get("workflow_id"),
                        round_meta.get("workflow_version"),
                        round_meta.get("market_date"),
                        round_meta.get("status") or "UNKNOWN",
                        round_meta.get("started_at"),
                        round_meta.get("completed_at"),
                        _json(configuration),
                        _json(
                            {
                                "as_of": market_data.get("as_of"),
                                "inputs_hash": market_data.get("inputs_hash"),
                                "input_refs": market_data.get("input_refs"),
                            }
                        ),
                        _json(summary),
                        release_id,
                        git_commit_sha,
                        git_branch,
                        git_dirty,
                        _json(release_manifest),
                        snapshot.get("content_hash"),
                    ),
                )
                if release_id:
                    cursor.execute(
                        """
                        INSERT INTO release_manifest (
                            release_id, release_version, git_commit_sha, manifest_hash, manifest
                        ) VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (release_id) DO NOTHING
                        """,
                        (
                            release_id,
                            release_version,
                            git_commit_sha,
                            manifest_hash,
                            _json(release_manifest),
                        ),
                    )

                for task in (snapshot.get("result") or {}).get("tasks") or []:
                    cursor.execute(
                        """
                        INSERT INTO agent_task (
                            task_id, round_id, agent_id, task_type, priority, status,
                            dependencies, attempts, deadline_seconds, error_details
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (round_id, task_id) DO NOTHING
                        """,
                        (
                            task.get("task_id"),
                            round_id,
                            task.get("agent_id"),
                            task.get("task_type"),
                            task.get("priority"),
                            task.get("status") or "UNKNOWN",
                            _json(task.get("dependencies") or []),
                            task.get("attempts", 0),
                            task.get("deadline_seconds"),
                            _json(task.get("error")),
                        ),
                    )

                for execution in snapshot.get("agent_executions") or []:
                    cursor.execute(
                        """
                        INSERT INTO agent_execution (
                            execution_id, round_id, agent_id, agent_version, task_id,
                            model_name, prompt_version, skills_used, status, execution_status,
                            priority, started_at, completed_at, duration_ms, attempts,
                            input_hash, output_hash, input_ref, output_ref, error_details
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (execution_id) DO NOTHING
                        """,
                        (
                            execution.get("execution_id"),
                            round_id,
                            execution.get("agent_id"),
                            execution.get("agent_version"),
                            execution.get("task_id"),
                            execution.get("model_name"),
                            execution.get("prompt_version"),
                            _json(execution.get("skills_used")),
                            execution.get("status") or "UNKNOWN",
                            execution.get("execution_status"),
                            execution.get("priority"),
                            execution.get("started_at"),
                            execution.get("completed_at"),
                            execution.get("duration_ms"),
                            execution.get("attempts", 0),
                            execution.get("input_hash"),
                            execution.get("output_hash"),
                            execution.get("input_ref"),
                            execution.get("output_ref"),
                            _json(execution.get("error_details")),
                        ),
                    )

                for skill in snapshot.get("skill_executions") or []:
                    cursor.execute(
                        """
                        INSERT INTO skill_execution (
                            skill_execution_id, execution_id, round_id, skill_id,
                            skill_version, invocation_status, input_ref, output_ref,
                            started_at, completed_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (skill_execution_id) DO NOTHING
                        """,
                        (
                            skill.get("skill_execution_id"),
                            skill.get("execution_id"),
                            round_id,
                            skill.get("skill_id") or "unknown",
                            skill.get("skill_version"),
                            skill.get("invocation_status"),
                            skill.get("input_ref"),
                            skill.get("output_ref"),
                            skill.get("started_at"),
                            skill.get("completed_at"),
                        ),
                    )

                for reference in snapshot.get("agent_input_references") or []:
                    cursor.execute(
                        """
                        INSERT INTO agent_input_reference (
                            reference_id, round_id, execution_id, task_id, agent_id,
                            input_ref, input_hash, upstream_task_ids, upstream_output_refs
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (reference_id) DO NOTHING
                        """,
                        (
                            reference.get("reference_id"),
                            round_id,
                            reference.get("execution_id"),
                            reference.get("task_id"),
                            reference.get("agent_id"),
                            reference.get("input_ref"),
                            reference.get("input_hash"),
                            _json(reference.get("upstream_task_ids")),
                            _json(reference.get("upstream_output_refs")),
                        ),
                    )

                for output in snapshot.get("agent_outputs") or []:
                    cursor.execute(
                        """
                        INSERT INTO agent_output (
                            output_id, round_id, execution_id, task_id, agent_id,
                            agent_version, output_ref, output_hash, result_json,
                            standard_report, evidence_refs, advice, limitations, issues,
                            improvement_suggestions
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (output_id) DO NOTHING
                        """,
                        (
                            output.get("output_id"),
                            round_id,
                            output.get("execution_id"),
                            output.get("task_id"),
                            output.get("agent_id"),
                            output.get("agent_version"),
                            output.get("output_ref"),
                            output.get("output_hash"),
                            _json(output.get("result")),
                            _json(output.get("standard_report")),
                            _json(output.get("evidence_refs")),
                            _json(output.get("advice")),
                            _json(output.get("limitations")),
                            _json(output.get("issues")),
                            _json(output.get("improvement_suggestions")),
                        ),
                    )

                for evaluation in snapshot.get("evaluation_results") or []:
                    dimensions = evaluation.get("dimensions") or {}
                    cursor.execute(
                        """
                        INSERT INTO evaluation_result (
                            evaluation_id, round_id, task_id, agent_id, agent_version,
                            evaluator_version, weights, dimensions, quality_score,
                            evidence_score, completeness_score, reliability_score,
                            efficiency_score, verdict, accepted, findings, recommendations
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (evaluation_id) DO NOTHING
                        """,
                        (
                            f"{evaluation.get('evaluation_id')}::{round_id}",
                            round_id,
                            evaluation.get("task_id"),
                            evaluation.get("agent_id"),
                            evaluation.get("agent_version"),
                            evaluation.get("evaluator_version"),
                            _json(evaluation.get("weights")),
                            _json(dimensions),
                            evaluation.get("quality_score", evaluation.get("score")),
                            evaluation.get("evidence_score", dimensions.get("evidence_traceability")),
                            evaluation.get("completeness_score", dimensions.get("completeness")),
                            evaluation.get("reliability_score"),
                            dimensions.get("efficiency"),
                            evaluation.get("verdict"),
                            evaluation.get("accepted"),
                            _json(evaluation.get("findings")),
                            _json(evaluation.get("conditions")),
                        ),
                    )

                for issue in snapshot.get("agent_issues") or []:
                    cursor.execute(
                        """
                        INSERT INTO agent_issue (
                            issue_id, round_id, agent_id, agent_version, code, description,
                            severity, priority, evidence, status, source, detected_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (issue_id) DO NOTHING
                        """,
                        (
                            issue.get("issue_id"),
                            round_id,
                            issue.get("agent_id"),
                            issue.get("agent_version"),
                            issue.get("code"),
                            issue.get("description"),
                            issue.get("severity"),
                            issue.get("priority"),
                            _json(issue.get("evidence")),
                            issue.get("status"),
                            issue.get("source"),
                            issue.get("detected_at"),
                        ),
                    )

                for task in snapshot.get("improvement_tasks") or []:
                    cursor.execute(
                        """
                        INSERT INTO improvement_task (
                            task_id, issue_id, round_id, source_round_id, agent_id,
                            agent_version, owner, priority, category, problem, evidence,
                            root_cause, proposed_change, acceptance_criteria,
                            regression_tests, expected_improvement, approval_status,
                            status, human_approval_required, linked_issue_ids, created_at
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (task_id) DO NOTHING
                        """,
                        (
                            task.get("task_id"),
                            task.get("issue_id"),
                            round_id,
                            task.get("source_round_id"),
                            task.get("agent_id"),
                            task.get("agent_version"),
                            task.get("owner"),
                            task.get("priority"),
                            task.get("category"),
                            task.get("problem"),
                            _json(task.get("evidence")),
                            task.get("root_cause"),
                            task.get("proposed_change"),
                            _json(task.get("acceptance_criteria")),
                            _json(task.get("regression_tests")),
                            task.get("expected_improvement"),
                            task.get("approval_status"),
                            task.get("status"),
                            task.get("human_approval_required", True),
                            _json(task.get("linked_issue_ids")),
                            task.get("created_at"),
                        ),
                    )

                for approval in snapshot.get("approval_records") or []:
                    cursor.execute(
                        """
                        INSERT INTO approval_record (
                            approval_id, round_id, approval_type, subject_id, approver,
                            role, approved, status, timestamp, note
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (approval_id) DO NOTHING
                        """,
                        (
                            approval.get("approval_id"),
                            round_id,
                            approval.get("approval_type"),
                            approval.get("subject_id"),
                            approval.get("approver"),
                            approval.get("role"),
                            approval.get("approved"),
                            approval.get("status"),
                            approval.get("timestamp"),
                            approval.get("note"),
                        ),
                    )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        return {"round_id": round_id, "content_hash": snapshot.get("content_hash"), "saved": True}

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None
