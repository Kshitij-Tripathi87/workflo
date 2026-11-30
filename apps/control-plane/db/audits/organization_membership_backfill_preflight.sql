-- Workflo organization-membership backfill preflight.
-- READ ONLY: this query does not assign owners or write membership rows.
-- Run against a restored copy of the immediately previous production schema
-- before preparing or applying the membership migration.
--
-- Expected legacy columns are taken from the current baseline:
-- organizations(id, name), users(id, org_id, project_id), projects(id, org_id).
-- If the target pre-migration schema differs, stop and adapt this report to
-- that exact schema before running it. Never infer an owner from this output.

BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY;

-- Report 1: each organization and every legacy user association.
-- linked_user_ids is evidence of association only, NOT an owner selection.
SELECT
    o.id AS organization_id,
    o.name AS organization_name,
    COUNT(u.id)::bigint AS linked_user_count,
    COALESCE(
        ARRAY_AGG(u.id::text ORDER BY u.id) FILTER (WHERE u.id IS NOT NULL),
        ARRAY[]::text[]
    ) AS linked_user_ids,
    (
        SELECT COUNT(*)::bigint
        FROM projects p
        WHERE p.org_id = o.id
    ) AS project_count,
    COUNT(u.id) FILTER (
        WHERE u.id IS NOT NULL AND u.project_id IS NULL
    )::bigint AS users_without_default_project,
    COUNT(u.id) FILTER (
        WHERE u.id IS NOT NULL
          AND u.project_id IS NOT NULL
          AND NOT EXISTS (
              SELECT 1
              FROM projects p
              WHERE p.id = u.project_id
                AND p.org_id = o.id
          )
    )::bigint AS users_with_missing_or_cross_org_default_project,
    CASE
        WHEN COUNT(u.id) = 0 THEN 'NO_LINKED_USERS'
        WHEN COUNT(u.id) = 1 THEN 'ONE_LINKED_USER_REQUIRES_OWNER_REVIEW'
        ELSE 'MULTIPLE_LINKED_USERS_REQUIRE_OWNER_REVIEW'
    END AS owner_review_classification,
    NULL::varchar AS approved_owner_user_id
FROM organizations o
LEFT JOIN users u ON u.org_id = o.id
GROUP BY o.id, o.name
ORDER BY o.id;

-- Report 2: users with missing organization association or an invalid default
-- project link. These cases must be resolved before membership authorization.
SELECT
    COUNT(*)::bigint AS total_users,
    COUNT(*) FILTER (WHERE u.org_id IS NULL)::bigint AS users_without_org,
    COUNT(*) FILTER (
        WHERE u.org_id IS NOT NULL AND o.id IS NULL
    )::bigint AS users_with_missing_org_reference,
    COUNT(*) FILTER (
        WHERE u.org_id IS NOT NULL AND u.project_id IS NULL
    )::bigint AS users_without_default_project,
    COUNT(*) FILTER (
        WHERE u.project_id IS NOT NULL
          AND (
              p.id IS NULL
              OR (u.org_id IS NOT NULL AND p.org_id <> u.org_id)
          )
    )::bigint AS users_with_missing_or_cross_org_project
FROM users u
LEFT JOIN organizations o ON o.id = u.org_id
LEFT JOIN projects p ON p.id = u.project_id;

-- Report 3: organization counts that make the owner-review workload explicit.
SELECT
    COUNT(*)::bigint AS total_organizations,
    COUNT(*) FILTER (
        WHERE NOT EXISTS (
            SELECT 1 FROM users u WHERE u.org_id = o.id
        )
    )::bigint AS organizations_without_linked_users,
    COUNT(*) FILTER (
        WHERE (
            SELECT COUNT(*) FROM users u WHERE u.org_id = o.id
        ) = 1
    )::bigint AS organizations_with_one_linked_user_still_requiring_review,
    COUNT(*) FILTER (
        WHERE (
            SELECT COUNT(*) FROM users u WHERE u.org_id = o.id
        ) > 1
    )::bigint AS organizations_with_multiple_linked_users_requiring_review
FROM organizations o;

ROLLBACK;
