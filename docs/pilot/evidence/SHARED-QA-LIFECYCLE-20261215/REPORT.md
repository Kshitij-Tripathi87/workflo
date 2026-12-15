# Shared QA lifecycle blocker fixes

**Task:** PR #140 lifecycle findings

**Reviewed base:** `ad244d4a0867da0d1314f108a58bd1f11130e000`

**Environment:** Windows x64, CPython 3.12.10

**Status:** IMPLEMENTED_UNVERIFIED pending Linux CI and independent review
**Execution class:** Synthetic/local tests only; no Docker daemon, live runner, customer source, credential or production service used.

## Changes

- Bind the runner shutdown event to the active `LeaseSession`; the handler watcher now signals the executor cancellation event. After the executor confirms container and filesystem cleanup, shutdown records `worker_unavailable` so the control plane enters teardown, then uses the separate host credential for its cleanup acknowledgement.
- Run source materialization, snapshot staging, executor startup and execution in one `asyncio.to_thread` operation. Heartbeats and asynchronous cancellation remain runnable while Git performs blocking work; the source staging context exits before cleanup acknowledgement.
- Deliver preflight cancellation to the handler so it can acknowledge the no-workload cleanup path. Do not silently drop an admitted assignment if shutdown arrives between preflight and handling.
- Set the dispatch policy minimum timeout to 10 seconds, matching `SandboxSpec`; pass that validated value directly to the executor without clamping.
- Make the handler test lease construct the canonical `Completion` model. Correct the passing fixture to provide both complete per-test outcomes and a false truncation marker.
- Replace the lease timing test's fixed 45 ms wait with an event that waits for two confirmed heartbeats.

## Verification

| Command | Exit | Result |
|---|---:|---|
| `rtk proxy python -B -c "import sys,pytest; sys.path[:0]=['worker/src','worker/tests','packages/workflo-schema/src']; raise SystemExit(pytest.main(['-q','-p','no:cacheprovider','--basetemp=.pytest-tmp-pr140-3','worker/tests/test_pytest_handler.py','worker/tests/test_lease_session.py','packages/workflo-schema/tests/test_dispatch_completion.py','--tb=short']))` | 0 | 31 passed, 1 collection warning |
| `rtk proxy python -B -c "import sys,pytest; sys.path[:0]=['worker/src','worker/tests','packages/workflo-schema/src']; raise SystemExit(pytest.main(['-q','-p','no:cacheprovider','--basetemp=.pytest-tmp-pr140-schema','packages/workflo-schema/tests','--tb=short']))` | 0 | 335 passed, 3 collection warnings |
| `rtk proxy python -B -c "import sys,runpy; sys.path.insert(0,'packages/workflo-schema/src'); sys.argv=['export_dispatch.py','--check']; runpy.run_path('packages/workflo-schema/scripts/export_dispatch.py',run_name='__main__')"` | 0 | Generated dispatch schema is current |
| `rtk git diff --check` | 0 | No whitespace errors |
| `rtk proxy python -B -c "import sys,pytest; sys.path[:0]=['worker/src','worker/tests','apps/sandbox-executor/src','apps/worker-engine/src','packages/sandbox-runtime/src','packages/workflo-schema/src']; raise SystemExit(pytest.main(['-q','-p','no:cacheprovider','--basetemp=.pytest-tmp-pr140-worker','worker/tests','--tb=short']))` | 1 | Windows-incompatible full host suite: 43 failed, 130 passed, 4 skipped. Failures include Linux Firecracker path checks, missing `socket.AF_UNIX`, bash provisioning, and Linux-only host semantics. Run this suite on the repository's Ubuntu CI runner before accepting the change. |

Ruff formatting was applied to the five edited Python files. Ruff's configured lint rules still report pre-existing violations in `control.py` and `pytest_handler.py` (`TRY004`, `BLE001`, `S110`); none were introduced by these fixes. The GitHub worker-host Linux job remains the required full-suite result.

## Remaining acceptance

- Await current PR #140 Linux CI results on the updated head.
- Obtain independent review and human/security review for the runner shutdown and cancellation boundary.
- Run the separately authorized live development-runner qualification after the two P1 fixes pass CI.
- Browser verification, strict Firecracker/KVM, offline receipt verification and production release gates remain separate and open.
