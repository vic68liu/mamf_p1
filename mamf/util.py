from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_data(value: Any) -> str:
    return sha256_text(canonical_json(value))


def artifact_ref(run_id: str, task_id: str, agent_id: str) -> str:
    return f"artifacts/{run_id}/{task_id}-{agent_id}.json"
