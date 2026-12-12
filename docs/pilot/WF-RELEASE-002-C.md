# WF-002-C | Shared workspace contract

Branch pilot/release-002-c, based on pilot/release-002-b at 71ae098b5c5c1985d6aa40b328996db9813322c4. Preserve the A and B drafts. Changes are limited to apps/dashboard, the existing control-plane workspace and dispatch routers and tests, CI checks, the preview download index and pilot evidence. No new queue, role hierarchy, agent features or release.

## C0 decision record

Owner ratified the effective B endpoint permissions on 12 December 2026. No broader privileges were approved. Invitation targets are existing account UUIDs, delivered in-app, expiring after 48 hours. An admin cannot invite or remove an admin. Owner membership is protected.

| Role | Project scope | Members, invitations issued, grants, audit | Submit runs | Pin dispatch policy |
|---|---|---|---|---|
| Owner | Organization | Manage | No | Yes |
| Admin | Organization | Manage | No | Yes |
| Lead | Assigned | No | No | No |
| Developer | Assigned | No | Yes | No |
| Reviewer | Assigned | No | No | No |

A reserves policies.manage for Lead. The B dispatch policy is a distinct immutable project configuration using projects.manage. Keep its existing check and expose no Lead editing controls until reviewed. No account discovery or email. Every caller can inspect their own memberships and eligible invitations.

## Browser boundary

Use a same-origin Next.js handler with an opaque, short-lived HttpOnly, SameSite=Strict cookie and a server-held access credential. Require Secure in deployment. Do not persist credentials in web storage, page data, query strings or logs. Limit upstream operations explicitly. Reject cross-origin mutations before forwarding. Disable caching, redirects and automatic write retries. Clear state on expiry or logout. Revalidate scope on every request. Never infer organization identity from a project selector. Keep the legacy /voice API-key session separate.

## Additive reads

All use the existing workspace bearer scope. Return 401 for invalid identity, 403 for insufficient permission, 404 for unavailable workspace/project, 422 for invalid arguments. Do not expose token fields or arbitrary upstream errors.

| GET | Authorization and JSON |
|---|---|
| /v1/workspaces/{org}/invitations | members.manage. Array of Pending with id, user_id, org_id, role, expires_at. Active outgoing only. |
| /v1/workspaces/{org}/projects/{project}/members | projects.manage and project in org. Array of Membership with user_id, org_id, role for explicit grants. |
| /v2/projects/{project}/policy?org=… | projects.read and project scope. Return digest and pinned policy or null when missing. |
| /v2/runs?org=…&project=…&limit=20&offset=0 | projects.read and project scope. Limit 1–50. Newest first with ID tie-breaker. Return items with id, status, attempt_id, attempt_number, state, commit, started_at and has_more on the envelope. Only runner.dispatch jobs. |

Use existing A membership, inbox, accept, cancel, roster, remove, project create, grant, revoke and audit endpoints. B admission uses a stable idempotency key per logical request. Read the current pinned policy instead of asking developers to copy digests. Show admitted and awaiting runner separately from actual execution. Render event time, type and attempt from B lookup. No inferred QA success or trust.

## Navigation and acceptance

| Route | Data and guards |
|---|---|
| / | Sign-in or workspace overview with project activity |
| /projects | Visible projects and details. Management only for Owner/Admin |
| /members | Roster, outgoing invitations and membership actions for Owner/Admin |
| /runs | Scoped history, state filters, submission and selected run timeline |
| /audit | Owner/Admin organization events |
| /settings | Account UUID, memberships, invitation inbox and logout |

Show loading, unavailable, empty and permission-denied states separately. Clear selections and invalidate outstanding reads on account, organization and project changes. No previous organization data during loading. Check direct navigation, refresh, revocation, expiry, logout, delayed responses and denied API calls. Use real PostgreSQL, a non-owner role and real browser flows before C acceptance. Independent review required for auth and tenant boundaries.
