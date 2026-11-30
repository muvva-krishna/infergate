# ai-gateway

A self-hosted, **OpenAI-compatible LLM gateway** engineered for production reliability, observability, and multi-provider routing. It unifies OpenAI, Anthropic, Google Gemini, Ollama, and mock providers behind a single `/v1/*` API with configurable routing policies, retries, fallback, circuit breakers, caching, rate limits, budgets, and Prometheus/OpenTelemetry observability.

## Architecture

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

## Tech Stack

- **Runtime & API**: Python 3.12, FastAPI, Uvicorn, Pydantic v2, httpx
- **State & Persistence**: Redis 7 (Lua rate limiters, Streams, circuit breaker), PostgreSQL 16 / SQLite (SQLAlchemy 2.0 async + Alembic)
- **Observability**: Prometheus (`/metrics`), Structured JSON logging, OpenTelemetry (OTLP HTTP)
- **Infra & Quality**: Multi-stage non-root Docker, Docker Compose, Kubernetes (`k8s/`), GitHub Actions CI, `ruff`, `mypy --strict`, `pytest` + `respx`

## Tested Quickstart (Local)

```bash
# 1. Install dependencies into .venv
make install

# 2. Run lint, type-check, and tests
make check

# 3. Start the gateway locally with mock providers (no external API keys required)
GATEWAY_AUTH_ENABLED=false GATEWAY_DATABASE_URL=sqlite+aiosqlite:///./gateway.db \
  uv run ai-gateway serve --host 127.0.0.1 --port 8080

# 4. Verify health, metrics, and chat completion
curl -sf http://127.0.0.1:8080/health
curl -sf http://127.0.0.1:8080/metrics | head -n 10
curl -sf http://127.0.0.1:8080/v1/chat/completions \
  -H 'content-type: application/json' \
  -d '{"model":"chat-default","messages":[{"role":"user","content":"hi"}]}'
```

### Container & Kubernetes Deployment

```bash
# Docker Compose (gateway + Redis + Postgres + usage-worker)
cp .env.example .env
docker compose up -d --build

# Kubernetes manifests (Deployment with probes/limits + ClusterIP Service)
kubectl apply -f k8s/
```

## What I Changed

### Additions
- **Structured JSON Logging (`src/ai_gateway/observability/logging.py`)**: Added configurable JSON/text logging (`GATEWAY_LOG_FORMAT`, `GATEWAY_LOG_LEVEL`) and HTTP request logging middleware (`method`, `path`, `status_code`, `latency_ms`, `request_id`).
- **Kubernetes Manifests (`k8s/deployment.yaml`, `k8s/service.yaml`)**: Added non-root Deployment (`runAsUser: 10001`), `/health` liveness and `/ready` readiness probes, CPU/memory requests & limits, Prometheus scrape annotations, and ClusterIP Service.
- **Makefile & CI Hardening (`Makefile`, `.github/workflows/ci.yml`)**: Added `install` and `build` Makefile targets; added static YAML validation for `k8s/*.yaml` and `docker-compose.yml` plus `/metrics` smoke verification in CI.
- **Documentation & Verification (`PLAN.md`, `VERIFICATION.md`, `tests/test_logging.py`)**: Added re-engineering plan, unit tests for structured logging, and a measured verification report.

### Removals
- Removed upstream internal/learning artifacts unnecessary for an infrastructure portfolio: `PROJECT_SPEC.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `docs/LEARNING_GUIDE.md`, `docs/benchmarks.md`, `bench/results/*.json`, and `examples/`.

---

Based on https://github.com/chaitanya-mhetre/ai-gateway by chaitanya-mhetre, MIT License.
