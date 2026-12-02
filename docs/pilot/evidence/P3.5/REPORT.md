# P3.5 — mandatory PostgreSQL CI, known BL-02 remains red

Task: [#101](https://github.com/Kshitij-Tripathi87/workflo/issues/101).
Frozen base: `0670bbb85c39b3fb3092e8cd1f4fde3b2df2b6f3`; branch `impl/p3-postgres`.
Owner authorization: foundation-only P3, PILOT-012. Single writer: Codex CLI
agent. Status: **IMPLEMENTED; LOCAL_INTEGRATION_TESTED WITH KNOWN FAILURE**.
This is not a green P3 exit, independent acceptance, production security, KVM,
M1 or release acceptance.

## Scope

Only the control-plane and Architecture Review workflows, the existing PostgreSQL integration test, a
test-only SQL fixture, this evidence and scoped task-status documents change.
No production service, transaction helper, RLS SQL, migration, auth/API/runner
source or donor implementation is patched. Accepted P1 and CI-09 evidence remain
unchanged. BL-02 remains P5.7, blocked by C2 ratification and specific written C3
owner authorization followed by independent review. No red required check may
be merged into main, and P3 must not be called fully green while BL-02 remains.

## Implementation

- The existing workflow provisions official PostgreSQL **16.16**, pinned to the
  observed multi-platform registry digest in `results/image.json`. Registry
  requests use public pull authorization without logging its token. This proves
  observed registry identity over HTTPS, not release-signature provenance.
- Bootstrap uses separate NOSUPERUSER/NOBYPASSRLS `workflo_owner` and
  `workflo_runtime` roles. Owner-created tables grant runtime DML through scoped
  default privileges. Production schema bootstrap and FORCE RLS SQL are reused
  unchanged. The image's own psql client is used through Docker exec, avoiding
  reliance on an unspecified runner client. Credentials are public, ephemeral
  CI fixtures, never production credentials.
- The existing PostgreSQL extra is installed with asyncpg 0.32.0, matching the
  observed baseline driver. Other Python dependencies are not claimed frozen;
  full lock/provenance work remains P3.1. The workflow self-triggers on its own
  edits and on relevant schema/utils changes.
- CI without its PostgreSQL URL now fails. Local optional no-URL execution still
  skips explicitly. With a database, the test checks the nine actual policy
  identities instead of its stale count of eight, then runs the original
  service-level assertions with RLS enabled. No auth substitute, RLS disablement,
  xfail or continue-on-error is introduced.

## Actual observations

`commands.log` records exact commands, cwd, selected environment overrides and
actual process exits. Native local PostgreSQL is 16.16; Python 3.11 and resolved
dependencies are identified by version/freeze logs. Local execution uses a fresh
native Linux cluster with SCRAM authentication; CI uses the pinned container.
Local initdb locale/encoding and build identity are retained in logs rather than
asserted identical to the image. Local synthetic clusters are stopped; their data
is outside Git and is not production retention/teardown acceptance.

| Check | Observed result | Actual exit |
| --- | --- | --- |
| Base test at 0670bbb, CI=true, URL absent | 1 skipped: previous false coverage | 0 |
| Changed test, CI=true, URL absent | 1 failed, explicit mandatory-URL message | 1 |
| Changed test, local optional mode, URL absent | 1 skipped; no RLS claim | 0 |
| Fixture provisioning/schema bootstrap/role-policy queries | Succeeded | 0 each |
| Full control-plane suite with real runtime PostgreSQL | **185 passed, 1 failed, zero skipped, 3 warnings** | **1** |
| Stopped database with URL still configured | 1 failed, ConnectionRefusedError | 1 |
| Test PostgreSQL stop | Succeeded | 0 |
| Linux Ruff module attempt | Module unavailable; retained setup failure | 1 |
| Windows Ruff 0.17.5, no cache, final full check | Passed after import ordering/unused-binding cleanup | 0 |

The full suite reaches `ApiKeyService.create_key()` and fails with
`InvalidRequestError: Could not refresh instance`: **BL-02**, not the stale policy
count. Role evidence confirms runtime is neither superuser nor BYPASSRLS; all
seven protected tables are owner-held with RLS and FORCE RLS enabled; all nine
policy identities are present. The later authentication/cross-tenant assertions
are not completed because BL-02 stops the test. This does not prove authenticated
HTTP API isolation. The retained warnings include an SQLite fixture thread
shutdown warning; it was not suppressed or repaired in this task.

The evidence orchestrator itself exits **1** after the known failing suite.
It diagnoses the failure but does not rewrite it into a successful expected-
failure test. CI invokes ordinary pytest directly and must likewise stay red.
Imports and an unused local binding were lint-cleaned after the local run;
exact-head CI must confirm the final source and container execution.

## Integrity, review and remaining authority

New terminal captures redact local path prefixes and normalize ANSI/display
whitespace before hashing, retaining commands, messages, counts and exits.
JUnit traceback trailing padding is also removed before hashing; test names,
attributes, messages and failure counts are retained. `SHA256SUMS` covers this
entire packet except itself. Source hashes identify the
four changed workflow/test/fixture files; production-unchanged hashes are checked
against base 0670bbb. Verification also checks accepted P1 and CI-09 artifacts
against their committed manifests. No original source diff is copied into evidence.

GitHub required-check/branch-protection enforcement remains separately unverified;
a non-skipping, fail-closed workflow is not proof of repository settings. Publish
as a draft and inspect the exact-head red job to establish that CI fails for
BL-02 rather than setup or image failure. Independent review and owner decisions
remain separate. No merge, production repair, donor integration, KVM installation
or original-checkout reconciliation is authorized.

## First-head CI and configuration reconciliation

At `1155d5844003eac5eddb77383598ed34cf6d7445`, Control Plane CI run
46829129858/job 143281527735 provisioned the pinned service, roles and schema
successfully. It reported **185 passed, 1 failed, zero skipped**, two warnings,
exit 1 at the same BL-02 refresh. Selected raw log lines and links/identities are
retained in `results/first-head-ci.log`.

Architecture Review run 46829129856/job 143281527665 also invokes this suite,
but lacked PostgreSQL configuration and failed its pytest gate. Issue #101's
allowlist was expanded to `validate.yml` before editing. It now provisions the
identical service, runtime URL, driver, owner bootstrap and policy evidence.
`RECONCILE_CI.py` records that edit. Its report upload/final failure behavior is
unchanged; the known defect must stay visible. New exact-head CI is pending.
