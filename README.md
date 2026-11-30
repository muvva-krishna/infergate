# InferGate (`ai-gateway`)

A self-hosted, **OpenAI-compatible LLM gateway** engineered for production reliability, observability, and multi-provider routing. It unifies OpenAI, Anthropic, Google Gemini, Ollama, and mock providers behind a single `/v1/*` API with configurable routing policies, retries, fallback, circuit breakers, caching, rate limits, budgets, and Prometheus/OpenTelemetry observability.

> **Naming note**: This repository is published as `infergate`; the Python package, CLI entry point, Docker image, and Kubernetes manifests use the internal name `ai-gateway` (`src/ai_gateway/`, `ai-gateway serve`).

## Architecture & Trade-offs

```mermaid
flowchart LR
    Client["Client (OpenAI SDK / curl)"] --> API["FastAPI Gateway\n(/v1/chat/completions, /v1/embeddings)"]
    API --> Middleware["Auth (HMAC) · Body Limit · JSON Request Logs"]
    Middleware --> Cache{"Exact / Semantic Cache\n(Redis / Memory)"}
    Cache -- Hit --> Client
    Cache -- Miss --> Router["Router\n(priority | weighted | cost | latency)"]
    Router --> Executor["Executor\n(Retries + Circuit Breaker + Fallback)"]
    Executor --> Providers["Providers\n(OpenAI · Anthropic · Gemini · Ollama · Mock)"]
    API --> Obs["Observability\n(/health · /ready · /metrics · OTel)"]
    Executor --> Metering["Usage Sink\n(Redis Streams -> Postgres / SQLite)"]
```

See [docs/architecture.md](docs/architecture.md) for the full request lifecycle, single- vs. multi-replica state layout, and failure-mode matrix. Key design trade-offs:

- **Single- vs. multi-replica state**: Without Redis, rate limits, budgets, exact cache, and circuit breakers run in-process for zero-dependency local development. With Redis configured, RPM/TPM token buckets and sliding-window circuit breakers execute atomically via Lua scripts, and usage events decouple through Redis Streams + `usage-worker`.
- **Fail-closed limits & strict readiness**: When Redis is enabled, rate-limit checks fail closed rather than silently bypassing quotas. `/ready` actively probes database (`SELECT 1`) and Redis (`PING`) connectivity and returns `503` when degraded; `/health` remains a lightweight process liveness probe.
- **Streaming failover**: Before the first streamed chunk arrives, timeouts and 5xx/429 errors trigger normal retry/fallback. Once streaming begins, mid-stream failures emit an in-band SSE error event and settle metering in a `finally` block.
- **Key revocation latency**: Data-plane API keys are verified via HMAC-SHA256 with a short-TTL in-process lookup cache (default 30 s), trading bounded revocation lag for low DB load on the hot path.

## Tech Stack

- **Runtime & API**: Python 3.12, FastAPI, Uvicorn, Pydantic v2, httpx
- **State & Persistence**: Redis 7 (Lua rate limiters, Streams, circuit breaker), PostgreSQL 16 / SQLite (SQLAlchemy 2.0 async + Alembic)
- **Observability**: Prometheus (`/metrics`), Structured JSON logging (`stderr`), OpenTelemetry (OTLP HTTP)
- **Infra & Quality**: Multi-stage non-root Docker, Docker Compose, hardened Kubernetes manifests (`k8s/`, read-only root FS), GitHub Actions CI, `ruff`, `mypy --strict`, `pytest` + `respx`

## Benchmarks

Measured locally on Linux (AMD Ryzen 5 5500U, Python 3.12.16, single Uvicorn worker, 200 ms mock upstream, `GATEWAY_LOG_LEVEL=WARNING`).

### Gateway Latency Overhead (`bench/overhead.py`)

`1000` uncached requests at concurrency `50` in in-memory mode (`GATEWAY_LOG_LEVEL=WARNING uv run python bench/overhead.py --requests 1000 --concurrency 50 --mode memory`):

| Path | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Mean (ms) | Errors |
|---|---:|---:|---:|---:|---:|---:|
| Direct to upstream | 234.6 | 202.65 | 239.45 | 353.93 | 208.52 | 0 |
| Via gateway | 183.6 | 235.84 | 442.72 | 528.74 | 265.71 | 0 |
| **Added overhead** | — | **+33.19** | **+203.27** | **+174.81** | **+57.19** | **0** |

### Provider-Outage & Circuit-Breaker Failover (`bench/outage.py`)

Closed-loop load at concurrency `10` across `before -> outage -> after` phases (`200 ms` upstreams, `1000 ms` per-attempt timeout, `10 s` breaker window, `50%` failure ratio):

| Scenario | Breaker | Outage Error Rate | Circuit Open After | Outage p50 (ms) | Outage p95 (ms) | Outage Mean (ms) | Paid Failed Primary Try |
|---|---|---:|---:|---:|---:|---:|---:|
| `kill` (3s/8s/4s) | `on` | 0.0% (0/373) | 2.92 s | 208.8 | 226.9 | 211.0 | 35.1% |
| `hang` (2s/14s/6s) | `on` | 0.0% (0/286) | 9.72 s | 208.8 | 1213.4 | 489.0 | 28.0% |
| `hang` (3s/8s/4s) | `off` | 0.0% (0/70) | — | 1209.7 | 1215.7 | 1210.3 | 100.0% |

With the circuit breaker enabled during a hung primary, p50 latency during the outage stays at the secondary's ~209 ms baseline (cutting mean latency from `1210.3 ms` to `489.0 ms`) and traffic returns to the primary `0.67 s` after recovery.

## Tested Quickstart (Local)

```bash
# 1. Install dependencies into .venv
make install

# 2. Run lint, type-check, and unit tests
make check

# 3. Start the gateway locally with mock providers (no external API keys required)
GATEWAY_AUTH_ENABLED=false GATEWAY_DATABASE_URL=sqlite+aiosqlite:///./gateway.db \
  uv run ai-gateway serve --host 127.0.0.1 --port 8080

# 4. Verify health, readiness, metrics, and chat completion
curl -sf http://127.0.0.1:8080/health
curl -sf http://127.0.0.1:8080/ready
curl -sf http://127.0.0.1:8080/metrics | head -n 10
curl -sf http://127.0.0.1:8080/v1/chat/completions \
  -H 'content-type: application/json' \
  -d '{"model":"chat-default","messages":[{"role":"user","content":"hi"}]}'
```

## Local Integration Tests (Redis + PostgreSQL)

By default, `uv run pytest` runs against in-memory/SQLite backends and skips Redis-marked tests (`-m redis`) if Redis is not running; `-m live` real-provider tests are deselected by default. To run the full Redis Lua + PostgreSQL Alembic integration suite locally:

```bash
# Start local Redis (:56382) and PostgreSQL (:55435)
make up

# Run the full test suite including Redis and Postgres migration tests
REDIS_URL=redis://localhost:56382/0 \
POSTGRES_URL=postgresql+asyncpg://gateway:gateway@localhost:55435/gateway \
  uv run pytest -q
```

## Container & Kubernetes Deployment

```bash
# Docker Compose (gateway + Redis + Postgres + migrate + usage-worker)
cp .env.example .env
docker compose up -d --build

# Kubernetes manifests (requires ai-gateway-secrets with redis-url, database-url, key-pepper)
kubectl apply -f k8s/
```
