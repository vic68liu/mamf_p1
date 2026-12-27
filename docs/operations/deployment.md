# Deployment Operations

- **Local offline**: `python -m mamf run` / `mamf round`, local JSON/JSONL state and immutable round history.
- **API + React console**: `python -m mamf serve` (or `uvicorn mamf.api:app`), API keys via `MAMF_API_KEYS`; React build in `frontend/dist` served at `/`.
- **PostgreSQL**: `docker compose up -d postgres`; set `MAMF_POSTGRES_DSN`; sync with `python -m mamf history sync-postgres --dsn ...`; API syncs rounds best-effort when DSN is set.
- **Scheduler**: `python -m mamf schedule ... --iterations N --interval SECONDS [--live]`.
- **Hierarchy**: `config/hierarchy.yaml`, `python -m mamf hierarchy pipeline ...`.
- **Observability**: Prometheus `/metrics`, Grafana provisioning/dashboard under `monitoring/`, optional OTLP export via `OTEL_EXPORTER_OTLP_ENDPOINT`.
- **Secrets**: never commit `.env`, API keys, DSNs with passwords or webhook URLs; use environment/secret manager.
