from __future__ import annotations

import os
from typing import Any

try:  # pragma: no cover - optional in minimal environments
    from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
except ImportError:  # pragma: no cover
    CONTENT_TYPE_LATEST = "text/plain; version=0.0.4; charset=utf-8"
    Counter = Gauge = Histogram = None  # type: ignore

    def generate_latest(registry: Any = None) -> bytes:  # type: ignore
        return b""

HTTP_REQUESTS_TOTAL = (
    Counter(
        "mamf_http_requests_total",
        "Total HTTP requests processed by the MAMF API",
        ["method", "path", "status"],
    )
    if Counter
    else None
)
HTTP_REQUEST_DURATION = (
    Histogram(
        "mamf_http_request_duration_seconds",
        "HTTP request duration in seconds",
        ["method", "path"],
    )
    if Histogram
    else None
)
ROUND_RUNS_TOTAL = (
    Counter(
        "mamf_round_runs_total",
        "Completed MAMF rounds by status",
        ["status", "workflow_id"],
    )
    if Counter
    else None
)
AGENT_EXECUTIONS_TOTAL = (
    Counter(
        "mamf_agent_executions_total",
        "Agent task executions by Agent and final status",
        ["agent_id", "status"],
    )
    if Counter
    else None
)
AGENT_QUALITY_SCORE = (
    Gauge(
        "mamf_agent_quality_score",
        "Latest evaluation quality score per Agent",
        ["agent_id"],
    )
    if Gauge
    else None
)
ROUND_ACCEPTANCE_RATE = Gauge(
    "mamf_round_acceptance_rate",
    "Latest round Agent acceptance rate",
) if Gauge else None
ROUND_PUBLICATION_ALLOWED = Gauge(
    "mamf_round_publication_allowed",
    "Whether the latest round allowed publication (1=yes, 0=no)",
) if Gauge else None
ROUND_ISSUES_TOTAL = Gauge(
    "mamf_round_issues_total",
    "Number of issues detected in the latest round",
) if Gauge else None
ROUND_IMPROVEMENT_TASKS_TOTAL = Gauge(
    "mamf_round_improvement_tasks_total",
    "Number of improvement tasks generated in the latest round",
) if Gauge else None
ROUND_QUALITY_AVERAGE = Gauge(
    "mamf_round_quality_average",
    "Average evaluation score across Agents in the latest round",
) if Gauge else None

_TRACER_PROVIDER: Any | None = None
_TRACER: Any | None = None


def setup_tracing(service_name: str = "trading-mamf") -> Any | None:
    """Configure OpenTelemetry tracing when the SDK is available."""
    global _TRACER_PROVIDER, _TRACER
    if _TRACER_PROVIDER is not None:
        return _TRACER_PROVIDER
    try:  # pragma: no cover - exercised when OpenTelemetry packages are installed
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create(
            {"service.name": service_name, "service.version": "1.1.0"}
        )
        provider = TracerProvider(resource=resource)
        endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
        if endpoint:
            try:
                from opentelemetry.exporter.otlp.proto.http.trace_exporter import (
                    OTLPSpanExporter,
                )

                provider.add_span_processor(
                    BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint))
                )
            except ImportError:
                pass
        trace.set_tracer_provider(provider)
        _TRACER_PROVIDER = provider
        _TRACER = trace.get_tracer("trading-mamf")
    except Exception:
        _TRACER_PROVIDER = None
        _TRACER = None
    return _TRACER_PROVIDER


def instrument_fastapi(app: Any) -> None:
    setup_tracing()
    try:  # pragma: no cover - optional instrumentation
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app)
    except Exception:
        pass


def record_round_metrics(result: dict[str, Any]) -> None:
    status = str(result.get("status") or "UNKNOWN")
    workflow_id = str(result.get("workflow_id") or "unknown")
    if ROUND_RUNS_TOTAL is not None:
        ROUND_RUNS_TOTAL.labels(status=status, workflow_id=workflow_id).inc()
    tasks = result.get("tasks") or []
    scores: list[float] = []
    for task in tasks:
        agent_id = str(task.get("agent_id") or "unknown")
        task_status = str(task.get("status") or "UNKNOWN")
        if AGENT_EXECUTIONS_TOTAL is not None:
            AGENT_EXECUTIONS_TOTAL.labels(agent_id=agent_id, status=task_status).inc()
        evaluation = task.get("evaluation")
        if isinstance(evaluation, dict):
            score = evaluation.get("score")
            if isinstance(score, (int, float)) and not isinstance(score, bool):
                scores.append(float(score))
                if AGENT_QUALITY_SCORE is not None:
                    AGENT_QUALITY_SCORE.labels(agent_id=agent_id).set(float(score))
    if ROUND_ACCEPTANCE_RATE is not None:
        ROUND_ACCEPTANCE_RATE.set(float((result.get("metrics") or {}).get("acceptance_rate") or 0.0))
    if ROUND_PUBLICATION_ALLOWED is not None:
        ROUND_PUBLICATION_ALLOWED.set(1.0 if result.get("publication_allowed") else 0.0)
    if ROUND_ISSUES_TOTAL is not None:
        ROUND_ISSUES_TOTAL.set(float(len(result.get("issues") or [])))
    if ROUND_IMPROVEMENT_TASKS_TOTAL is not None:
        ROUND_IMPROVEMENT_TASKS_TOTAL.set(float(len(result.get("improvement_tasks") or [])))
    if ROUND_QUALITY_AVERAGE is not None:
        ROUND_QUALITY_AVERAGE.set(sum(scores) / len(scores) if scores else 0.0)


def metrics_payload() -> tuple[bytes, str]:
    try:
        payload = generate_latest()
    except Exception:
        payload = b""
    return payload, CONTENT_TYPE_LATEST
