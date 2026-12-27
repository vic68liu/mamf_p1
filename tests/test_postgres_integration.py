from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from conftest import ROOT


def test_postgres_schema_and_optional_store_import() -> None:
    from mamf.postgres_store import PostgresRoundStore

    assert PostgresRoundStore is not None


@pytest.mark.skipif(
    not os.getenv("MAMF_TEST_POSTGRES_DSN"),
    reason="Set MAMF_TEST_POSTGRES_DSN to run PostgreSQL integration test",
)
def test_postgres_store_saves_round_and_cli_sync(tmp_path, capsys) -> None:
    import psycopg
    from mamf.cli import main

    dsn = os.environ["MAMF_TEST_POSTGRES_DSN"]
    state = tmp_path / "state"
    template = json.loads((ROOT / "examples" / "sample_round.json").read_text(encoding="utf-8"))
    template["run_id"] = "TR-PGTEST-001"
    template["idempotency_key"] = "TR-PGTEST-001"
    from mamf.manager import AgentManager
    from mamf.loader import load_config

    config = load_config(ROOT / "config" / "round")
    result = AgentManager(config, state_dir=state).run(template)
    assert result["status"] == "CONDITIONAL"
    assert result["metadata"]["release_id"] == "trading-mamf-1.1.0"
    assert result["metadata"]["git_commit_sha"]

    assert main(
        ["history", "sync-postgres", "--dsn", dsn, "--state-dir", str(state)]
    ) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["rounds_synced"] == 1
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT release_id, git_commit_sha, release_manifest FROM analysis_round WHERE round_id = %s",
                (template["run_id"],),
            )
            row = cursor.fetchone()
            assert row is not None
            assert row[0] == "trading-mamf-1.1.0"
            assert row[1]
            assert row[2] is not None
            cursor.execute(
                "SELECT COUNT(*) FROM release_manifest WHERE release_id = %s",
                ("trading-mamf-1.1.0",),
            )
            assert cursor.fetchone()[0] >= 1
            cursor.execute(
                "SELECT COUNT(*) FROM agent_execution WHERE round_id = %s",
                (template["run_id"],),
            )
            assert cursor.fetchone()[0] == 6
            cursor.execute(
                "SELECT COUNT(*) FROM improvement_task WHERE round_id = %s",
                (template["run_id"],),
            )
            assert cursor.fetchone()[0] == 3
