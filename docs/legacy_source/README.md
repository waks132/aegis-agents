# Legacy source drafts

These are the **original artifacts** the project was bootstrapped from, kept for
provenance and reference:

- `module1.py` … `module8.py` — LLM code-generation artifacts. Each holds source code
  embedded as a triple-quoted string (auth, rate limiter, tool broker, orchestrator, OPA
  policy, Terraform, Postgres schema, CI/CD).
- `auth_service.py`, `orchestration_service.py`, `circuit_breaker.py`, `policy_service.py`,
  `safe_fetch.py`, `token_revocation.py`, `tool_broker_service.py`, `aegis_agent.rego` —
  the hand-cleaned service fragments.

The **canonical, runnable** versions now live in `backend/app/` and `infra/`. These files
are not imported by the application and can be deleted without affecting the build.
