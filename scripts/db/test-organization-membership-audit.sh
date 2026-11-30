#!/usr/bin/env bash
set -euo pipefail

: "${DATABASE_URL:?DATABASE_URL must point to the disposable PostgreSQL audit-test database}"

ROOT="$(git rev-parse --show-toplevel)"
AUDIT="$ROOT/apps/control-plane/db/audits/organization_membership_backfill_preflight.sql"
FIXTURE="$ROOT/apps/control-plane/db/audits/test_fixtures/legacy_membership_schema.sql"
REPORT="$(mktemp)"
trap 'rm -f "$REPORT"' EXIT

psql "$DATABASE_URL" -X -v ON_ERROR_STOP=1 -q -f "$FIXTURE"

before="$(psql "$DATABASE_URL" -X -A -t -v ON_ERROR_STOP=1 -c \
  "SELECT (SELECT COUNT(*) FROM organizations)::text || '|' || (SELECT COUNT(*) FROM projects)::text || '|' || (SELECT COUNT(*) FROM users)::text")"

psql "$DATABASE_URL" -X -A -t -F '|' -v ON_ERROR_STOP=1 -f "$AUDIT" > "$REPORT"

grep -Fq 'MULTIPLE_LINKED_USERS_REQUIRE_OWNER_REVIEW' "$REPORT"
grep -Fq 'ONE_LINKED_USER_REQUIRES_OWNER_REVIEW' "$REPORT"
grep -Fq 'NO_LINKED_USERS' "$REPORT"

# Four users: one without an organization, one linked user without a default
# project, and one cross-organization default-project link.
grep -Fq '4|1|0|1|1' "$REPORT"

after="$(psql "$DATABASE_URL" -X -A -t -v ON_ERROR_STOP=1 -c \
  "SELECT (SELECT COUNT(*) FROM organizations)::text || '|' || (SELECT COUNT(*) FROM projects)::text || '|' || (SELECT COUNT(*) FROM users)::text")"

test "$before" = "$after"
test "$before" = "3|2|4"

echo "Organization-membership audit SQL: PASS (synthetic schema only; no data written)"
