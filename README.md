# Aegis Agents — KAIROS-Claw

> The **governed** autonomous agent. Same one-shot, tool-using agent loop as the "claw"-style agents — but it closes the gaps they leave open: every action is policy-gated, verifiably logged, and the agent carries a hidden, local, honest "soul".

[![CI](https://github.com/OWNER/REPO/actions/workflows/ci.yml/badge.svg)](https://github.com/OWNER/REPO/actions/workflows/ci.yml)

Aegis lets users create agents, bind them to auditable tools, and run them **autonomously**: the agent's brain reasons, calls tools, observes results, and repeats until the goal is met — with guardrails at every step.

### How it fills the gaps of existing autonomous agents
| Gap in ungoverned "claw" agents | Aegis answer |
|---|---|
| Arbitrary tool/shell power, no policy | **ABAC/RBAC policy engine**, deny-by-default, human approval for `critical` tools |
| No proof of what the agent did | **Tamper-evident, SHA-256 hash-chained audit log** (`AuditService.verify_chain`) |
| Vulnerable/unsafe tools, SSRF | **JSON-Schema-validated tool broker** + **SSRF-hardened fetch** (blocks private IPs, no redirects, HTTPS-only) |
| Cost/again-and-again runaway | **Hard guardrails**: max reasoning steps + max tool calls per run |
| Opaque "personality" you can't trust | **Honest soul**: hidden local prompt, but its existence, fingerprint and behavioural guarantees are disclosed; it may never deceive the user |

### The agent loop (the "brain")
`reason → call tool → observe → repeat → answer`, in [`agent_loop.py`](backend/app/services/agent_loop.py). The LLM is a **pluggable provider** (`mock` for offline/dev/tests, `anthropic`, `openai`) so the app runs with **no API key** out of the box. Every model turn and tool call is persisted as a run step and audited.

### The soul (hidden system prompt)
An adapted KAIROS prompt, stored **locally per user**, encrypted at rest (scrypt + ChaCha20-Poly1305), decrypted in memory only and never returned via the API. All other prompts are "roles" layered on top. Seal your private soul offline:
```bash
python -m app.soul_cli seal --in my_soul.txt --out ~/.aegis/soul.vault   # then set SOUL_VAULT_PATH
```
**Honesty (by design):** on a user-controlled machine the decrypted text is recoverable by a determined attacker — this is defense-in-depth, not true secrecy (true secrecy needs the optional server-gated path). See [SECURITY.md](SECURITY.md). The agent discloses the soul's *existence and behaviour* (`GET /soul/disclosure`) but never its text.

### Interop — MCP host & server
Aegis speaks the **Model Context Protocol** (JSON-RPC 2.0) at `POST /api/v1/mcp`
(`initialize`, `tools/list`, `tools/call`), so MCP clients — Claude Desktop, IDEs, OS-level
agents — can use Aegis's tools. Unlike a raw tool server, **every `tools/call` is
policy-checked and audited**, and approval-gated tools are refused over the wire (humans
approve them in-app). Aegis can also act as an MCP **host** ([`app/mcp/client.py`](backend/app/mcp/client.py)) to consume external MCP servers.

### Also under the hood
- **Human-in-the-loop**: irreversible/critical tools are held for explicit approval (`POST /approvals/{id}/decide`); **per-run spend ceiling** aborts runaway cost.
- **Resilient orchestration** (explicit-plan mode): bounded retries w/ exponential backoff + jitter, per-tool circuit breaker, timeouts.
- **Security by default**: constant-time auth (anti-enumeration), progressive lockout, JWT rotation with revocation.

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

## Desktop app (one-click, no console)

For non-technical users: package everything as a **one-click desktop installer** (Tauri 2
shell + the FastAPI backend bundled as a PyInstaller sidecar). The user double-clicks,
launches, and enters an API key in the UI — no terminal, no Docker. The backend runs
loopback-only with a per-install secret; the UI is a static export pointed at it.

```bash
pwsh desktop/build_sidecar.ps1     # build the backend sidecar (or .sh on macOS/Linux)
cd frontend && npm install && npm run tauri:build
```

Full guide + architecture: [desktop/README.md](desktop/README.md). (Requires a one-time
Rust + Tauri toolchain install.)

## Full stack (Docker)

Brings up Postgres (schema auto-loaded), Redis, OPA, backend and frontend:

```bash
docker compose up --build
```

## Testing & quality

```bash
cd backend
pytest -q            # 32 tests: auth, autonomous loop, governance, HITL, spend cap, MCP, policy, SSRF, audit, soul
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
`POST|GET /agents`, `GET /agents/{id}` · `POST|GET /runs`, `GET /runs/{id}` · `GET /soul/disclosure` · `GET /health[/ready]`

A `POST /runs` with only `{"agent_id", "input_payload": {"goal": "..."}}` (no `steps`) triggers the **autonomous** loop; providing `steps` runs the legacy explicit plan.

Full interactive docs at `/docs` (Swagger) when the backend is running.

## Security

See [SECURITY.md](SECURITY.md) for the threat model, hardening choices, and the documented residual frontend advisories.

## License

[MIT](LICENSE).
