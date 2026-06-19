# Aegis Agents

> Verifiable autonomous-agent platform — a security-first alternative to agent builders, with a tamper-evident run log, a policy engine (ABAC/RBAC), and SSRF-hardened tool execution.

[![CI](https://github.com/OWNER/REPO/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/ci.yml)

Aegis lets users create agents, bind them to auditable tools, and execute **runs** whose every step is recorded in an append-only, hash-chained audit log. The differentiators versus typical agent builders:

- **Verifiable runtime** — each step persisted; audit events chained with SHA-256 (`AuditService.verify_chain`).
- **Policy engine** — ABAC/RBAC over *who* can use *which tool* on *which plan*, with human-in-the-loop for `critical` tools. Runs against an OPA sidecar, or a built-in evaluator mirroring the same Rego.
- **Resilient orchestration** — bounded retries with exponential backoff + jitter, per-tool circuit breaker, timeouts.
- **Security by default** — constant-time auth (anti-enumeration), progressive lockout, JWT rotation with revocation, SSRF-hardened HTTP tool (blocks private IPs, no redirects, HTTPS-only).

## Architecture

```
Next.js (frontend)  ──HTTP──▶  FastAPI (backend)  ──▶  PostgreSQL
                                     │                  Redis (cache, rate-limit, circuit breaker)
                                     └──▶ OPA sidecar (policy, optional)
```

```
aegis_v2/
├── backend/        FastAPI app (auth, agents, runs, tools), services, tests
├── frontend/       Next.js 14 App Router UI (auth, agents, runs)
├── infra/          schema.sql (Postgres), aegis_agent.rego (OPA), terraform/ (AWS EKS/RDS/ElastiCache/S3)
├── docs/           product blueprint + audit + original source drafts
├── docker-compose.yml
└── .github/workflows/ci.yml
```

## Quick start (zero dependencies)

The backend runs on **SQLite + an in-process fake Redis** by default — no servers required.

```bash
cd backend
python -m venv .venv && . .venv/Scripts/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m app.seed                                 # seed built-in tools
uvicorn app.main:app --reload                      # http://localhost:8000/docs
```

Frontend:

```bash
cd frontend
npm install
cp .env.example .env.local
npm run dev                                        # http://localhost:3000
```

Then open http://localhost:3000, sign up, create an agent bound to `web_search`, and run it.

## Full stack (Docker)

Brings up Postgres (schema auto-loaded), Redis, OPA, backend and frontend:

```bash
docker compose up --build
```

## Testing & quality

```bash
cd backend
pytest -q            # 17 tests: auth, run flow, policy, SSRF, audit chain
ruff check app       # lint
bandit -r app -ll    # security scan

cd ../frontend
npm run build        # type-check + production build
```

## Configuration

| Var | Default | Notes |
|-----|---------|-------|
| `DATABASE_URL` | `sqlite+aiosqlite:///./aegis.db` | Postgres: `postgresql+asyncpg://…` |
| `REDIS_URL` | `memory://` | In-process fake Redis; real: `redis://…` |
| `OPA_SIDECAR_URL` | *(empty)* | Empty → built-in policy evaluator |
| `JWT_SECRET` | dev value | **Set a strong secret in production** (`openssl rand -hex 32`) |

## API (summary)

`POST /api/v1/auth/{register,login,refresh}` · `GET /auth/me` · `GET /tools` ·
`POST|GET /agents`, `GET /agents/{id}` · `POST|GET /runs`, `GET /runs/{id}` · `GET /health[/ready]`

Full interactive docs at `/docs` (Swagger) when the backend is running.

## Security

See [SECURITY.md](SECURITY.md) for the threat model, hardening choices, and the documented residual frontend advisories.

## License

[MIT](LICENSE).
