-- Durable organization-wide monthly inference reservations and usage.
CREATE TABLE IF NOT EXISTS inference_budget_accounts (
    id varchar(36) PRIMARY KEY,
    org_id varchar(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    period_key varchar(7) NOT NULL,
    token_limit bigint NOT NULL CHECK (token_limit >= 0),
    request_limit integer NOT NULL CHECK (request_limit >= 0),
    tokens_used bigint NOT NULL DEFAULT 0 CHECK (tokens_used >= 0),
    tokens_reserved bigint NOT NULL DEFAULT 0 CHECK (tokens_reserved >= 0),
    requests_used integer NOT NULL DEFAULT 0 CHECK (requests_used >= 0),
    created_at timestamp NOT NULL DEFAULT (now() at time zone 'utc'),
    updated_at timestamp NOT NULL DEFAULT (now() at time zone 'utc'),
    CONSTRAINT uq_inference_budget_org_period UNIQUE (org_id, period_key)
);

CREATE TABLE IF NOT EXISTS inference_usage_events (
    id varchar(36) PRIMARY KEY,
    request_id varchar(36) NOT NULL UNIQUE,
    account_id varchar(36) NOT NULL REFERENCES inference_budget_accounts(id) ON DELETE CASCADE,
    org_id varchar(36) NOT NULL,
    project_id varchar(36) NOT NULL,
    period_key varchar(7) NOT NULL,
    session_id varchar(128) NOT NULL,
    model varchar(128) NOT NULL,
    reserved_tokens bigint NOT NULL CHECK (reserved_tokens >= 0),
    charged_tokens bigint NOT NULL DEFAULT 0 CHECK (charged_tokens >= 0),
    input_tokens bigint CHECK (input_tokens IS NULL OR input_tokens >= 0),
    output_tokens bigint CHECK (output_tokens IS NULL OR output_tokens >= 0),
    status varchar(24) NOT NULL DEFAULT 'reserved'
        CHECK (status IN ('reserved', 'settled', 'estimated')),
    error_code varchar(64),
    created_at timestamp NOT NULL DEFAULT (now() at time zone 'utc'),
    settled_at timestamp,
    CONSTRAINT fk_inference_usage_org_project
        FOREIGN KEY (org_id, project_id)
        REFERENCES projects(org_id, id) ON DELETE CASCADE
);

-- create_all may have created inference_usage_events before this migration.
-- Install the composite ownership constraint independently so IF NOT EXISTS
-- above cannot silently skip this security invariant.
DO $migration$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'fk_inference_usage_org_project'
          AND conrelid = 'inference_usage_events'::regclass
    ) THEN
        ALTER TABLE inference_usage_events
            ADD CONSTRAINT fk_inference_usage_org_project
            FOREIGN KEY (org_id, project_id)
            REFERENCES projects(org_id, id) ON DELETE CASCADE;
    END IF;
END;
$migration$;
CREATE INDEX IF NOT EXISTS ix_inference_usage_events_account_id
    ON inference_usage_events(account_id);
CREATE INDEX IF NOT EXISTS ix_inference_usage_events_org_id
    ON inference_usage_events(org_id);
CREATE INDEX IF NOT EXISTS ix_inference_usage_events_project_id
    ON inference_usage_events(project_id);
CREATE INDEX IF NOT EXISTS ix_inference_usage_events_project_created
    ON inference_usage_events(project_id, created_at DESC);
