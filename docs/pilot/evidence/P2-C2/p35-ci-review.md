# P3.5 exact-head CI review, 2 December 2026

PR [#102](https://github.com/Kshitij-Tripathi87/workflo/pull/102), head
`f17be779c62580d669378e566dc1360826b70645`. All seven workflows completed:
five passed, two failed. Read using the GitHub connector; no checks bypassed.

- [Control Plane CI](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/46832882977/job/143294073422):
  service initialization, roles, owner bootstrap and role/policy observations
  succeeded; pytest 185 passed/one failed/zero skipped, two warnings, exit 1.
  Failure: `InvalidRequestError: Could not refresh instance` in API-key creation,
  the unchanged BL-02 production service.
- [Architecture Review](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/46832882593/job/143294073006):
  identical PostgreSQL fixture succeeded. Reported pytest gate command:
  `python -m pytest apps/control-plane/tests apps/workflo-cli/tests packages/cortex-auth/tests -q --no-header -p no:cacheprovider`.
  One BL-02 failure/375 passed/three warnings. Final failure step exits 1.
  Model analysis skipped because gates failed; not an independent security review.
- Passed: [CI](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/46832882800),
  [Security Scan](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/46832882777),
  [Workflo QA](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/46832882689),
  [Native CLI](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/46832882636),
  [linux-gate](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/46832882700).
  Namespace/development receipt jobs do not prove production KVM or signing.

Architecture artifact `validation-reports`, ID 15579903499, was downloaded and
its ZIP SHA-256 recomputed:
`87d132ac065daa48cb230efe8a0a225c1d435e4fd2626da09da3a658a7a2a881`, matching
GitHub's artifact digest. Its JSON report identifies merge-ref head
`bbca3a034e47cd1bb7b87de66520025848c6dca5`, baseline `6391996`; the associated
run head is `f17be77`. The report was read from the ZIP in memory, not executed.
The temporary signed download URL was not retained. Exact report failure tail:

```text
FAILED apps/control-plane/tests/test_postgres_rls_integration.py::test_real_postgres_forced_rls_and_api_key_auth - sqlalchemy.exc.InvalidRequestError: Could not refresh instance '<ApiKey at 0x70d29f973f10>'
1 failed, 375 passed, 3 warnings in 50.40s
```

P3.5 infrastructure is exercised; overall P3 is red. Keep #102 draft/unmerged.
BL-02 stays P5.7 pending C2, specific written C3 approval and independent review.
Repository required-check enforcement remains unverified.
