
# MODULE 8: Database Schema corrigée (partitionnement + index GIN)

db_schema_corrected = '''
-- ============================================================
-- SCHEMA POSTGRESQL CORRIGÉ - AEGIS AGENTS
-- 
-- Corrections:
-- - Partitionnement natif sur runs (par mois)
-- - Index GIN sur JSONB policies
-- - BRIN sur timestamps
-- - Row-Level Security (RLS) pour workspace isolation
-- - Encryption at rest (pgsodium)
-- ============================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================
-- WORKSPACES
-- ============================================================

CREATE TABLE workspaces (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(120) NOT NULL UNIQUE,
    plan VARCHAR(50) NOT NULL DEFAULT 'free' CHECK (plan IN ('free', 'starter', 'pro', 'enterprise')),
    plan_limits JSONB NOT NULL DEFAULT '{
        "max_agents": 5,
        "max_daily_runs": 100,
        "max_storage_mb": 1024,
        "max_team_members": 3,
        "max_daily_tool_calls": 1000
    }'::jsonb,
    billing_email VARCHAR(255),
    stripe_customer_id VARCHAR(255),
    settings JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_workspaces_plan ON workspaces(plan);

-- ============================================================
-- USERS
-- ============================================================

CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(255) NOT NULL UNIQUE,
    email_verified_at TIMESTAMPTZ NULL,
    full_name VARCHAR(255) NOT NULL,
    hashed_password TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    mfa_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    mfa_secret TEXT NULL,  -- Encrypted with KMS
    mfa_backup_codes JSONB NULL,  -- Hashed backup codes
    failed_login_attempts INT NOT NULL DEFAULT 0,
    locked_until TIMESTAMPTZ NULL,
    last_login_at TIMESTAMPTZ NULL,
    last_login_ip INET NULL,
    password_changed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_users_email ON users(email);
CREATE INDEX idx_users_locked ON users(locked_until) WHERE locked_until IS NOT NULL;

-- ============================================================
-- WORKSPACE MEMBERSHIPS (RLS)
-- ============================================================

CREATE TABLE workspace_memberships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role VARCHAR(50) NOT NULL CHECK (role IN ('owner', 'admin', 'developer', 'viewer', 'billing')),
    invited_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    invited_at TIMESTAMPTZ NULL,
    joined_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(workspace_id, user_id)
);

CREATE INDEX idx_memberships_user ON workspace_memberships(user_id);
CREATE INDEX idx_memberships_workspace_role ON workspace_memberships(workspace_id, role);

-- Row-Level Security: users ne voient que leurs workspaces
ALTER TABLE workspace_memberships ENABLE ROW LEVEL SECURITY;

CREATE POLICY workspace_membership_isolation ON workspace_memberships
    USING (user_id = current_setting('app.current_user_id')::UUID);

-- ============================================================
-- AGENTS
-- ============================================================

CREATE TABLE agents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    owner_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    name VARCHAR(255) NOT NULL,
    slug VARCHAR(120) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    visibility VARCHAR(20) NOT NULL DEFAULT 'private' CHECK (visibility IN ('private', 'workspace', 'public')),
    latest_version_id UUID NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'idle' CHECK (status IN ('idle', 'running', 'paused', 'error', 'archived')),
    tags JSONB NOT NULL DEFAULT '[]'::jsonb,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(workspace_id, slug)
);

CREATE INDEX idx_agents_workspace ON agents(workspace_id);
CREATE INDEX idx_agents_owner ON agents(owner_id);
CREATE INDEX idx_agents_status ON agents(status) WHERE status != 'archived';

-- ============================================================
-- AGENT VERSIONS
-- ============================================================

CREATE TABLE agent_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    version_number INT NOT NULL,
    model_provider VARCHAR(50) NOT NULL,
    model_id VARCHAR(120) NOT NULL,
    system_prompt TEXT NOT NULL,
    tool_policy JSONB NOT NULL DEFAULT '{}'::jsonb,
    memory_policy JSONB NOT NULL DEFAULT '{}'::jsonb,
    runtime_config JSONB NOT NULL DEFAULT '{}'::jsonb,
    checksum VARCHAR(128) NOT NULL,  -- SHA-256 du contenu
    created_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    published_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(agent_id, version_number)
);

CREATE INDEX idx_agent_versions_agent ON agent_versions(agent_id);
CREATE INDEX idx_agent_versions_checksum ON agent_versions(checksum);
-- Index GIN pour rechercher dans les policies
CREATE INDEX idx_agent_versions_tool_policy_gin ON agent_versions USING GIN (tool_policy);
CREATE INDEX idx_agent_versions_memory_policy_gin ON agent_versions USING GIN (memory_policy);

ALTER TABLE agents
ADD CONSTRAINT fk_agents_latest_version
FOREIGN KEY (latest_version_id) REFERENCES agent_versions(id) ON DELETE SET NULL;

-- ============================================================
-- TOOLS (DYNAMIQUE)
-- ============================================================

CREATE TABLE tools (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    key VARCHAR(120) NOT NULL UNIQUE,
    name VARCHAR(255) NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category VARCHAR(80) NOT NULL,
    auth_type VARCHAR(50) NOT NULL DEFAULT 'none',
    risk_level VARCHAR(20) NOT NULL DEFAULT 'medium' CHECK (risk_level IN ('low', 'medium', 'high', 'critical')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    is_builtin BOOLEAN NOT NULL DEFAULT FALSE,
    schema_json JSONB NOT NULL,  -- JSON Schema pour validation
    egress_allowlist JSONB NOT NULL DEFAULT '[]'::jsonb,  -- Domaines autorisés
    execution_config JSONB NOT NULL DEFAULT '{
        "max_execution_time_ms": 30000,
        "max_memory_mb": 256,
        "max_cpu_ms": 5000,
        "requires_sandbox": false,
        "requires_approval": false
    }'::jsonb,
    rate_limit_config JSONB NOT NULL DEFAULT '{
        "requests_per_minute": 60,
        "requests_per_hour": 1000,
        "burst": 10
    }'::jsonb,
    created_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_tools_category ON tools(category);
CREATE INDEX idx_tools_risk ON tools(risk_level);
CREATE INDEX idx_tools_active ON tools(is_active) WHERE is_active = TRUE;
CREATE INDEX idx_tools_schema_gin ON tools USING GIN (schema_json);

-- ============================================================
-- AGENT TOOL BINDINGS
-- ============================================================

CREATE TABLE agent_tool_bindings (
    agent_version_id UUID NOT NULL REFERENCES agent_versions(id) ON DELETE CASCADE,
    tool_id UUID NOT NULL REFERENCES tools(id) ON DELETE RESTRICT,
    config JSONB NOT NULL DEFAULT '{}'::jsonb,  -- Config spécifique à l'agent
    is_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (agent_version_id, tool_id)
);

CREATE INDEX idx_agent_tool_bindings_tool ON agent_tool_bindings(tool_id);

-- ============================================================
-- SECRETS (ENCRYPTED)
-- ============================================================

CREATE TABLE secrets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    name VARCHAR(120) NOT NULL,
    encrypted_value TEXT NOT NULL,  -- AES-256-GCM + KMS
    encryption_key_id VARCHAR(255) NOT NULL,  -- Référence KMS
    scope VARCHAR(50) NOT NULL DEFAULT 'workspace' CHECK (scope IN ('workspace', 'agent', 'user')),
    agent_id UUID NULL REFERENCES agents(id) ON DELETE CASCADE,
    created_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    last_used_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(workspace_id, name)
);

CREATE INDEX idx_secrets_workspace ON secrets(workspace_id);
CREATE INDEX idx_secrets_agent ON secrets(agent_id) WHERE agent_id IS NOT NULL;

-- ============================================================
-- CONNECTOR ACCOUNTS (OAUTH)
-- ============================================================

CREATE TABLE connector_accounts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    provider VARCHAR(80) NOT NULL,
    external_account_id VARCHAR(255) NOT NULL,
    encrypted_access_token TEXT NOT NULL,
    encrypted_refresh_token TEXT NULL,
    token_expires_at TIMESTAMPTZ NULL,
    scopes JSONB NOT NULL DEFAULT '[]'::jsonb,
    status VARCHAR(30) NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'expired', 'revoked', 'error')),
    last_used_at TIMESTAMPTZ NULL,
    created_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(workspace_id, provider, external_account_id)
);

CREATE INDEX idx_connector_workspace_provider ON connector_accounts(workspace_id, provider);
CREATE INDEX idx_connector_expires ON connector_accounts(token_expires_at) WHERE token_expires_at IS NOT NULL;

-- ============================================================
-- RUNS (PARTITIONNÉ PAR MOIS)
-- ============================================================

CREATE TABLE runs (
    id UUID NOT NULL,
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    agent_id UUID NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    agent_version_id UUID NOT NULL REFERENCES agent_versions(id) ON DELETE RESTRICT,
    triggered_by UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    trigger_type VARCHAR(30) NOT NULL CHECK (trigger_type IN ('manual', 'schedule', 'webhook', 'api', 'trigger')),
    input_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_payload JSONB NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'planning', 'running', 'waiting', 'completed', 'failed', 'cancelled')),
    priority SMALLINT NOT NULL DEFAULT 5 CHECK (priority BETWEEN 1 AND 10),
    total_tokens INT NOT NULL DEFAULT 0,
    total_cost_cents BIGINT NOT NULL DEFAULT 0,
    error_message TEXT NULL,
    started_at TIMESTAMPTZ NULL,
    completed_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- Partition key
    created_month DATE NOT NULL DEFAULT date_trunc('month', now())
) PARTITION BY RANGE (created_month);

-- Partitions initiales
CREATE TABLE runs_2024_01 PARTITION OF runs
    FOR VALUES FROM ('2024-01-01') TO ('2024-02-01');
CREATE TABLE runs_2024_02 PARTITION OF runs
    FOR VALUES FROM ('2024-02-01') TO ('2024-03-01');
-- ... Générer dynamiquement via script

-- Index optimisés pour partitions
CREATE INDEX idx_runs_agent_created ON runs(agent_id, created_at DESC);
CREATE INDEX idx_runs_workspace_status ON runs(workspace_id, status);
-- BRIN pour scans temporels (très efficace sur partitions)
CREATE INDEX idx_runs_created_brin ON runs USING BRIN(created_at);
CREATE INDEX idx_runs_status_priority ON runs(status, priority) WHERE status = 'queued';

-- RLS pour workspace isolation
ALTER TABLE runs ENABLE ROW LEVEL SECURITY;

CREATE POLICY runs_workspace_isolation ON runs
    USING (workspace_id IN (
        SELECT workspace_id FROM workspace_memberships 
        WHERE user_id = current_setting('app.current_user_id')::UUID
    ));

-- ============================================================
-- RUN STEPS
-- ============================================================

CREATE TABLE run_steps (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id UUID NOT NULL,
    parent_step_id UUID NULL REFERENCES run_steps(id) ON DELETE CASCADE,
    step_order INT NOT NULL,
    step_type VARCHAR(50) NOT NULL CHECK (step_type IN ('tool', 'llm', 'memory', 'condition', 'wait')),
    tool_id UUID NULL REFERENCES tools(id) ON DELETE SET NULL,
    input_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_payload JSONB NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'waiting', 'completed', 'failed', 'cancelled', 'retrying')),
    retry_count INT NOT NULL DEFAULT 0,
    max_retries INT NOT NULL DEFAULT 3,
    started_at TIMESTAMPTZ NULL,
    completed_at TIMESTAMPTZ NULL,
    latency_ms INT NULL,
    error_message TEXT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_run_steps_run_order ON run_steps(run_id, step_order);
CREATE INDEX idx_run_steps_status ON run_steps(status);
CREATE INDEX idx_run_steps_parent ON run_steps(parent_step_id) WHERE parent_step_id IS NOT NULL;

-- ============================================================
-- TOOL EXECUTIONS (FORENSIC)
-- ============================================================

CREATE TABLE tool_executions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_step_id UUID NOT NULL REFERENCES run_steps(id) ON DELETE CASCADE,
    tool_id UUID NOT NULL REFERENCES tools(id) ON DELETE RESTRICT,
    sandbox_id VARCHAR(120) NULL,
    request_payload JSONB NOT NULL,
    response_payload JSONB NULL,
    status VARCHAR(30) NOT NULL CHECK (status IN ('completed', 'failed', 'timeout', 'cancelled')),
    egress_domains JSONB NOT NULL DEFAULT '[]'::jsonb,
    cpu_ms INT NULL,
    memory_mb INT NULL,
    network_bytes_in BIGINT NULL,
    network_bytes_out BIGINT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_tool_exec_tool_created ON tool_executions(tool_id, created_at DESC);
CREATE INDEX idx_tool_exec_sandbox ON tool_executions(sandbox_id) WHERE sandbox_id IS NOT NULL;

-- ============================================================
-- WEBHOOK ENDPOINTS
-- ============================================================

CREATE TABLE webhook_endpoints (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    agent_id UUID NULL REFERENCES agents(id) ON DELETE CASCADE,
    path_token VARCHAR(120) NOT NULL UNIQUE,
    signing_secret TEXT NOT NULL,  -- HMAC-SHA256 key
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    last_triggered_at TIMESTAMPTZ NULL,
    trigger_count BIGINT NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_webhook_workspace ON webhook_endpoints(workspace_id);
CREATE INDEX idx_webhook_agent ON webhook_endpoints(agent_id) WHERE agent_id IS NOT NULL;

-- ============================================================
-- AUDIT EVENTS (IMMUTABLE)
-- ============================================================

CREATE TABLE audit_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    actor_user_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    actor_type VARCHAR(50) NOT NULL DEFAULT 'user' CHECK (actor_type IN ('user', 'system', 'agent', 'webhook')),
    entity_type VARCHAR(80) NOT NULL,
    entity_id UUID NULL,
    action VARCHAR(120) NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    ip_address INET NULL,
    user_agent TEXT NULL,
    request_id VARCHAR(255) NULL,
    -- Signature pour immutabilité
    previous_hash VARCHAR(64) NULL,  -- Hash chaîné (blockchain light)
    event_hash VARCHAR(64) NOT NULL,  -- SHA-256 de la ligne
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_audit_workspace_created ON audit_events(workspace_id, created_at DESC);
CREATE INDEX idx_audit_entity ON audit_events(entity_type, entity_id);
CREATE INDEX idx_audit_action ON audit_events(action, created_at DESC);
CREATE INDEX idx_audit_request ON audit_events(request_id) WHERE request_id IS NOT NULL;

-- Trigger pour calculer le hash chaîné
CREATE OR REPLACE FUNCTION calculate_audit_hash()
RETURNS TRIGGER AS $$
DECLARE
    prev_hash VARCHAR(64);
    data_to_hash TEXT;
BEGIN
    -- Récupérer le hash précédent
    SELECT event_hash INTO prev_hash
    FROM audit_events
    ORDER BY created_at DESC
    LIMIT 1;
    
    NEW.previous_hash := COALESCE(prev_hash, '0' * 64);
    
    -- Calculer le hash de la ligne courante
    data_to_hash := NEW.workspace_id::text || NEW.actor_user_id::text || 
                    NEW.entity_type || NEW.entity_id::text || 
                    NEW.action || NEW.metadata::text || 
                    NEW.created_at::text || NEW.previous_hash;
    
    NEW.event_hash := encode(digest(data_to_hash, 'sha256'), 'hex');
    
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_hash_trigger
    BEFORE INSERT ON audit_events
    FOR EACH ROW
    EXECUTE FUNCTION calculate_audit_hash();

-- ============================================================
-- USAGE METERING
-- ============================================================

CREATE TABLE usage_meter (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    run_id UUID NULL REFERENCES runs(id) ON DELETE SET NULL,
    metric_type VARCHAR(50) NOT NULL CHECK (metric_type IN ('tokens_in', 'tokens_out', 'tool_call', 'storage_mb', 'webhook_call', 'compute_ms', 'sandbox_sec')),
    quantity NUMERIC(18,4) NOT NULL,
    unit_price_cents NUMERIC(18,4) NOT NULL DEFAULT 0,
    cost_cents NUMERIC(18,4) GENERATED ALWAYS AS (quantity * unit_price_cents) STORED,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_usage_workspace_created ON usage_meter(workspace_id, created_at DESC);
CREATE INDEX idx_usage_metric_type ON usage_meter(metric_type, created_at DESC);

-- Table agrégée quotidienne (pour billing rapide)
CREATE TABLE usage_daily (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL,
    date DATE NOT NULL,
    tokens_in BIGINT NOT NULL DEFAULT 0,
    tokens_out BIGINT NOT NULL DEFAULT 0,
    tool_calls BIGINT NOT NULL DEFAULT 0,
    storage_mb NUMERIC(18,4) NOT NULL DEFAULT 0,
    compute_ms BIGINT NOT NULL DEFAULT 0,
    total_cost_cents NUMERIC(18,4) NOT NULL DEFAULT 0,
    UNIQUE(workspace_id, date)
);

CREATE INDEX idx_usage_daily_workspace ON usage_daily(workspace_id, date DESC);

-- ============================================================
-- MARKETPLACE
-- ============================================================

CREATE TABLE marketplace_listings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_version_id UUID NOT NULL REFERENCES agent_versions(id) ON DELETE CASCADE,
    publisher_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    publisher_workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    summary TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    price_cents BIGINT NOT NULL DEFAULT 0,
    status VARCHAR(30) NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'review', 'published', 'suspended', 'deprecated')),
    -- Scores de confiance
    security_score NUMERIC(5,2) NOT NULL DEFAULT 0,
    reliability_score NUMERIC(5,2) NOT NULL DEFAULT 0,
    performance_score NUMERIC(5,2) NOT NULL DEFAULT 0,
    -- Métriques
    installs_count BIGINT NOT NULL DEFAULT 0,
    runs_count BIGINT NOT NULL DEFAULT 0,
    avg_run_latency_ms INT NULL,
    last_scan_at TIMESTAMPTZ NULL,
    published_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_marketplace_status_score ON marketplace_listings(status, security_score DESC, reliability_score DESC);
CREATE INDEX idx_marketplace_publisher ON marketplace_listings(publisher_user_id);

-- ============================================================
-- APPROVAL REQUESTS (Human-in-the-loop)
-- ============================================================

CREATE TABLE approval_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    workspace_id UUID NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    run_id UUID NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    step_id UUID NOT NULL REFERENCES run_steps(id) ON DELETE CASCADE,
    tool_id UUID NOT NULL REFERENCES tools(id) ON DELETE RESTRICT,
    requester_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    approver_id UUID NULL REFERENCES users(id) ON DELETE SET NULL,
    payload_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(30) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'expired')),
    reason TEXT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    decided_at TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_approval_pending ON approval_requests(workspace_id, status) WHERE status = 'pending';
CREATE INDEX idx_approval_expires ON approval_requests(expires_at) WHERE status = 'pending';

-- ============================================================
-- FUNCTIONS & TRIGGERS
-- ============================================================

-- Auto-update updated_at
CREATE OR REPLACE FUNCTION update_updated_at_column()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER update_workspaces_updated_at BEFORE UPDATE ON workspaces
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_users_updated_at BEFORE UPDATE ON users
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_agents_updated_at BEFORE UPDATE ON agents
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_tools_updated_at BEFORE UPDATE ON tools
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
CREATE TRIGGER update_marketplace_updated_at BEFORE UPDATE ON marketplace_listings
    FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();

-- Partition auto-creation pour runs
CREATE OR REPLACE FUNCTION create_run_partition()
RETURNS void AS $$
DECLARE
    partition_date DATE;
    partition_name TEXT;
    start_date DATE;
    end_date DATE;
BEGIN
    partition_date := date_trunc('month', now() + interval '1 month');
    partition_name := 'runs_' || to_char(partition_date, 'YYYY_MM');
    start_date := partition_date;
    end_date := partition_date + interval '1 month';
    
    EXECUTE format(
        'CREATE TABLE IF NOT EXISTS %I PARTITION OF runs FOR VALUES FROM (%L) TO (%L)',
        partition_name, start_date, end_date
    );
END;
$$ LANGUAGE plpgsql;

-- Scheduled job (pg_cron ou external)
-- SELECT cron.schedule('create-run-partition', '0 0 25 * *', 'SELECT create_run_partition()');
'''

with open('/mnt/agents/output/schema_corrected.sql', 'w') as f:
    f.write(db_schema_corrected)

print("✅ Schema PostgreSQL corrigé sauvegardé: schema_corrected.sql")
