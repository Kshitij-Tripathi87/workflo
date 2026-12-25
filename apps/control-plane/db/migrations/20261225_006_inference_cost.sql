ALTER TABLE inference_budget_accounts
 ADD COLUMN IF NOT EXISTS limit_nusd bigint,
 ADD COLUMN IF NOT EXISTS reserved_nusd bigint NOT NULL DEFAULT 0,
 ADD COLUMN IF NOT EXISTS charged_nusd bigint NOT NULL DEFAULT 0;
ALTER TABLE inference_usage_events
 ADD COLUMN IF NOT EXISTS pricing json,
 ADD COLUMN IF NOT EXISTS reserved_nusd bigint,
 ADD COLUMN IF NOT EXISTS charged_nusd bigint;
ALTER TABLE inference_budget_accounts ADD CONSTRAINT nonnegative_funds
 CHECK (limit_nusd >= 0 AND reserved_nusd >= 0 AND charged_nusd >= 0);
ALTER TABLE inference_usage_events ADD CONSTRAINT nonnegative_charges
 CHECK (reserved_nusd >= 0 AND charged_nusd >= 0);
