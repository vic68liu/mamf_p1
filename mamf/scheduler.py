from __future__ import annotations

import copy
import json
import threading
import time
from pathlib import Path
from typing import Any

from .dashboard import write_dashboard
from .errors import InputError
from .local_agents import build_live_round_input
from .loader import load_config, load_input
from .manager import AgentManager
from .observability import record_round_metrics
from .reporting import write_reports

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ROUND_CONFIG_DIR = ROOT / "config" / "round"


class RoundScheduler:
    """Scheduled execution daemon for governed MAMF analysis rounds."""

    def __init__(
        self,
        *,
        input_path: str | Path,
        config_dir: str | Path | None = None,
        state_dir: str | Path = Path(".mamf_state"),
        output_dir: str | Path | None = Path("reports/scheduled"),
        interval_seconds: float = 0.0,
        live: bool = False,
        workspace: str | Path | None = None,
        dashboard: bool = False,
        stop_event: threading.Event | None = None,
    ):
        self.input_path = Path(input_path)
        self.config_dir = Path(config_dir) if config_dir else DEFAULT_ROUND_CONFIG_DIR
        self.state_dir = Path(state_dir)
        self.output_dir = Path(output_dir) if output_dir else None
        self.interval_seconds = max(0.0, float(interval_seconds))
        self.live = live
        self.workspace = Path(workspace) if workspace else ROOT.parent
        self.dashboard = dashboard
        self.stop_event = stop_event or threading.Event()
        self.lock_path = self.state_dir / "scheduler.lock"

    def _template(self) -> dict[str, Any]:
        return load_input(self.input_path)

    def _iteration_input(self, iteration: int) -> dict[str, Any]:
        data = self._template()
        base_run_id = str(data.get("run_id") or f"TR-SCHED-{iteration + 1:03d}")
        if iteration == 0:
            run_id = base_run_id
            idempotency_key = str(data.get("idempotency_key") or base_run_id)
        else:
            run_id = f"{base_run_id}-R{iteration + 1:02d}"
            idempotency_key = run_id
        data["run_id"] = run_id
        data["idempotency_key"] = idempotency_key
        data.pop("improvement_proposal", None)
        return data

    def _acquire_lock(self) -> None:
        self.state_dir.mkdir(parents=True, exist_ok=True)
        if self.lock_path.exists():
            try:
                existing = json.loads(self.lock_path.read_text(encoding="utf-8"))
                pid = existing.get("pid")
                if isinstance(pid, int) and pid != 0:
                    # Best-effort stale-lock detection; the lock is advisory.
                    pass
            except (OSError, json.JSONDecodeError):
                pass
        self.lock_path.write_text(
            json.dumps({"pid": 0, "started_at": time.time(), "live": self.live}),
            encoding="utf-8",
        )

    def _release_lock(self) -> None:
        try:
            if self.lock_path.exists():
                self.lock_path.unlink()
        except OSError:
            pass

    def run_once(self, iteration: int = 0) -> dict[str, Any]:
        config = load_config(self.config_dir)
        run_input = self._iteration_input(iteration)
        artifacts_dir = (
            self.output_dir / run_input["run_id"] if self.output_dir is not None else None
        )
        if self.live:
            run_input = build_live_round_input(
                config,
                run_input,
                workspace=self.workspace,
                artifact_dir=(
                    artifacts_dir / "live_artifacts"
                    if artifacts_dir is not None
                    else self.state_dir / "live_artifacts" / run_input["run_id"]
                ),
                run_timestamp=run_input.get("run_timestamp"),
            )
        manager = AgentManager(config, state_dir=self.state_dir)
        result = manager.run(run_input)
        record_round_metrics(result)
        if artifacts_dir is not None:
            write_reports(result, artifacts_dir)
            if self.dashboard:
                write_dashboard(result, artifacts_dir / "dashboard.html")
        return result

    def run(self, *, max_iterations: int | None = 1) -> list[dict[str, Any]]:
        if max_iterations is not None and max_iterations < 0:
            raise InputError("max_iterations must be >= 0")
        results: list[dict[str, Any]] = []
        self._acquire_lock()
        iteration = 0
        try:
            while not self.stop_event.is_set():
                if max_iterations not in (None, 0) and iteration >= max_iterations:
                    break
                result = self.run_once(iteration)
                results.append(result)
                iteration += 1
                if max_iterations not in (None, 0) and iteration >= max_iterations:
                    break
                if self.stop_event.wait(self.interval_seconds):
                    break
        finally:
            self._release_lock()
        return results
