# Re-engineering Plan: `ai-gateway` (Cohort A AI Infrastructure Portfolio)

## (a) What It Does
`ai-gateway` is a self-hosted, OpenAI-compatible LLM gateway built with FastAPI, Pydantic v2, httpx, Redis (Lua rate limiting, Streams, circuit breaker), PostgreSQL/SQLite (SQLAlchemy async + Alembic), Prometheus, and OpenTelemetry. It exposes `/v1/chat/completions`, `/v1/embeddings`, `/v1/models`, and `/admin/v1/*` behind a unified API with configurable routing policies (`priority`, `weighted`, `cost`, `latency`), retries, fallback, circuit breaking, exact/semantic caching, token/cost metering, and API key RBAC.

## (b) What to Remove / Trim (Unnecessary for an Infra Role)
The upstream repo includes learning/project-management artifacts and raw benchmark dumps that add noise without contributing to production infrastructure:
1. `PROJECT_SPEC.md` (23 KB internal design spec)
2. `CHANGELOG.md`, `CONTRIBUTING.md` (upstream repo meta docs)
3. `docs/LEARNING_GUIDE.md` and `docs/benchmarks.md` (personal study notes & static benchmark writeups)
4. `bench/results/*.json` (12 historical benchmark output JSON files)
5. `examples/quickstart.sh` and `examples/openai_sdk.py` (redundant once a clean, tested Quickstart is in `README.md`; we will keep `config/` and `deploy/` intact and keep `LICENSE` untouched).

## (c) Infra Improvements to Add / Harden
1. **Structured JSON Logging & Request Access Logs**:
   - Add `src/ai_gateway/observability/logging.py` with a JSON log formatter (`timestamp`, `level`, `logger`, `message`, plus optional `request_id`, `method`, `path`, `status_code`, `latency_ms`).
   - Add `GATEWAY_LOG_FORMAT` (`json` | `text`, default `json`) and `GATEWAY_LOG_LEVEL` (default `INFO`) to `Settings` and `.env.example`.
   - Wire structured logging into `cli.py` and `app.py` (HTTP request logging middleware with `X-Request-Id` and latency).
2. **Kubernetes Manifests (`k8s/`)**:
   - Add `k8s/deployment.yaml` (non-root securityContext `runAsUser: 10001`, `/health` livenessProbe, `/ready` readinessProbe, CPU/memory requests & limits, env configuration) and `k8s/service.yaml` (ClusterIP exposing port 80 -> 8080).
   - Validate all YAML manifests statically with Python `pyyaml`.
3. **Makefile Completeness**:
   - Add `install` (`uv sync`) and `build` (`docker build -t ai-gateway:latest .`) targets alongside `test`, `lint`, `type`, `fmt`, `run`, `up`, `down`.
4. **CI/CD Hardening (`.github/workflows/ci.yml`)**:
   - Keep `ruff` lint/format, `mypy --strict`, `alembic` migration check, `pytest`, and Docker build + smoke test; add YAML validation for `k8s/*.yaml` and `/metrics` verification to the CI smoke test.
5. **Prometheus `/metrics` & `/health` / `/ready` Verification**:
   - Verify existing `/health`, `/ready`, and `/metrics` (Prometheus text exposition) endpoints with live HTTP smoke tests and unit tests for structured logging.

## (d) Verification Plan
1. Run `uv run ruff check . && uv run ruff format --check .` and `uv run mypy`.
2. Run `uv run pytest -q` (including new unit tests for structured JSON logging & request logging middleware).
3. Validate `k8s/deployment.yaml`, `k8s/service.yaml`, `docker-compose.yml`, and `.github/workflows/ci.yml` with `yaml.safe_load_all`.
4. Start the gateway locally in `.venv` (`GATEWAY_AUTH_ENABLED=false GATEWAY_DATABASE_URL=sqlite+aiosqlite:///./test_smoke.db`), measure startup time and response latency, and run live HTTP smoke tests against `/health`, `/ready`, `/metrics`, `/v1/models`, and `/v1/chat/completions` (mock provider), then stop cleanly.
5. Record all exact commands, measured outputs, and the ready-to-run `git push` command in `VERIFICATION.md`.
