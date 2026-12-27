from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .audit import audit_event_log, audit_result_invariants
from .comparison import benchmark_versions, compare_rounds, compute_trends
from .dashboard import write_dashboard
from .errors import MamfError
from .hierarchy import DEFAULT_HIERARCHY_CONFIG, HierarchicalCoordinator
from .git_governance import (
    audit_repository,
    generate_release_notes,
    load_release_manifest,
    validate_release_manifest,
)
from .improvement import evaluate_proposal
from .loader import load_config, load_input
from .manager import AgentManager
from .registry import Registry
from .reporting import write_reports
from .round_store import RoundStore
from .scheduler import RoundScheduler
from .target_instruments import (
    run_target_agent_script,
    sync_target_instruments_to_reports,
)

DEFAULT_ROUND_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config" / "round"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mamf",
        description="Trading Multi-Agent Management Framework (MAMF) — deterministic orchestration, observability, evaluation and governance engine (P1)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"mamf {__version__} (trading-mamf, phase P1)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Execute a governed multi-agent workflow run")
    run_parser.add_argument("input", type=Path, help="Path to the run input JSON")
    run_parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("reports"),
        help="Directory for mamf_result.json, mamf_report.md and task artifacts",
    )
    run_parser.add_argument(
        "--config-dir",
        type=Path,
        default=None,
        help="Directory containing agents.yaml and policies.yaml",
    )
    run_parser.add_argument(
        "--state-dir",
        type=Path,
        default=Path(".mamf_state"),
        help="Directory for events.jsonl and state.json (event log and idempotency store)",
    )
    run_parser.add_argument(
        "--run-timestamp",
        default=None,
        help="ISO-8601 reference timestamp when not provided by the input",
    )
    run_parser.add_argument(
        "--dashboard",
        action="store_true",
        help="Also write dashboard.html into the output directory",
    )
    run_parser.add_argument(
        "--gate-exit-code",
        action="store_true",
        help="Exit with code 1 when the run status is BLOCKED, VETOED or INCOMPLETE",
    )
    run_parser.add_argument("--quiet", action="store_true", help="Suppress the summary line")

    round_parser = subparsers.add_parser(
        "round",
        aliases=["start-round"],
        help="Start a Trading-MAMF V1.1 trading analysis round with the Management Agent entry point",
    )
    round_parser.add_argument("input", type=Path, help="Path to the round input JSON")
    round_parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("reports/rounds"),
        help="Directory for round reports, result JSON and artifacts",
    )
    round_parser.add_argument(
        "--config-dir",
        type=Path,
        default=DEFAULT_ROUND_CONFIG_DIR,
        help="Round registry/policy config directory (default config/round)",
    )
    round_parser.add_argument(
        "--state-dir",
        type=Path,
        default=Path(".mamf_state"),
        help="State directory for event log, idempotency store and immutable round history",
    )
    round_parser.add_argument("--run-timestamp", default=None)
    round_parser.add_argument("--dashboard", action="store_true")
    round_parser.add_argument(
        "--live",
        action="store_true",
        help="Invoke the four real local Agent projects sequentially and feed their reports into MAMF",
    )
    round_parser.add_argument(
        "--workspace",
        type=Path,
        default=None,
        help="Workspace containing the sibling Agent projects (default: parent of mamf_p1)",
    )
    round_parser.add_argument("--gate-exit-code", action="store_true")
    round_parser.add_argument("--quiet", action="store_true")

    history_parser = subparsers.add_parser(
        "history",
        aliases=["rounds"],
        help="Inspect immutable round history, compare rounds, trends, benchmark versions and backup/restore",
    )
    history_sub = history_parser.add_subparsers(dest="history_command", required=True)

    history_list = history_sub.add_parser("list", help="List historical rounds")
    history_list.add_argument("--state-dir", type=Path, default=Path(".mamf_state"))

    history_show = history_sub.add_parser("show", help="Show a round snapshot or reconstructed result")
    history_show.add_argument("round_id")
    history_show.add_argument("--state-dir", type=Path, default=Path(".mamf_state"))
    history_show.add_argument(
        "--reconstruct",
        action="store_true",
        help="Reconstruct the completed round result from its saved snapshot",
    )

    history_compare = history_sub.add_parser("compare", help="Compare two historical rounds")
    history_compare.add_argument("base_round_id")
    history_compare.add_argument("target_round_id")
    history_compare.add_argument("--state-dir", type=Path, default=Path(".mamf_state"))

    history_trends = history_sub.add_parser("trends", help="Agent performance trends across rounds")
    history_trends.add_argument("--state-dir", type=Path, default=Path(".mamf_state"))

    history_benchmark = history_sub.add_parser(
        "benchmark", help="Benchmark a candidate Agent version against a historical baseline round"
    )
    history_benchmark.add_argument("base_round_id")
    history_benchmark.add_argument("candidate_round_id")
    history_benchmark.add_argument("--state-dir", type=Path, default=Path(".mamf_state"))

    history_export = history_sub.add_parser("export", help="Export portable JSONL history records")
    history_export.add_argument("--out", type=Path, required=True)
    history_export.add_argument("--state-dir", type=Path, default=Path(".mamf_state"))

    history_import = history_sub.add_parser("import", help="Import portable JSONL history records")
    history_import.add_argument("file", type=Path)
    history_import.add_argument("--state-dir", type=Path, default=Path(".mamf_state"))

    history_backup = history_sub.add_parser("backup", help="Backup round history into a zip archive")
    history_backup.add_argument("--out", type=Path, required=True)
    history_backup.add_argument("--state-dir", type=Path, default=Path(".mamf_state"))

    history_restore = history_sub.add_parser("restore", help="Restore round history from a zip archive")
    history_restore.add_argument("archive", type=Path)
    history_restore.add_argument("--state-dir", type=Path, default=Path(".mamf_state"))

    history_sync = history_sub.add_parser(
        "sync-postgres", help="Sync all local round snapshots into PostgreSQL"
    )
    history_sync.add_argument("--dsn", required=True, help="PostgreSQL connection DSN")
    history_sync.add_argument("--state-dir", type=Path, default=Path(".mamf_state"))

    serve_parser = subparsers.add_parser("serve", help="Run the authenticated FastAPI backend")
    serve_parser.add_argument("--host", default=os.getenv("MAMF_API_HOST", "127.0.0.1"))
    serve_parser.add_argument("--port", type=int, default=int(os.getenv("MAMF_API_PORT", "8000")))
    serve_parser.add_argument("--config-dir", type=Path, default=DEFAULT_ROUND_CONFIG_DIR)
    serve_parser.add_argument("--state-dir", type=Path, default=Path(".mamf_state"))

    schedule_parser = subparsers.add_parser(
        "schedule", help="Run scheduled MAMF rounds (bounded iterations or daemon loop)"
    )
    schedule_parser.add_argument("input", type=Path, help="Round input template JSON")
    schedule_parser.add_argument("--config-dir", type=Path, default=DEFAULT_ROUND_CONFIG_DIR)
    schedule_parser.add_argument("--state-dir", type=Path, default=Path(".mamf_state"))
    schedule_parser.add_argument("--output-dir", type=Path, default=Path("reports/scheduled"))
    schedule_parser.add_argument("--iterations", type=int, default=1, help="0 means run until stopped")
    schedule_parser.add_argument("--interval", type=float, default=0.0, help="Seconds between rounds")
    schedule_parser.add_argument("--live", action="store_true")
    schedule_parser.add_argument("--workspace", type=Path, default=None)
    schedule_parser.add_argument("--dashboard", action="store_true")
    schedule_parser.add_argument("--quiet", action="store_true")

    hierarchy_parser = subparsers.add_parser(
        "hierarchy", help="Run and inspect the hierarchical multi-manager deployment"
    )
    hierarchy_sub = hierarchy_parser.add_subparsers(dest="hierarchy_command", required=True)
    hierarchy_list = hierarchy_sub.add_parser("list", help="List domain managers")
    hierarchy_list.add_argument("--config", type=Path, default=DEFAULT_HIERARCHY_CONFIG)
    hierarchy_run = hierarchy_sub.add_parser("run", help="Run one domain manager")
    hierarchy_run.add_argument("manager_id")
    hierarchy_run.add_argument("input", type=Path)
    hierarchy_run.add_argument("--config", type=Path, default=DEFAULT_HIERARCHY_CONFIG)
    hierarchy_run.add_argument("--live", action="store_true")
    hierarchy_run.add_argument("--workspace", type=Path, default=None)
    hierarchy_run.add_argument("--run-timestamp", default=None)
    hierarchy_pipeline = hierarchy_sub.add_parser(
        "pipeline", help="Run multiple domain managers sequentially with central governance"
    )
    hierarchy_pipeline.add_argument("pipeline", type=Path, help="Pipeline JSON: list of steps")
    hierarchy_pipeline.add_argument("--config", type=Path, default=DEFAULT_HIERARCHY_CONFIG)
    hierarchy_pipeline.add_argument("--live-workspace", type=Path, default=None)
    hierarchy_history = hierarchy_sub.add_parser("history", help="Show central hierarchy history")
    hierarchy_history.add_argument("--config", type=Path, default=DEFAULT_HIERARCHY_CONFIG)

    git_audit_parser = subparsers.add_parser(
        "git-audit",
        help="Audit Git tracking, Agent definitions, versions, schemas and release manifest governance",
    )
    git_audit_parser.add_argument(
        "--repo",
        type=Path,
        default=None,
        help="Repository root (default: mamf_p1 project root)",
    )
    git_audit_parser.add_argument("--manifest", type=Path, default=None)
    git_audit_parser.add_argument(
        "--gate-exit-code",
        action="store_true",
        help="Exit with code 1 when governance audit fails",
    )

    targets_parser = subparsers.add_parser(
        "targets",
        help="Run the Trader Expert Agent for a target instrument list and attach results to the dashboard",
    )
    targets_sub = targets_parser.add_subparsers(dest="targets_command", required=True)
    for command_name, help_text in (
        ("run", "Execute the target Agent for the list and sync results to reports/dashboard"),
        ("sync", "Collect existing target Agent results and sync them to reports/dashboard"),
    ):
        target_parser = targets_sub.add_parser(command_name, help=help_text)
        target_parser.add_argument(
            "--list",
            type=Path,
            default=None,
            help="Target instrument list file (default: <workspace>/target_instrument_list.txt)",
        )
        target_parser.add_argument("--workspace", type=Path, default=None)
        target_parser.add_argument(
            "--output-dir",
            type=Path,
            default=Path("reports"),
            help="Reports directory whose dashboard/result will be updated",
        )

    release_parser = subparsers.add_parser(
        "release", help="Release manifest validation and release notes"
    )
    release_sub = release_parser.add_subparsers(dest="release_command", required=True)
    release_check = release_sub.add_parser(
        "check", help="Validate release manifest against daily and round registries"
    )
    release_check.add_argument("--manifest", type=Path, default=None)
    release_check.add_argument("--gate-exit-code", action="store_true")
    release_notes = release_sub.add_parser(
        "notes", help="Generate release notes from the manifest and Git history"
    )
    release_notes.add_argument("--manifest", type=Path, default=None)
    release_notes.add_argument("--out", type=Path, default=None)

    dashboard_parser = subparsers.add_parser(
        "dashboard", help="Render a static HTML operations dashboard from a mamf_result.json"
    )
    dashboard_parser.add_argument("--result", type=Path, required=True, help="Path to mamf_result.json")
    dashboard_parser.add_argument(
        "--out",
        type=Path,
        default=Path("reports/dashboard.html"),
        help="Output HTML path",
    )
    dashboard_parser.add_argument("--quiet", action="store_true", help="Suppress the summary line")

    improve_parser = subparsers.add_parser(
        "improve", help="Evaluate a controlled improvement proposal"
    )
    improve_parser.add_argument("input", type=Path, help="Path to the improvement proposal JSON")
    improve_parser.add_argument("--config-dir", type=Path, default=None)
    improve_parser.add_argument("--timestamp", default=None, help="ISO-8601 evaluation timestamp")
    improve_parser.add_argument("--output", type=Path, default=None, help="Write outcome JSON to this path")
    improve_parser.add_argument(
        "--gate-exit-code",
        action="store_true",
        help="Exit with code 1 when the proposal is blocked or rejected",
    )
    improve_parser.add_argument("--quiet", action="store_true", help="Suppress the summary line")

    audit_parser = subparsers.add_parser("audit", help="Verify the audit event log hash chain")
    audit_parser.add_argument(
        "--events",
        type=Path,
        default=None,
        help="Path to events.jsonl (defaults to <state-dir>/events.jsonl)",
    )
    audit_parser.add_argument(
        "--state-dir",
        type=Path,
        default=Path(".mamf_state"),
        help="State directory when --events is not provided",
    )
    audit_parser.add_argument("--result", type=Path, default=None, help="Optional mamf_result.json for invariant audit")
    audit_parser.add_argument(
        "--gate-exit-code",
        action="store_true",
        help="Exit with code 1 when the audit fails",
    )

    registry_parser = subparsers.add_parser(
        "registry", help="Validate the registry and print a summary"
    )
    registry_parser.add_argument("--config-dir", type=Path, default=None)
    return parser


def _run_command(args: argparse.Namespace) -> int:
    config = load_config(args.config_dir)
    run_input = load_input(args.input)
    if getattr(args, "live", False):
        from .local_agents import build_live_round_input

        run_input = build_live_round_input(
            config,
            run_input,
            workspace=getattr(args, "workspace", None),
            artifact_dir=args.output_dir / "live_artifacts",
            run_timestamp=args.run_timestamp,
        )
    manager = AgentManager(config, state_dir=args.state_dir)
    result = manager.run(run_input, run_timestamp=args.run_timestamp)
    paths = write_reports(result, args.output_dir)
    dashboard_path = None
    if args.dashboard:
        dashboard_path = write_dashboard(result, args.output_dir / "dashboard.html")
    if not args.quiet:
        print(
            f"{result['status']} publication_allowed={str(result['publication_allowed']).lower()} "
            f"findings={len(result['findings'])} result={paths['json']} report={paths['markdown']}"
            + (f" dashboard={dashboard_path}" if dashboard_path else "")
        )
    if args.gate_exit_code and result["status"] in {"BLOCKED", "VETOED", "INCOMPLETE"}:
        return 1
    return 0


def _dashboard_command(args: argparse.Namespace) -> int:
    result = load_input(args.result)
    path = write_dashboard(result, args.out)
    if not args.quiet:
        print(f"dashboard={path}")
    return 0


def _improve_command(args: argparse.Namespace) -> int:
    config = load_config(args.config_dir)
    proposal = load_input(args.input)
    outcome = evaluate_proposal(proposal, config, timestamp=args.timestamp)
    payload = json.dumps(outcome, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
        if not args.quiet:
            print(
                f"improvement {outcome['status']} deployed={str(outcome['deployed']).lower()} "
                f"proposal={outcome['proposal_id']} output={args.output}"
            )
    elif not args.quiet:
        print(payload.rstrip())
    if args.gate_exit_code and (
        outcome.get("governance_violation")
        or outcome.get("status") in {"BLOCKED", "REJECTED"}
    ):
        return 1
    return 0


def _audit_command(args: argparse.Namespace) -> int:
    events_path = args.events if args.events is not None else args.state_dir / "events.jsonl"
    report = audit_event_log(events_path)
    payload: dict[str, object] = {"event_log": report}
    valid = bool(report.get("valid"))
    if args.result is not None:
        result = load_input(args.result)
        invariants = audit_result_invariants(result)
        payload["result_invariants"] = invariants
        valid = valid and bool(invariants.get("valid"))
    payload["valid"] = valid
    print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    if args.gate_exit_code and not valid:
        return 1
    return 0


def _print_json(payload: object) -> None:
    print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))


def _history_command(args: argparse.Namespace) -> int:
    store = RoundStore(args.state_dir)
    command = args.history_command
    if command == "list":
        rounds = store.list_rounds()
        _print_json({"rounds": rounds, "count": len(rounds)})
        return 0
    if command == "show":
        if args.reconstruct:
            _print_json(store.reconstruct_round(args.round_id))
        else:
            _print_json(store.load_round(args.round_id))
        return 0
    if command == "compare":
        _print_json(
            compare_rounds(
                store.load_round(args.base_round_id),
                store.load_round(args.target_round_id),
            )
        )
        return 0
    if command == "trends":
        snapshots = [
            store.load_round(str(entry["round_id"])) for entry in store.list_rounds()
        ]
        _print_json(compute_trends(snapshots))
        return 0
    if command == "benchmark":
        _print_json(
            benchmark_versions(
                store.load_round(args.base_round_id),
                store.load_round(args.candidate_round_id),
            )
        )
        return 0
    if command == "export":
        _print_json(store.export_jsonl(args.out))
        return 0
    if command == "import":
        _print_json(store.import_jsonl(args.file))
        return 0
    if command == "backup":
        _print_json(store.backup_zip(args.out))
        return 0
    if command == "restore":
        _print_json(RoundStore.restore_zip(args.archive, args.state_dir))
        return 0
    if command == "sync-postgres":
        from .postgres_store import PostgresRoundStore

        pg = PostgresRoundStore(args.dsn)
        try:
            pg.ensure_schema()
            synced = 0
            for entry in store.list_rounds():
                snapshot = store.load_latest_snapshot(str(entry["round_id"]))
                if snapshot is None:
                    continue
                pg.save_snapshot(snapshot)
                synced += 1
        except MamfError:
            raise
        except Exception as exc:
            raise MamfError(f"PostgreSQL sync failed: {exc}") from exc
        finally:
            pg.close()
        _print_json({"rounds_synced": synced})
        return 0
    return 2


def _serve_command(args: argparse.Namespace) -> int:
    os.environ["MAMF_CONFIG_DIR"] = str(args.config_dir)
    os.environ["MAMF_STATE_DIR"] = str(args.state_dir)
    import uvicorn

    uvicorn.run("mamf.api:app", host=args.host, port=args.port)
    return 0


def _schedule_command(args: argparse.Namespace) -> int:
    scheduler = RoundScheduler(
        input_path=args.input,
        config_dir=args.config_dir,
        state_dir=args.state_dir,
        output_dir=args.output_dir,
        interval_seconds=args.interval,
        live=args.live,
        workspace=args.workspace,
        dashboard=args.dashboard,
    )
    results = scheduler.run(max_iterations=args.iterations)
    if not args.quiet:
        for result in results:
            print(
                f"{result.get('run_id')} {result.get('status')} "
                f"publication_allowed={str(result.get('publication_allowed')).lower()}"
            )
    return 1 if any(result.get("status") in {"BLOCKED", "VETOED", "INCOMPLETE"} for result in results) else 0


def _hierarchy_command(args: argparse.Namespace) -> int:
    coordinator = HierarchicalCoordinator(config_path=args.config)
    command = args.hierarchy_command
    if command == "list":
        _print_json({"managers": coordinator.list_managers()})
        return 0
    if command == "history":
        records = coordinator.history()
        _print_json({"history": records, "count": len(records)})
        return 0
    if command == "run":
        result = coordinator.run_manager(
            args.manager_id,
            load_input(args.input),
            run_timestamp=args.run_timestamp,
            live=args.live,
            live_workspace=args.workspace,
        )
        _print_json(result)
        return 0
    if command == "pipeline":
        raw = json.loads(args.pipeline.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and isinstance(raw.get("pipeline"), list):
            steps = raw["pipeline"]
        elif isinstance(raw, list):
            steps = raw
        else:
            raise MamfError("Pipeline file must be a JSON list or {pipeline: [...]}")
        resolved_steps: list[dict[str, object]] = []
        for step in steps:
            if not isinstance(step, dict):
                raise MamfError("Each pipeline step must be an object")
            item = dict(step)
            if "input_path" in item and "run_input" not in item:
                item["run_input"] = load_input(Path(str(item["input_path"])))
            resolved_steps.append(item)
        result = coordinator.run_pipeline(
            resolved_steps, live_workspace=args.live_workspace
        )
        _print_json(result)
        return 0
    return 2


def _git_audit_command(args: argparse.Namespace) -> int:
    repo_root = Path(args.repo) if args.repo else Path(__file__).resolve().parent.parent
    report = audit_repository(repo_root, manifest_path=args.manifest)
    _print_json(report)
    if args.gate_exit_code and not report["governance"]["passed"]:
        return 1
    return 0


def _targets_command(args: argparse.Namespace) -> int:
    workspace = (
        args.workspace.resolve()
        if args.workspace is not None
        else Path(__file__).resolve().parent.parent.parent
    )
    list_path = args.list if args.list is not None else workspace / "target_instrument_list.txt"
    execution = None
    if args.targets_command == "run":
        execution = run_target_agent_script(list_path, workspace=workspace)
        if execution.get("exit_code") != 0:
            raise MamfError(
                f"Target Agent execution failed (exit {execution.get('exit_code')}): "
                f"{(execution.get('stderr') or execution.get('stdout') or '')[-1000:]}"
            )
    summary = sync_target_instruments_to_reports(
        list_path,
        workspace=workspace,
        output_dir=args.output_dir,
    )
    if execution is not None:
        summary["execution"] = {
            "exit_code": execution.get("exit_code"),
            "trader_project": execution.get("trader_project"),
        }
    _print_json(summary)
    return 0


def _release_command(args: argparse.Namespace) -> int:
    root = Path(__file__).resolve().parent.parent
    if args.release_command == "check":
        manifest = load_release_manifest(args.manifest)
        loaded = []
        for config_dir in (root / "config", root / "config" / "round"):
            if (config_dir / "agents.yaml").is_file():
                loaded.append(load_config(config_dir))
        result = validate_release_manifest(manifest, configs=loaded)
        _print_json(result)
        if args.gate_exit_code and not result["valid"]:
            return 1
        return 0
    if args.release_command == "notes":
        notes = generate_release_notes(repo_root=root, manifest_path=args.manifest)
        if args.out is not None:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(notes, encoding="utf-8")
            _print_json({"path": str(args.out)})
        else:
            print(notes.rstrip())
        return 0
    return 2


def _registry_command(args: argparse.Namespace) -> int:
    config = load_config(args.config_dir)
    registry = Registry(config)
    payload = {
        "framework": registry.framework,
        "workflow_id": registry.workflow_id,
        "registry_hash": registry.registry_hash,
        "agents": [
            {
                "id": agent["id"],
                "version": agent["version"],
                "role": agent["role"],
                "enabled": agent["enabled"],
                "dependencies": agent["dependencies"],
            }
            for agent in registry.topological_agents()
        ],
    }
    print(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command in {"run", "round", "start-round"}:
            return _run_command(args)
        if args.command in {"history", "rounds"}:
            return _history_command(args)
        if args.command == "dashboard":
            return _dashboard_command(args)
        if args.command == "serve":
            return _serve_command(args)
        if args.command == "schedule":
            return _schedule_command(args)
        if args.command == "hierarchy":
            return _hierarchy_command(args)
        if args.command == "git-audit":
            return _git_audit_command(args)
        if args.command == "release":
            return _release_command(args)
        if args.command == "targets":
            return _targets_command(args)
        if args.command == "improve":
            return _improve_command(args)
        if args.command == "audit":
            return _audit_command(args)
        if args.command == "registry":
            return _registry_command(args)
    except MamfError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    parser.print_help()
    return 2
