# D-AUTH-2 authorization acceptance cases

Use the [M1 authorization contract](M1-INTERFACE-DRAFT.md#3b-d-auth-2--m1-user-and-operator-authorization) as the source for routes, scopes, and denial precedence. This matrix defines integration cases for the new router. Existing OAuth, V1 and PostgreSQL tests exercise its prerequisites. Record those results separately from `/v2` endpoint acceptance.

Create two synthetic personal projects A and B, each with its own owner, runner, pool, enrollment, run, attempt, receipt and evidence. Use genuine device credentials bound to each user. Use a non-owner, non-superuser, non-BYPASSRLS database role and a connection pool. Run each route's allow case with its exact scopes, including an explicit operator scope where applicable. Freeze time for expiry tests and assert that rejected mutations create no run, outbox, enrollment, cancellation or artifact access record.

| Case | Exercise | Expected result |
|---|---|---|
| AUTH-01 | Missing bearer, API-key-only, opaque refresh credential, browser or other-client token, runner credential, and enrollment token on a user route | `401 UNAUTHENTICATED`; no resource lookup. |
| AUTH-02 | Wrong signature, issuer, audience, client, or token ID; missing persisted token; signed and stored identity or project disagree | `401 UNAUTHENTICATED`. A valid API key alongside an invalid bearer does not change the result. |
| AUTH-03 | Live signed token with expired DB record, expired signed token with live DB record, the exact 15-minute boundary, and browser/device grants issued in the same second | `401` at the earlier expiry. Browser and device tokens have distinct identities. Device revocation denies the next device request even with an active browser session. |
| AUTH-04 | Each route with one required scope removed, including either scope on the evidence route | `403 FORBIDDEN`, with the same envelope for known and unknown IDs. Identity-only scopes grant no resource access. |
| AUTH-05 | Scope exists only in signed claims or only in the persisted grant | `403` for a route requiring that scope. The intersection is authoritative. |
| AUTH-06 | Owners A and B call `/v2/me` and list projects | Each sees only the current personal project and its own effective scopes. |
| AUTH-07 | A submits a run to B, or uses B's runner or pool with A's project ID | Uniform `404 RESOURCE_NOT_FOUND`. No admission, outbox entry or idempotency reservation. |
| AUTH-08 | A reads or cancels B's run or accesses B's receipt/evidence, including a real storage key or attempt ID | Same status and error body as an unknown resource after ignoring the correlation ID. No artifact URL or state change. |
| AUTH-09 | A and B reuse the same idempotency key and each replays it with the same body | Independent records by actor/project. Each sees only its original response. A denied or revoked request cannot replay a previously allowed response. |
| AUTH-10 | Owner without the operator scope, user with the scope but without current owner authority, and V1 API key with `admin` | User tokens receive `403`; the API key receives `401`. No enrollment token or runner mutation. |
| AUTH-11 | Ordinary login, omitted scopes, explicit operator consent for A, then A attempts to manage B's enrollments or runners | Ordinary and omitted scopes contain no operator grant. Explicit consent grants owner access in A. Other-project requests return `404`. |
| AUTH-12 | Refresh a valid session, retry its previous refresh token, race simultaneous refreshes, expire the original 30-day deadline, and revoke the session | Rotation atomically retires the old pair. At most one refresh succeeds. Reuse revokes the family. The absolute deadline survives rotation. The CLI retries an initial `401` once with the original idempotency key and never refreshes on `403` or `404`. |
| AUTH-13 | Alternate A, B and no-principal transactions on reused database connections, including a rollback and a follow-up transaction after commit | Rows and mutations remain project-scoped. With no transaction context, tenant rows are invisible. |
| AUTH-14 | Invoke a future tool or MCP action with the user's token, then with a missing scope, foreign project, or tool-selected operator role | Apply the same route authorization, project binding and audit rules. The tool supplies no privilege or project binding. |
