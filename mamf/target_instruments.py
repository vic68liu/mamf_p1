from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from .dashboard import write_dashboard
from .errors import InputError
from .reporting import write_reports

ROOT = Path(__file__).resolve().parent.parent
TRADER_PROJECT = "trader-expert-agent"
TARGET_SCRIPT = Path("scripts") / "run_target_instruments.py"


def load_target_list(path: str | Path) -> list[str]:
    source = Path(path)
    if not source.is_file():
        raise InputError(f"Target instrument list not found: {source}")
    text = source.read_text(encoding="utf-8-sig").replace("\r", "\n")
    seen: set[str] = set()
    targets: list[str] = []
    for line in text.splitlines():
        ticker = line.strip()
        if not ticker or ticker.startswith("#"):
            continue
        if ticker not in seen:
            seen.add(ticker)
            targets.append(ticker)
    if not targets:
        raise InputError(f"Target instrument list is empty: {source}")
    return targets


def _resolve_workspace(workspace: str | Path | None) -> Path:
    return Path(workspace).resolve() if workspace else ROOT.parent


def _relative_prefix(target: Path, start: Path) -> str:
    try:
        relative = os.path.relpath(target, start).replace("\\", "/").rstrip("/")
    except ValueError:
        return ""
    return (relative + "/") if relative and relative != "." else ""


def _resolve_trader_path(trader_root: Path, value: str | Path) -> Path:
    path = Path(str(value))
    return path if path.is_absolute() else trader_root / path


def run_target_agent_script(
    list_path: str | Path,
    *,
    workspace: str | Path | None = None,
) -> dict[str, Any]:
    workspace_path = _resolve_workspace(workspace)
    trader_root = workspace_path / TRADER_PROJECT
    script = trader_root / TARGET_SCRIPT
    if not script.is_file():
        raise InputError(f"Target instrument runner script not found: {script}")
    list_file = Path(list_path)
    if not list_file.is_absolute():
        list_file = (Path.cwd() / list_file).resolve()
    if not list_file.is_file():
        raise InputError(f"Target instrument list not found: {list_file}")
    completed = subprocess.run(
        [sys.executable, str(script), str(list_file)],
        cwd=str(trader_root),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
    )
    return {
        "exit_code": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "trader_project": str(trader_root),
        "list_path": str(list_file),
    }


def collect_target_results(
    list_path: str | Path,
    *,
    workspace: str | Path | None = None,
    link_prefix: str | None = None,
) -> dict[str, Any]:
    workspace_path = _resolve_workspace(workspace)
    trader_root = workspace_path / TRADER_PROJECT
    targets = load_target_list(list_path)
    summary_path = trader_root / "reports" / "etf" / "target_run_summary.json"
    raw_summary: dict[str, Any] = {}
    if summary_path.is_file():
        try:
            loaded = json.loads(summary_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                raw_summary = loaded
        except (OSError, json.JSONDecodeError):
            raw_summary = {}
    raw_by_ticker: dict[str, dict[str, Any]] = {}
    for item in raw_summary.get("results") or []:
        if isinstance(item, dict) and item.get("ticker"):
            raw_by_ticker[str(item["ticker"])] = item

    if link_prefix is None:
        link_prefix = _relative_prefix(workspace_path, ROOT / "reports")

    results: list[dict[str, Any]] = []
    for ticker in targets:
        raw = raw_by_ticker.get(ticker)
        if not raw:
            results.append(
                {
                    "ticker": ticker,
                    "name": None,
                    "mode": "not_run",
                    "instrument_type": "UNKNOWN",
                    "exit_code": None,
                    "status": "NOT_RUN",
                    "signal": None,
                    "score": None,
                    "gates": {},
                    "critical_issues": [],
                    "error": "No target agent result found for this instrument.",
                    "reports": {},
                }
            )
            continue
        result_json_path = (
            _resolve_trader_path(trader_root, raw["json"])
            if raw.get("json")
            else None
        )
        document: dict[str, Any] = {}
        if result_json_path and result_json_path.is_file():
            try:
                loaded_result = json.loads(result_json_path.read_text(encoding="utf-8"))
                if isinstance(loaded_result, dict):
                    document = loaded_result
            except (OSError, json.JSONDecodeError):
                document = {}
        snapshot_path = None
        if result_json_path is not None:
            candidate = result_json_path.with_name(
                result_json_path.name.replace(".json", "-snapshot.json")
            )
            if candidate.is_file():
                snapshot_path = candidate
        snapshot: dict[str, Any] = {}
        if snapshot_path is not None:
            try:
                loaded_snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
                if isinstance(loaded_snapshot, dict):
                    snapshot = loaded_snapshot
            except (OSError, json.JSONDecodeError):
                snapshot = {}

        decision = document.get("decision") if isinstance(document.get("decision"), dict) else {}
        validation = document.get("validation") if isinstance(document.get("validation"), dict) else {}
        aqa = document.get("aqa") if isinstance(document.get("aqa"), dict) else {}
        data = snapshot.get("data") if isinstance(snapshot.get("data"), dict) else {}
        equities = data.get("equities") if isinstance(data.get("equities"), list) else []
        identity = equities[0] if equities and isinstance(equities[0], dict) else {}
        price_metric = identity.get("price") if isinstance(identity.get("price"), dict) else {}
        latest_price = price_metric.get("value")
        price_date = price_metric.get("observation_date")
        if latest_price is None:
            history = data.get("price_history") if isinstance(data.get("price_history"), dict) else {}
            bars = history.get(ticker) if isinstance(history.get(ticker), list) else []
            if bars and isinstance(bars[-1], dict):
                latest_price = bars[-1].get("close")
                price_date = bars[-1].get("date")
        name = raw.get("name") or identity.get("name") or ticker
        mode = str(raw.get("mode") or "unknown")
        instrument_type = (
            "EXCHANGE_ETF"
            if mode == "exchange_price_provider"
            else "FUND_NAV"
            if mode == "fund_nav_csv"
            else "UNKNOWN"
        )
        status_value = str(
            decision.get("status") or raw.get("status") or ""
        ).strip().upper() or "UNKNOWN"
        signal_value = decision.get("decision") or raw.get("signal")
        score_value = decision.get("score", raw.get("score"))
        gates = {
            "data_gate": decision.get("data_gate"),
            "risk_gate": decision.get("risk_gate"),
            "audit_gate": decision.get("audit_gate"),
            "validation_gate": validation.get("gate"),
            "aqa_status": aqa.get("status"),
        }
        critical_issues = list(decision.get("critical_issues") or [])
        evidence_completeness = decision.get("evidence_completeness")
        html_path = _resolve_trader_path(trader_root, raw["html"]) if raw.get("html") else None
        report_path = _resolve_trader_path(trader_root, raw["report"]) if raw.get("report") else None
        snapshot_rel = (
            str(snapshot_path.relative_to(workspace_path)).replace("\\", "/")
            if snapshot_path and snapshot_path.is_relative_to(workspace_path)
            else None
        )

        def rel(path: Path | None) -> str | None:
            if path is None or not path.is_file():
                return None
            try:
                return str(path.relative_to(workspace_path)).replace("\\", "/")
            except ValueError:
                return str(path).replace("\\", "/")

        results.append(
            {
                "ticker": ticker,
                "name": name,
                "mode": mode,
                "instrument_type": instrument_type,
                "exit_code": raw.get("exit_code"),
                "run_id": raw.get("db_run"),
                "status": status_value,
                "signal": signal_value,
                "score": score_value,
                "gates": gates,
                "evidence_completeness": evidence_completeness,
                "critical_issues": critical_issues,
                "latest_price": latest_price,
                "price_date": price_date,
                "currency": identity.get("currency") or "CNY",
                "identity_status": identity.get("identity_status") or "UNVERIFIED",
                "data_as_of": (snapshot.get("timestamp") if isinstance(snapshot, dict) else None),
                "error": raw.get("error"),
                "reports": {
                    "html": rel(html_path),
                    "markdown": rel(report_path),
                    "json": rel(result_json_path),
                    "snapshot": snapshot_rel,
                },
                "report_links": {
                    "html": (link_prefix + rel(html_path)) if rel(html_path) else None,
                    "markdown": (link_prefix + rel(report_path)) if rel(report_path) else None,
                    "json": (link_prefix + rel(result_json_path)) if rel(result_json_path) else None,
                    "snapshot": (link_prefix + snapshot_rel) if snapshot_rel else None,
                },
            }
        )

    status_counts: dict[str, int] = {}
    for item in results:
        key = str(item.get("status") or "UNKNOWN")
        status_counts[key] = status_counts.get(key, 0) + 1
    completed = sum(1 for item in results if item.get("exit_code") == 0)
    return {
        "source_list": str(Path(list_path)),
        "target_count": len(targets),
        "completed_count": completed,
        "failed_count": len(results) - completed,
        "status_counts": status_counts,
        "generated_from_summary": str(summary_path) if summary_path.is_file() else None,
        "results": results,
    }


def _minimal_target_result(target_data: dict[str, Any]) -> dict[str, Any]:
    status = "CONDITIONAL" if any(item.get("exit_code") == 0 for item in target_data.get("results") or []) else "BLOCKED"
    return {
        "framework": {"name": "trading-mamf", "version": "1.1.0", "phase": "Target-Instrument-Analysis"},
        "run_id": "TARGET-ROUND",
        "workflow_id": "target-instrument-analysis",
        "run_timestamp": None,
        "status": status,
        "publication_allowed": True,
        "human_approval_required": True,
        "human_approval": {
            "required": True,
            "approved": False,
            "approver": None,
            "timestamp": None,
            "note": "No human approval recorded in this run; required before release.",
        },
        "waiting_for_approval": True,
        "next_round_approval_required": True,
        "execution_mode": "recommendation_only",
        "governance": {
            "execution_mode": "recommendation_only",
            "broker_execution_enabled": False,
            "human_approval_required": True,
            "immutable_rules": [],
            "forbidden_operations": [],
        },
        "risk_gate": {"status": "NOT_APPLICABLE", "veto": False, "hard_breach": False},
        "verification": {"status": "PENDING", "verified": False, "human_review_required": False},
        "decision": None,
        "research_report": None,
        "next_round_proposal": None,
        "data_validation": {"status": "CONDITIONAL", "as_of": None},
        "conditions": ["TARGET_INSTRUMENT_ANALYSIS"],
        "tasks": [],
        "issues": [],
        "improvement_tasks": [],
        "findings": [],
        "recommendations": [
            "Target instrument results are direct Trader Expert Agent runs and require human review.",
            "The framework is recommendation-only; no trades were executed.",
        ],
        "metrics": {},
        "improvement": None,
        "improvement_center": {"records": [], "open_items": [], "open_count": 0, "pipeline": {}},
        "round_info": {"round_id": "TARGET-ROUND", "round_number": None},
        "target_instruments": target_data,
        "metadata": {
            "framework": "trading-mamf",
            "framework_version": "1.1.0",
            "phase": "Target-Instrument-Analysis",
            "workflow_id": "target-instrument-analysis",
            "event_log_ref": "events.jsonl",
            "state_ref": "state.json",
            "invariants_valid": True,
            "deterministic": True,
        },
    }


def sync_target_instruments_to_reports(
    list_path: str | Path,
    *,
    workspace: str | Path | None = None,
    output_dir: str | Path = ROOT / "reports",
) -> dict[str, Any]:
    output_path = Path(output_dir)
    if not output_path.is_absolute():
        output_path = (Path.cwd() / output_path).resolve()
    output_path.mkdir(parents=True, exist_ok=True)
    link_prefix = _relative_prefix(_resolve_workspace(workspace), output_path)
    target_data = collect_target_results(
        list_path,
        workspace=workspace,
        link_prefix=link_prefix,
    )
    target_path = output_path / "target_instruments.json"
    target_path.write_text(
        json.dumps(target_data, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    result_path = output_path / "mamf_result.json"
    if result_path.is_file():
        try:
            result = json.loads(result_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            result = _minimal_target_result(target_data)
    else:
        result = _minimal_target_result(target_data)
    if not isinstance(result, dict):
        result = _minimal_target_result(target_data)
    result["target_instruments"] = target_data
    paths = write_reports(result, output_path)
    dashboard_path = write_dashboard(result, output_path / "dashboard.html")
    return {
        "target_instruments_path": str(target_path),
        "result_path": str(paths["json"]),
        "report_path": str(paths["markdown"]),
        "dashboard_path": str(dashboard_path),
        "target_count": target_data["target_count"],
        "completed_count": target_data["completed_count"],
        "status_counts": target_data["status_counts"],
    }
