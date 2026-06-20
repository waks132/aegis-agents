# Security

## Hardening in place

- **Authentication**: bcrypt password hashing; constant-time login that hashes a dummy
  value for unknown users to prevent account-enumeration timing attacks; generic error
  messages; progressive account lockout after repeated failures.
- **Sessions**: short-lived access tokens + refresh tokens with rotation and JTI-based
  revocation (Redis).
- **Authorization**: deny-by-default policy engine (OPA Rego or built-in evaluator);
  `critical`-risk tools require explicit human approval.
- **SSRF protection**: the HTTP tool is HTTPS-only, blocks private/loopback/link-local/
  reserved IPs, follows no redirects, enforces an egress allowlist and a response-size cap.
- **Resilience**: per-tool circuit breaker, bounded retries with backoff + jitter, timeouts.
- **Auditability**: append-only, SHA-256 hash-chained audit log; `AuditService.verify_chain`
  detects tampering or reordering.
- **Tenant isolation**: Postgres Row-Level Security policies in `infra/schema.sql`.
- **CI**: `ruff` lint, `bandit` SAST, and `npm audit` run on every push/PR.

## Before production

- Set a strong `JWT_SECRET` (`openssl rand -hex 32`).
- Use Postgres (`DATABASE_URL=postgresql+asyncpg://…`) and a real Redis (`REDIS_URL=redis://…`).
- Deploy the OPA sidecar and set `OPA_SIDECAR_URL`.
- Restrict `CORS_ORIGINS` to your real frontend origin(s).

## The hidden "soul" prompt — threat model (stated honestly)

The agent's soul (system prompt) is stored **locally, per user**, encrypted at rest
(scrypt KDF + ChaCha20-Poly1305 AEAD), decrypted **in memory only**, never written to
disk/logs/telemetry and never returned by the API. The decryption path is deliberately
innocuous-looking ("camouflage").

**This is defense-in-depth, not true secrecy.** Because the program decrypts the soul on
a machine the user controls, a determined attacker can recover the plaintext (memory dump,
hooking the LLM HTTP call, or extracting the embedded key). The encryption + obfuscation
stop casual inspection and `strings`; they do not stop a motivated reverse-engineer. For
genuine confidentiality, use the optional **server-gated** path (the soul never leaves the
server). We therefore keep the *recipe* private but **never let the soul deceive the user**:
its existence, fingerprint and behavioural guarantees are disclosed via `GET /soul/disclosure`,
and it is bound to the platform policy/approval gates.

## Known residual advisories (frontend)

`npm audit` reports `high`/`moderate` advisories against Next.js 14.2.x and a transitive
`postcss`. These concern Server Actions / Server Components DoS, the Image Optimizer,
rewrites and i18n middleware — **none of which this client-rendered app uses**, so the
practical exposure is low. The complete fix requires upgrading to Next.js 16
(React 19, async route `params`), tracked as a follow-up migration. The critical
middleware authorization-bypass advisory (GHSA-f82v-jwr5-mffw) **is** fixed on the pinned
14.2.33.

## Reporting

Please report vulnerabilities privately to the repository owner rather than opening a
public issue.
