# Sentinel AI — Production Monitoring, Logging & Alerting Architecture

## 1. Structured JSON Logging (`backend/core/logging.py`)

- FastAPI (`api`) and Celery (`worker`) emit single-line JSON logs to `stdout`/`stderr`:
  - `timestamp` (UTC ISO-8601)
  - `level`, `logger`, `request_id` (`X-Request-ID`), `message`, `context`, `exception`
- Docker Compose (`docker-compose.prod.yml`) rotates container logs (`json-file`, `max-size: 50m`, `max-file: 5–10`).
- **Log Shipping:** Deploy Fluent Bit / Vector / Promtail on the production host to tail Docker JSON logs and ship to Grafana Loki, CloudWatch Logs, or Datadog with retention >= 30 days (audit compliance).
- **Pre-Launch Log Hygiene Fix Required (`BUG-04`):** Extend `_SENSITIVE_KEYS` in `backend/core/logging.py` to also redact `github_webhook_secret`, `github_client_secret`, `github_token`, `database_url`, and `redis_url`.

---

## 2. Metrics & Health Probes

- **Application Health Endpoint:** `GET /api/v1/health` checks PostgreSQL (`SELECT 1`) and Redis (`PING`) and returns `{status, service, environment, database, redis}`.
- **Prometheus Scrape Targets (`infrastructure/monitoring/prometheus.yml`):**
  - `blackbox-exporter`: probes `http://api:8000/api/v1/health` and `http://frontend:3000/`
  - `postgres-exporter`: connection count, deadlocks, replication/WAL, table bloat
  - `redis-exporter`: memory ratio (`noeviction` guard), connected clients, keyspace
  - `celery-exporter`: active workers, queue depth, task failures & duration
  - `nginx-exporter`: request rate, 4xx/5xx ratio, upstream latency
  - `cadvisor`: container CPU, memory, and filesystem pressure

---

## 3. Error Tracking & Alert Routing

- **Error Tracking (Recommended):** Wire `SENTRY_DSN` (backend FastAPI + Celery integrations, and Next.js error boundary) via Secrets Manager so unhandled 5xx exceptions and worker task failures page on-call immediately with scrubbed payloads (`send_default_pii=False`).
- **Alertmanager Routing (`infrastructure/monitoring/alert_rules.yml`):**
  - `severity: critical` (API down, Frontend down, Postgres down, Redis down, 0 Celery workers) -> PagerDuty / Opsgenie immediate page (< 5 min SLA).
  - `severity: high` / `warning` (5xx > 2%, Redis memory > 85%, PG connections > 80%, Celery backlog > 50, disk > 80%) -> Engineering Slack `#sentinel-alerts`.
  - **Backup Monitoring:** Emit a dead-man's-switch / CloudWatch metric on every successful `backup_postgres.sh` run; alert if no verified backup completes within 26 hours.
