LOCK TABLE oauth_tokens IN ACCESS EXCLUSIVE MODE;
ALTER TABLE oauth_tokens
 ADD COLUMN IF NOT EXISTS token_format_version integer NOT NULL DEFAULT 0,
 ADD COLUMN IF NOT EXISTS access_digest varchar(64),
 ADD COLUMN IF NOT EXISTS refresh_digest varchar(64),
 ADD COLUMN IF NOT EXISTS lookup_version integer,
 ADD COLUMN IF NOT EXISTS family_id varchar(36),
 ADD COLUMN IF NOT EXISTS refresh_revoked_at timestamp,
 ADD COLUMN IF NOT EXISTS refresh_consumed_at timestamp;
ALTER TABLE users ALTER COLUMN password_hash TYPE text;
ALTER TABLE oauth_tokens ALTER COLUMN access_token_hash TYPE text,
 ALTER COLUMN refresh_token_hash TYPE text;
CREATE TABLE token_cutover (
 singleton boolean PRIMARY KEY CHECK(singleton), cutover_at timestamp NOT NULL,
 legacy_count bigint NOT NULL, access_until timestamp
);
INSERT INTO token_cutover SELECT true, clock_timestamp() AT TIME ZONE 'UTC',
 count(*), max(access_token_expires_at) FROM oauth_tokens;
UPDATE oauth_tokens SET refresh_revoked_at=(SELECT cutover_at FROM token_cutover)
 WHERE token_format_version=0;
ALTER TABLE oauth_tokens ADD CONSTRAINT token_shape CHECK (
 (token_format_version=0 AND refresh_revoked_at IS NOT NULL AND access_digest IS NULL
  AND refresh_digest IS NULL AND family_id IS NULL AND lookup_version IS NULL)
 OR (token_format_version=1 AND access_digest IS NOT NULL AND refresh_digest IS NOT NULL
  AND family_id IS NOT NULL AND lookup_version IS NOT NULL AND lookup_version>0
  AND organization_id IS NOT NULL AND access_token_hash LIKE 'wfenc1:%'
  AND refresh_token_hash LIKE 'wfenc1:%'));
CREATE UNIQUE INDEX oauth_access_lookup ON oauth_tokens(access_digest);
CREATE UNIQUE INDEX oauth_refresh_lookup ON oauth_tokens(refresh_digest);
CREATE INDEX oauth_family ON oauth_tokens(family_id);
