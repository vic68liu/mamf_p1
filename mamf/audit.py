from __future__ import annotations

from pathlib import Path
from typing import Any

from .event_store import verify_event_log


def audit_event_log(path: str | Path) -> dict[str, Any]:
    report = verify_event_log(path)
    report["audit_type"] = "event_log_integrity"
    return report


def audit_result_invariants(result: dict[str, Any]) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    errors: list[str] = []

    def check(name: str, passed: bool, detail: str) -> None:
        checks.append({"check": name, "passed": bool(passed), "detail": detail})
        if not passed:
            errors.append(f"{name}: {detail}")

    status = result.get("status")
    execution_mode = result.get("execution_mode")
    human_required = result.get("human_approval_required")
    publication_allowed = result.get("publication_allowed")
    risk_gate = result.get("risk_gate") or {}
    verification = result.get("verification") or {}

    check(
        "recommendation_only",
        execution_mode == "recommendation_only",
        f"execution_mode={execution_mode!r}",
    )
    check(
        "human_approval_required",
        human_required is True,
        f"human_approval_required={human_required!r}",
    )
    human_approval = result.get("human_approval") or {}
    check(
        "publication_gate",
        not (
            publication_allowed is True
            and status != "READY_FOR_REVIEW"
        ),
        f"publication_allowed={publication_allowed!r}, status={status!r}",
    )
    check(
        "human_approval_required_for_publication",
        not (
            publication_allowed is True
            and human_approval.get("approved") is not True
        ),
        f"publication_allowed={publication_allowed!r}, human_approval.approved={human_approval.get('approved')!r}",
    )
    check(
        "veto_blocks_publication",
        not (risk_gate.get("veto") is True and publication_allowed is True),
        f"risk_veto={risk_gate.get('veto')!r}, publication_allowed={publication_allowed!r}",
    )
    check(
        "tava_fail_blocks_publication",
        not (
            verification.get("status") != "PASS" and publication_allowed is True
        ),
        f"tava_status={verification.get('status')!r}, publication_allowed={publication_allowed!r}",
    )
    return {
        "valid": not errors,
        "audit_type": "result_invariants",
        "checks": checks,
        "errors": errors,
    }
