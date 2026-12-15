# P3 local source acquisition and planning register

14 December 2026 · LOCAL_INTEGRATION · Production NO-GO

The planning baseline is [draft #139](https://github.com/Kshitij-Tripathi87/workflo/pull/139) at `9bc1c74fd09a58d2e364275d503b8af1888f1cf0`. Both drafts depend on #131 at `5d40f7cc3b822db8101bf6d0ffa3d100ef0433bb`. Implementation continues on #138, branch `pilot/shared-qa-journey`, clean base `b7150e8ff72e52be2485f757de2a409bf739253d`. No merge or deployment.

## Using the [task register](../../QA-TASKS.csv)

The seven P0 bullets have local IDs P0.1 through P0.7. The remaining 160 IDs come from the plan. Dependencies are proposed prerequisites for accepting a phase, so independent work can proceed concurrently in the schedule. Feature IDs reflect the traceability index at phase level. Each row identifies a regression scope, with narrower selections for P3. A case may appear in multiple scopes. No row implies case execution, approval or release authorization.

The register covers 22 features, 18 phases and 259 distinct test IDs. It excludes 23 fixture IDs from acceptance totals. The master plan P1 references CON-011 through CON-020 and EVD-009 through EVD-010 beyond the catalogue. Resolve those 12 references before freezing G0. No cases were invented. The register uses the catalogue as the authority for case IDs.

Fetch the planning objects without changing branches. Run from the repository root.

```bash
git fetch origin docs/workflo-a-z-product-plan-20261214
python scripts/qa_task_index.py | cmp - docs/pilot/QA-TASKS.csv
python -m pytest -q scripts/test_qa_task_index.py --tb=short
```

## First QA delivery order

| Stage | Packages | Minimum evidence before advancing |
|---|---|---|
| Establish identity | P1.3–1.5, P2.4–2.7, P3.1–3.8 | Bind tenant, repository, SHA and policy. Reconcile assignment authenticity and source provenance. Run G1 and G2, including private source revocation. |
| Attach the host | P4.3–4.10, P5.1–5.12 | Proof of claim and renewal during staging, signed assignment verification, stop and independent host cleanup. G3 and G4 require authorized infrastructure. |
| Execute existing tests | P6.1–6.8, P7.1–7.5 | Run FX-001 through FX-006 plus active cancellation. Reconcile JUnit, exit status and artifact bytes before a QA verdict. Stop on missing evidence or teardown. |
| Compare clients | P12.7–12.8, P13.1, P7.6–7.10 | Compare the same run and evidence in both directions. Independently verify receipts. No promotion from queued or simulated outcomes. |
| Extend orchestration | P8.1–8.12 then P9.1–9.8 | Require typed handoffs, grant checks, budget accounting, revocation and crash recovery before specialist parallelism. Validate existing Decision and Intelligence against canonical outputs. |

## Change and limits

P3.3–P3.6 and P6.2, F-02, NFR-01/02/06. Only the sandbox runtime pinned source module, its tests and the runner-control integration test changed in the code commit. No change to API, database, credentials, executor or release branches. Revert the source commit independently if incompatible and disable staging pending retest.

The new staging helper consumes a preflighted assignment and an operator-configured local Git root. It rejects a mismatched repository or policy, an expired claim and nested worktree selection. It uses tracked objects, excludes configured secret patterns and rejects links and recognized LFS pointers. Listing output is capped at 1 MiB, directory depth at 32, included files at 512 and bytes at 16 MiB. The private copy is removed on normal exit or exception. This assumes a trusted local object database and private parent directory. Filtering cannot guarantee secret removal. Process death cleanup and Git subprocess resource isolation remain unqualified.

The integration test uses real Git and PostgreSQL, a simulated enrolled runner and a test callback. The branch moved after admission. A dirty working file and an untracked file remained outside the snapshot. The callback observed the original committed bytes and cleaned up. This is partial evidence for SRC-002/003/008/009/010/011/012. No customer runner daemon invokes this helper yet. No remote fetch, private installation token, guest execution, independent teardown or receipt was tested. Independent source custody review and infrastructure ownership remain pending.

## Reproduction and results

Linux x86_64, CPython 3.12.16, Git 2.56.1, activated launcher environment and PYTHONPATH from [the shared client report](REPORT.md). Separate suites. Counts are pytest cases, independent of catalogue coverage. All four commands emitted dependency warnings.

| Commit | Command | Exit | Pass | Fail | Skip |
|---|---|---:|---:|---:|---:|
| 62cc8edc586c72392fdac5143cc91e06efb3e520 | `bash scripts/local_mission_tests.sh tests` | 0 | 275 | 0 | 0 |
| 62cc8edc586c72392fdac5143cc91e06efb3e520 | `python -m pytest -q packages/sandbox-runtime/tests --tb=short -rs` | 0 | 337 | 0 | 34 |
| 62cc8edc586c72392fdac5143cc91e06efb3e520 | `python -m pytest -q apps/worker-engine/tests/test_agent_tools.py apps/worker-engine/tests/test_mission.py --tb=short` | 0 | 57 | 0 | 0 |
| 254847acc0cd12be97e48a4cc9bb5d91cfd1af2a | `python -m pytest -q scripts/test_qa_task_index.py --tb=short` | 0 | 5 | 0 | 0 |

The source suite skipped 33 namespace cases requiring root and one Linux seccomp case covered separately. On the base plus initial tests, `python -m pytest -q packages/sandbox-runtime/tests/test_pinned_source.py --tb=short` exited 1 with 7 passed, 4 failed and 0 skipped. On the final working source it exited 0 with 21 passed, 0 failed and 0 skipped, included in the regression count. On the register commit, regeneration matched exactly and Ruff passed on all changed Python files. Docker startup and strict KVM qualification are BLOCKED. Remaining catalogue cases have no new acceptance disposition in this report.
