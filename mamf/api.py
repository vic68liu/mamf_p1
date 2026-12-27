from __future__ import annotations

import copy
import json
import os
import time
from pathlib import Path
from typing import Any

from fastapi import Body, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .comparison import compare_rounds, compute_trends
from .dashboard import render_dashboard, write_dashboard
from .errors import MamfError
from .local_agents import build_live_round_input
from .manager import AgentManager
from .observability import (
    HTTP_REQUEST_DURATION,
    HTTP_REQUESTS_TOTAL,
    instrument_fastapi,
    metrics_payload,
    record_round_metrics,
)
from .registry import Registry
from .reporting import write_reports
from .round_store import RoundStore
from .timeutil import format_timestamp, parse_datetime

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_DIR = ROOT / "config" / "round"
DEFAULT_TEMPLATE_PATH = ROOT / "examples" / "sample_round.json"
DEFAULT_API_KEYS = {
    "dev-viewer-key": "viewer",
    "dev-operator-key": "operator",
    "dev-approver-key": "approver",
    "dev-admin-key": "admin",
}
ROLE_ALLOWED_FOR = {
    "viewer": {"viewer", "operator", "approver", "admin"},
    "operator": {"operator", "admin"},
    "approver": {"approver", "admin"},
    "admin": {"admin"},
}


def _load_api_keys(api_keys: dict[str, str] | None) -> dict[str, str]:
    if api_keys is not None:
        return dict(api_keys)
    raw = os.getenv("MAMF_API_KEYS")
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return {str(key): str(value) for key, value in parsed.items()}
        except json.JSONDecodeError:
            pass
    return dict(DEFAULT_API_KEYS)


def _approval_path(state_dir: Path) -> Path:
    state_dir.mkdir(parents=True, exist_ok=True)
    return state_dir / "approval_records.jsonl"


def _read_approvals(state_dir: Path) -> list[dict[str, Any]]:
    path = _approval_path(state_dir)
    if not path.is_file():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            records.append(item)
    return records


def _append_approval(state_dir: Path, record: dict[str, Any]) -> None:
    path = _approval_path(state_dir)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True, ensure_ascii=True) + "\n")


def _registry_summary(config: dict[str, Any]) -> dict[str, Any]:
    registry = Registry(config)
    return {
        "framework": registry.framework,
        "workflow_id": registry.workflow_id,
        "registry_hash": registry.registry_hash,
        "agents": [
            {
                "id": agent["id"],
                "name": agent["name"],
                "version": agent["version"],
                "prompt_version": agent.get("prompt_version") or agent["version"],
                "role": agent["role"],
                "enabled": agent["enabled"],
                "model_config_ref": agent["model_config_ref"],
                "skills": list(agent.get("skills") or []),
                "dependencies": list(agent.get("dependencies") or []),
                "owner": agent.get("owner"),
            }
            for agent in registry.topological_agents()
        ],
    }


def create_app(
    *,
    config_dir: str | Path | None = None,
    state_dir: str | Path | None = None,
    api_keys: dict[str, str] | None = None,
    template_path: str | Path | None = None,
    workspace: str | Path | None = None,
    frontend_dist: str | Path | None = None,
) -> FastAPI:
    config_path = Path(config_dir or os.getenv("MAMF_CONFIG_DIR") or DEFAULT_CONFIG_DIR)
    state_path = Path(state_dir or os.getenv("MAMF_STATE_DIR") or ".mamf_state")
    keys = _load_api_keys(api_keys)
    app = FastAPI(
        title="Trading-MAMF Agent Management API",
        version=__version__,
        description="Auth-protected API for MAMF rounds, round history, comparisons, approvals, improvements and metrics.",
    )
    app.state.config_dir = config_path
    app.state.state_dir = state_path
    app.state.api_keys = keys
    app.state.template_path = Path(template_path) if template_path else DEFAULT_TEMPLATE_PATH
    app.state.workspace = Path(workspace) if workspace else ROOT.parent
    app.state.round_store = RoundStore(state_path)

    cors_raw = os.getenv(
        "MAMF_CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080,http://127.0.0.1:8080",
    )
    origins = [item.strip() for item in cors_raw.split(",") if item.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def prometheus_middleware(request: Request, call_next: Any) -> Any:
        started = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - started
        route = request.scope.get("route")
        path_label = getattr(route, "path", request.url.path)
        if HTTP_REQUESTS_TOTAL is not None:
            HTTP_REQUESTS_TOTAL.labels(
                method=request.method,
                path=path_label,
                status=str(response.status_code),
            ).inc()
        if HTTP_REQUEST_DURATION is not None:
            HTTP_REQUEST_DURATION.labels(
                method=request.method,
                path=path_label,
            ).observe(elapsed)
        return response

    def resolve_role(
        x_api_key: str | None,
        authorization: str | None,
    ) -> str:
        key = (x_api_key or "").strip()
        if not key and authorization and authorization.lower().startswith("bearer "):
            key = authorization[7:].strip()
        if key not in keys:
            raise HTTPException(
                status_code=401,
                detail="Invalid or missing API key. Provide X-API-Key or Authorization: Bearer <key>.",
            )
        return keys[key]

    def require_role(minimum_role: str):
        allowed_roles = ROLE_ALLOWED_FOR[minimum_role]

        def dependency(
            x_api_key: str | None = Header(default=None, alias="X-API-Key"),
            authorization: str | None = Header(default=None),
        ) -> str:
            role = resolve_role(x_api_key, authorization)
            if role not in allowed_roles:
                raise HTTPException(
                    status_code=403,
                    detail=f"Role '{role}' cannot perform this operation; requires '{minimum_role}' or authorized role.",
                )
            return role

        return dependency

    viewer = require_role("viewer")
    operator = require_role("operator")
    approver = require_role("approver")
    admin = require_role("admin")

    def load_config() -> dict[str, Any]:
        from .loader import load_config as loader_load_config

        return loader_load_config(config_path)

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "UP",
            "service": "trading-mamf-api",
            "version": __version__,
            "workflow_config": str(config_path),
        }

    @app.get("/metrics")
    def metrics() -> Response:
        payload, content_type = metrics_payload()
        return Response(content=payload, media_type=content_type)

    @app.get("/api/registry")
    def api_registry(_: str = Depends(viewer)) -> dict[str, Any]:
        return _registry_summary(load_config())

    @app.get("/api/agents")
    def api_agents(_: str = Depends(viewer)) -> dict[str, Any]:
        return _registry_summary(load_config())

    @app.get("/api/rounds")
    def api_rounds(_: str = Depends(viewer)) -> dict[str, Any]:
        rounds = app.state.round_store.list_rounds()
        return {"rounds": rounds, "count": len(rounds)}

    @app.post("/api/rounds")
    @app.post("/api/rounds/start")
    def api_start_round(
        payload: dict[str, Any] | None = Body(default=None),
        _: str = Depends(operator),
    ) -> dict[str, Any]:
        payload = payload or {}
        config = load_config()
        run_input = payload.get("run_input")
        if run_input is None:
            template_file = app.state.template_path
            if not template_file.is_file():
                raise HTTPException(status_code=500, detail=f"Default round template missing: {template_file}")
            run_input = json.loads(template_file.read_text(encoding="utf-8"))
        if not isinstance(run_input, dict):
            raise HTTPException(status_code=400, detail="run_input must be a JSON object")
        live = bool(payload.get("live", False))
        run_timestamp = payload.get("run_timestamp")
        artifacts_dir = state_path / "api_outputs"
        try:
            if live:
                run_input = build_live_round_input(
                    config,
                    copy.deepcopy(run_input),
                    workspace=payload.get("workspace") or app.state.workspace,
                    artifact_dir=artifacts_dir / "live_artifacts",
                    run_timestamp=run_timestamp,
                )
            manager = AgentManager(config, state_dir=state_path)
            result = manager.run(run_input, run_timestamp=run_timestamp)
            paths = write_reports(result, artifacts_dir / result["run_id"])
            dashboard_path = write_dashboard(
                result, artifacts_dir / result["run_id"] / "dashboard.html"
            )
            record_round_metrics(result)
            postgres_sync = _sync_round_to_postgres(app.state.round_store, result["run_id"])
        except HTTPException:
            raise
        except MamfError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except OSError as exc:
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        return {
            "result": result,
            "artifacts": {
                "result": str(paths["json"]),
                "report": str(paths["markdown"]),
                "dashboard": str(dashboard_path),
                "postgres": postgres_sync,
            },
        }

    @app.get("/api/rounds/compare")
    def api_compare(
        base: str = Query(...),
        target: str = Query(...),
        _: str = Depends(viewer),
    ) -> dict[str, Any]:
        store: RoundStore = app.state.round_store
        try:
            return compare_rounds(store.load_round(base), store.load_round(target))
        except MamfError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/rounds/trends")
    def api_trends(_: str = Depends(viewer)) -> dict[str, Any]:
        store: RoundStore = app.state.round_store
        snapshots = [
            store.load_round(str(entry["round_id"])) for entry in store.list_rounds()
        ]
        return compute_trends(snapshots)

    @app.get("/api/rounds/{round_id}")
    def api_round_detail(round_id: str, _: str = Depends(viewer)) -> dict[str, Any]:
        try:
            return app.state.round_store.load_round(round_id)
        except MamfError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/rounds/{round_id}/result")
    def api_round_result(round_id: str, _: str = Depends(viewer)) -> dict[str, Any]:
        try:
            return app.state.round_store.reconstruct_round(round_id)
        except MamfError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/api/rounds/{round_id}/dashboard", response_class=HTMLResponse)
    def api_round_dashboard(round_id: str, _: str = Depends(viewer)) -> HTMLResponse:
        try:
            result = app.state.round_store.reconstruct_round(round_id)
        except MamfError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return HTMLResponse(render_dashboard(result))

    @app.post("/api/rounds/{round_id}/approve")
    def api_approve_round(
        round_id: str,
        payload: dict[str, Any] = Body(...),
        role: str = Depends(approver),
    ) -> dict[str, Any]:
        return _create_approval(
            state_path,
            round_id=round_id,
            payload=payload,
            role=role,
            store=app.state.round_store,
        )

    @app.get("/api/approvals")
    def api_approvals(_: str = Depends(viewer)) -> dict[str, Any]:
        records = _read_approvals(state_path)
        return {"approvals": records, "count": len(records)}

    @app.post("/api/approvals")
    def api_create_approval(
        payload: dict[str, Any] = Body(...),
        role: str = Depends(approver),
    ) -> dict[str, Any]:
        return _create_approval(
            state_path,
            round_id=payload.get("round_id"),
            payload=payload,
            role=role,
            store=app.state.round_store,
        )

    @app.get("/api/improvements")
    def api_improvements(_: str = Depends(viewer)) -> dict[str, Any]:
        store: RoundStore = app.state.round_store
        issues: list[dict[str, Any]] = []
        improvement_tasks: list[dict[str, Any]] = []
        improvement_records: list[dict[str, Any]] = []
        seen_records: set[str] = set()
        for entry in store.list_rounds():
            snapshot = store.load_latest_snapshot(str(entry["round_id"]))
            if snapshot is None:
                continue
            result = snapshot.get("result") or {}
            for issue in result.get("issues") or []:
                if isinstance(issue, dict):
                    issues.append(issue)
            for task in result.get("improvement_tasks") or []:
                if isinstance(task, dict):
                    improvement_tasks.append(task)
            for record in (result.get("improvement_center") or {}).get("records") or []:
                if isinstance(record, dict):
                    proposal_id = str(record.get("proposal_id") or "")
                    if proposal_id not in seen_records:
                        seen_records.add(proposal_id)
                        improvement_records.append(record)
        return {
            "issues": issues,
            "improvement_tasks": improvement_tasks,
            "improvement_records": improvement_records,
        }

    @app.get("/api/overview")
    def api_overview(_: str = Depends(viewer)) -> dict[str, Any]:
        store: RoundStore = app.state.round_store
        rounds = store.list_rounds()
        latest_snapshot = None
        if rounds:
            latest_snapshot = store.load_latest_snapshot(str(rounds[-1]["round_id"]))
        config = load_config()
        return {
            "service": "trading-mamf-api",
            "version": __version__,
            "registry": _registry_summary(config),
            "rounds": rounds,
            "latest": latest_snapshot,
            "approvals": _read_approvals(state_path),
        }

    instrument_fastapi(app)

    dist_path = Path(frontend_dist) if frontend_dist else ROOT / "frontend" / "dist"
    if dist_path.is_dir():
        app.mount("/", StaticFiles(directory=str(dist_path), html=True), name="frontend")

    return app


def _sync_round_to_postgres(store: RoundStore, round_id: str) -> dict[str, Any]:
    dsn = os.getenv("MAMF_POSTGRES_DSN")
    if not dsn:
        return {"enabled": False, "synced": False}
    try:
        from .postgres_store import PostgresRoundStore

        snapshot = store.load_round(round_id)
        pg = PostgresRoundStore(dsn)
        try:
            pg.ensure_schema()
            pg.save_snapshot(snapshot)
        finally:
            pg.close()
        return {"enabled": True, "synced": True, "round_id": round_id}
    except Exception as exc:  # pragma: no cover - deployment-specific
        return {"enabled": True, "synced": False, "error": str(exc)}


def _create_approval(
    state_path: Path,
    *,
    round_id: Any,
    payload: dict[str, Any],
    role: str,
    store: RoundStore,
) -> dict[str, Any]:
    approved = payload.get("approved")
    if not isinstance(approved, bool):
        raise HTTPException(status_code=400, detail="approved must be a boolean")
    approver = payload.get("approver")
    if not isinstance(approver, str) or not approver.strip():
        raise HTTPException(status_code=400, detail="approver must be a non-empty string")
    subject_round = round_id or payload.get("subject_id")
    if subject_round:
        try:
            store.load_round(str(subject_round))
        except MamfError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
    timestamp = payload.get("timestamp")
    if timestamp:
        try:
            timestamp = format_timestamp(parse_datetime(timestamp))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="timestamp must be ISO-8601") from exc
    record = {
        "approval_id": payload.get("approval_id")
        or f"API-APPROVAL-{subject_round or 'GENERAL'}-{len(_read_approvals(state_path)) + 1:02d}",
        "round_id": subject_round,
        "approval_type": payload.get("approval_type") or "round_release_or_action",
        "subject_id": payload.get("subject_id") or subject_round,
        "approver": approver.strip(),
        "role": "human",
        "approved": approved,
        "status": "APPROVED" if approved else "REJECTED",
        "timestamp": timestamp,
        "note": payload.get("note"),
        "recorded_by_role": role,
    }
    _append_approval(state_path, record)
    return record


app = create_app()


def main() -> None:  # pragma: no cover - runtime entrypoint
    import uvicorn

    uvicorn.run(
        "mamf.api:app",
        host=os.getenv("MAMF_API_HOST", "127.0.0.1"),
        port=int(os.getenv("MAMF_API_PORT", "8000")),
    )


if __name__ == "__main__":  # pragma: no cover
    main()
