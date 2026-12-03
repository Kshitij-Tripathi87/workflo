# P3.1/P3.2 — frozen CI kit and reproducible foundation commands

Task [#107](https://github.com/Kshitij-Tripathi87/workflo/issues/107), frozen base
`5804391ea0f798ba7eff385c3ea023e3cc98bc21`, isolated branch `impl/p3-repro`.
PILOT-012 foundation-only authorization. **IMPLEMENTED / LOCAL_TESTED WITH
KNOWN RED GATES. Exact-head CI and independent acceptance pending.**

## Scope

Changes fifteen foundation source/configuration files and scoped status/evidence:
Makefile, three shell wrappers, eight foundation files, and the control-plane,
Architecture Review and native-CLI workflows. No product runtime/API/auth/RLS/
runner/receipt code, canonical schema, ADR status, Go module, pnpm lockfile or
donor implementation changes. No privileged runtime/KVM/browser installation.
Original checkout/AGENTS and earlier evidence packets remain preserved.

## Frozen setup

The Linux amd64 CI kit pins CPython **3.11.18** and all external wheel hashes,
retaining every observed P3.5 dependency version. The resolver reports 67 packages;
the installed freeze contains **66 external pinned distributions and fourteen
editable local projects**. These are distinct observations, not a universal
platform/deployment inventory. Build tools are setuptools84.2.1, wheel0.48.0 and
pip26.3. Additional gate dependencies are newly observed frozen versions, not
reconstructed historical evidence or vulnerability remediation.

Fresh setup installs verified public wheels, then local projects with
`--no-deps --no-build-isolation`; `pip check` and retained-P3.5-pin checks succeed.
Repeat setup produces an identical package freeze (hash in environment-repeat.json).
Fourteen source pyproject hashes and the P3.5 pin record are checked before setup.
The three affected workflows use this shared setup and the exact Python patch.

Final-settings lock generation repeats byte-identically:
`412011884cd148b415aa5bf384d81234a25d57dc8498c9521383c4d62a587b5e`.
The earlier differing comparison changed interpreter-resolution settings; it is
retained as such, not called reproducible. Generation now uses the existing
interpreter and `--no-python-downloads`. Initial resolver download and the wrong
pnpm PATH attempt are disclosed in setup-notes.log.

Observed local tools: Python3.11.18, **Node26.13.1**, pnpm9.12.0, uv0.13.8,
Go1.25.5. Existing workspace CI uses Node22. Node runtime harmonization and
adjacent/production dependency environments are not claimed complete here.

## Go provenance observation

The cached official Go1.25.5 Linux amd64 archive matches the SHA256 published
in the official go.dev index:
`9e9b755d63b36acf30c12a9a3fc379243714c1c6d3dd72861da637f336ebb35b`.
Every one of **14,500 installed files** matches the archive; exact inventory
verification also rejects missing/unexpected files. The executable reports
go1.25.5 linux/amd64 with GOTOOLCHAIN=local. A deliberately bad archive fails.

This is fresh development-installation byte identity. It does not authenticate
PILOT-003/004's historical go-bin wheel, establish release provenance or accept
the security of this compiler version. No Go version/module upgrade occurs.

## Meaningful checks and actual exits

The placeholder baseline now executes foundation checks and records each command,
cwd, selected environment, actual exit and report location. Shell/Make wrappers
propagate failures. Bootstrap no longer creates a secrets directory. The first
pnpm install exposed the existing npm shim's unfrozen Python engine postinstall;
final bootstrap uses `--frozen-lockfile --ignore-scripts` and succeeds without
that lifecycle hook. The initial isolated side effect/log is retained, not a
claim that the first install was fully frozen. Existing package installer source
is unchanged. Actual TS/CI09 tests remain mandatory.

| Observation | Actual result / exit |
| --- | --- |
| Bad wheel hash | pip download fails, exit1 |
| Bad Go archive hash | verifier fails, exit1 |
| Missing pnpm through root Make target | child127; root Make exit2 |
| Shell check wrapper with missing interpreter | Make/shell exit2 |
| Missing PostgreSQL URL through root target | pytest1; root Make exit2, not skipped |
| Initial full baseline schema export/tests | export0; **312 passed**, tests0 |
| Python CLI | **148 passed**, exit0 |
| Worker host | **143 passed / 3 skipped**, exit0; skips are not real-KVM proof |
| Guest engine / gateway | **204 passed / 2 passed**, each exit0 |
| Control plane with fresh PostgreSQL roles/schema | **185 passed / 1 BL-02 failure / zero skipped**, pytest1 |
| Go formatting/race tests/vet/three cross-builds | each exit0; development binary hashes retained, not release artifacts |
| Full Make baseline / test PostgreSQL stop | Make2; pg_ctl0 |
| Direct CI09 process regressions | 15 cases pass, exit0 |
| Scoped Ruff0.17.5, no cache | exit0 after import/unused-import fixes |

Warnings are retained, including pytest-asyncio fixture-scope deprecations; no
warning suppression or RLS/auth substitution. The real service still fails at
the unchanged BL-02 post-commit refresh. P5.7 remains blocked by C2 and specific
written C3 authorization followed by independent review.

## Cache and readiness qualification

The first full baseline reused **seven cached TS tasks**. Its cached test output
is not new TS execution. Before changing the driver, its exact bytes were saved
in baseline-run-source.py.txt. The installed Turbo2.11.7 README/run reference
were read; final baseline defaults to documented TURBO_FORCE=true, and check/
test-ts support FRESH=1. A separate final-driver fresh TS run has **zero cached
tasks** and visibly fails: executor **14 passed / 1 failed**, startup-crash case
expected CRASHED but received READY_TIMEOUT. Root pnpm exits1 and Make exits2.
The subsequent actual CI09 regression still passes fifteen cases, exit0.

That assertion also appears in the retained P1 baseline; no production/test
assertion was changed to hide it. Separately, prior head5804391's GitHub workspace
job143395670437 fails the daemon case at line116 (CRASHED rather than READY).
Both remain OPEN readiness findings; their common cause is not established.
Node-version/host differences and cached passes do not close them. Do not retry
to manufacture acceptance, weaken timeouts/assertions or patch frozen execution
source under this setup contract. A bounded test-first diagnostic task is needed.

Thus the final observation is composite: the first complete Python/Go/real-PG
baseline plus final-driver uncached TS evidence. It is not represented as one
all-green run of the final driver. Final-driver changes affect TS cache forcing
and environment metadata; Python/Go commands and production source are unchanged.

## CI and evidence review

The concurrent scanner CI at head5804391 is reviewed in
scan-ci-artifact-review.json. All three artifact ZIP hashes match GitHub's
digests; actual counts are 17 redacted pattern findings and 21 vulnerable package
occurrences. Source inventory differs by environment: CI cataloged two CLI
components while local source inventory had zero; runner/guest overlays retain
2/12 explicitly unresolved declarations. No complete runtime/image or byte-
reproducible SBOM claim. Parent scan/PG/readiness gates remain red.

RUN.py logs exact commands/exits per phase. Early PATH labels said pnpm/bin;
the corrected actual executable is pnpm/node_modules/.bin and is explicit in
driver summaries. The Windows Ruff and artifact-inspection commands are recorded
separately. Temporary signed artifact URLs are deleted and never retained as
Git evidence. No matched credential values are displayed.

CHECK.py audits package/lock/Go/result identities, seals new terminal-format
normalization (ANSI/trailing padding only), verifies all source/artifact hashes
and changed-path scope, then verifies committed bytes. Earlier P1/CI09/P3.5/P3.6
packets remain byte-identical; old source identities describe their own commits,
not an assertion that authorized new workflow changes never occurred.

P3 is incomplete/red: BL-02, readiness findings and scan findings remain visible.
C2 proposal #104 is unratified. Historical provenance, compatible-mode cgroup
attachment and real-KVM enforcement remain explicit follow-ups. No production
security, signer, M1, release, merge or original-checkout reconciliation acceptance.
