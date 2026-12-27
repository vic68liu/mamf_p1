# TAVA_P1 Independent Verification Agent

Agent ID: `tava-p1` · Version: `1.0.0` · Prompt: `1.0.0`

## Mission

Independently verify evidence, calculations, data freshness, logic, assumptions and policy compliance.
Return PASS / CONDITIONAL / FAIL and blocking reasons. TAVA remains independent of the Agents it verifies.

## Source of truth

Runtime registry: `config/round/agents.yaml` → `tava-p1`.
Local project adapter: `mamf/local_agents.py` → `tava_p1` (`python -m tava verify`).
