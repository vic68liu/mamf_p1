from __future__ import annotations

import json
from pathlib import Path

from mamf.dashboard import render_dashboard
from mamf.target_instruments import (
    collect_target_results,
    load_target_list,
    sync_target_instruments_to_reports,
)


def _fake_workspace(tmp_path: Path) -> tuple[Path, Path]:
    workspace = tmp_path / "workspace"
    etf_dir = workspace / "trader-expert-agent" / "reports" / "etf"
    etf_dir.mkdir(parents=True)
    (etf_dir / "513390_full.html").write_text("<html>report 513390</html>", encoding="utf-8")
    (etf_dir / "513390_report.md").write_text("markdown", encoding="utf-8")
    result_json = etf_dir / "513390-20261227-110000.json"
    result_json.write_text(
        json.dumps(
            {
                "decision": {
                    "status": "insufficient_data",
                    "decision": "INSUFFICIENT_DATA",
                    "score": 0.0857,
                    "data_gate": "CONDITIONAL",
                    "risk_gate": "INSUFFICIENT_DATA",
                    "audit_gate": "CONDITIONAL_PASS",
                    "evidence_completeness": 0.143,
                    "critical_issues": ["RISK_PORTFOLIO_DATA_MISSING"],
                },
                "validation": {"gate": "CONDITIONAL"},
                "aqa": {"status": "FAIL"},
            }
        ),
        encoding="utf-8",
    )
    snapshot_json = etf_dir / "513390-20261227-110000-snapshot.json"
    snapshot_json.write_text(
        json.dumps(
            {
                "timestamp": "2026-12-23T21:00:00Z",
                "data": {
                    "equities": [
                        {
                            "ticker": "513390",
                            "name": "Test ETF",
                            "currency": "CNY",
                            "identity_status": "UNVERIFIED",
                            "price": {
                                "value": 2.451,
                                "observation_date": "2026-12-23T00:00:00Z",
                            },
                        }
                    ]
                },
            }
        ),
        encoding="utf-8",
    )
    summary = {
        "source_list": "../target_instrument_list.txt",
        "target_count": 1,
        "results": [
            {
                "ticker": "513390",
                "name": "Test ETF",
                "mode": "exchange_price_provider",
                "exit_code": 0,
                "html": "reports/etf/513390_full.html",
                "report": "reports/etf/513390_report.md",
                "json": "reports/etf/513390-20261227-110000.json",
                "db_run": "RUN-TEST",
            }
        ],
    }
    (etf_dir / "target_run_summary.json").write_text(
        json.dumps(summary), encoding="utf-8"
    )
    list_path = workspace / "target_instrument_list.txt"
    list_path.write_text("513390\r\n040046", encoding="utf-8")
    return workspace, list_path


def test_collect_target_results_and_sync_dashboard(tmp_path) -> None:
    workspace, list_path = _fake_workspace(tmp_path)
    assert load_target_list(list_path) == ["513390", "040046"]
    data = collect_target_results(list_path, workspace=workspace)
    assert data["target_count"] == 2
    assert data["completed_count"] == 1
    assert data["failed_count"] == 1
    assert data["status_counts"] == {"INSUFFICIENT_DATA": 1, "NOT_RUN": 1}
    first = data["results"][0]
    assert first["ticker"] == "513390"
    assert first["status"] == "INSUFFICIENT_DATA"
    assert first["signal"] == "INSUFFICIENT_DATA"
    assert first["score"] == 0.0857
    assert first["gates"]["risk_gate"] == "INSUFFICIENT_DATA"
    assert first["critical_issues"] == ["RISK_PORTFOLIO_DATA_MISSING"]
    assert first["latest_price"] == 2.451
    assert first["reports"]["html"] == "trader-expert-agent/reports/etf/513390_full.html"
    assert data["results"][1]["status"] == "NOT_RUN"

    out = tmp_path / "reports"
    out.mkdir()
    base_result = {
        "framework": {"name": "trading-mamf", "version": "1.1.0", "phase": "P1"},
        "run_id": "RUN-TEST",
        "workflow_id": "daily-trading-run",
        "status": "READY_FOR_REVIEW",
        "publication_allowed": True,
        "human_approval_required": True,
        "execution_mode": "recommendation_only",
        "governance": {"execution_mode": "recommendation_only", "broker_execution_enabled": False},
        "risk_gate": {"status": "APPROVED", "veto": False},
        "verification": {"status": "PASS", "verified": True},
        "decision": None,
        "research_report": None,
        "next_round_proposal": None,
        "data_validation": {"status": "PASS"},
        "conditions": [],
        "tasks": [],
        "issues": [],
        "improvement_tasks": [],
        "findings": [],
        "recommendations": [],
        "metrics": {},
        "improvement": None,
        "improvement_center": {},
        "round_info": {"round_id": "RUN-TEST", "round_number": 1},
        "metadata": {},
    }
    (out / "mamf_result.json").write_text(json.dumps(base_result), encoding="utf-8")
    summary = sync_target_instruments_to_reports(
        list_path, workspace=workspace, output_dir=out
    )
    assert summary["target_count"] == 2
    assert Path(summary["dashboard_path"]).is_file()
    result = json.loads(Path(summary["result_path"]).read_text(encoding="utf-8"))
    assert result["target_instruments"]["target_count"] == 2
    html = Path(summary["dashboard_path"]).read_text(encoding="utf-8")
    assert "Target Instruments" in html
    assert "513390" in html
    assert "040046" in html
    assert "INSUFFICIENT_DATA" in html
    assert "RISK_PORTFOLIO_DATA_MISSING" in html
    assert "513390_full.html" in html
    assert "http://" not in html
    assert "https://" not in html


def test_dashboard_renders_targets_without_other_sections(tmp_path) -> None:
    workspace, list_path = _fake_workspace(tmp_path)
    data = collect_target_results(list_path, workspace=workspace)
    html = render_dashboard(
        {
            "framework": {"name": "trading-mamf", "version": "1.1.0", "phase": "P1"},
            "run_id": "TARGET-ROUND",
            "workflow_id": "target-instrument-analysis",
            "status": "CONDITIONAL",
            "publication_allowed": True,
            "human_approval_required": True,
            "execution_mode": "recommendation_only",
            "governance": {"execution_mode": "recommendation_only", "broker_execution_enabled": False},
            "tasks": [],
            "findings": [],
            "candidates": [],
            "target_instruments": data,
            "metadata": {},
        }
    )
    assert "Target Instruments" in html
    assert "513390" in html
    assert "040046" in html
