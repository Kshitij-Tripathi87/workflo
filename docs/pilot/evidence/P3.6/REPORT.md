# P3.6 foundation scanning and source inventory

Task [#105](https://github.com/Kshitij-Tripathi87/workflo/issues/105), frozen base
`f17be779c62580d669378e566dc1360826b70645`; branch `impl/p3-scans`.
PILOT-012 foundation-only authorization. **IMPLEMENTED / LOCAL_TOOL_TESTED;
findings remain OPEN and CI/independent acceptance pending. P3 is not green.**

## Scope and implementation

Adds an independent three-job workflow and five scoped scanner files; existing
security gates, production source and dependency/lockfiles are unchanged. No
credential rotation, suppressions, vulnerability fixes or donor integration.
Original checkout/AGENTS and accepted P1/CI09/P3.5 evidence remain untouched.

Official pinned Linux amd64 tools: Gitleaks 8.30.1, OSV Scanner 2.7.1, Syft
1.57.2. Official release API asset digests were read over HTTPS on 2026-12-02;
installer rehashes archives/cached bytes and checks executable versions. Binary
hashes are retained in `results/installed-tool-identities.log`. This establishes
observed publisher URL/digest identity, not independent signature/provenance review.
No root install, curl-pipe-shell or repository build/dependency execution occurs.

Gitleaks scans HEAD history with full redaction and neutral built-in-rule config,
empty ignore file and inline allows disabled. Only redacted reports are retained.
OSV scans an export of committed source with resolution/call analysis disabled;
public package coordinates go to the advisory service, never source/credential
contents. It does not prove complete coverage of unpinned Python environments.
Independent jobs retain ordinary nonzero finding/error exits; no result is
converted to green by xfail/continue-on-error or an ignored-vulnerability baseline.

## Actual commands and results

`RUN.py` records command/cwd/UTC/selected environment overrides/actual exits in
`commands.log`, with nested scanner invocations/exits in `results/**/commands.jsonl`.
Initial tool installation also completed exit 0; the retained tool phase rechecks
cached artifacts/versions without redownloading. The first regression run passed
three cases per scanner. Final regression adds malformed-input coverage:

| Check | Observed result | Actual exit |
| --- | --- | --- |
| Secret clean fixture | No finding | 0 |
| Deliberate synthetic GitHub-format token | Detected; value absent from retained output/report | 1 |
| Secret scanner unavailable | Fails explicitly | 1 |
| Dependency clean minimist 1.2.8 fixture | No advisory finding at observation time | 0 |
| Deliberate vulnerable minimist 0.0.8 fixture | Actual advisory findings | 1 |
| Malformed package lock | Parser/no-package failure | 128 |
| Dependency scanner unavailable | Fails explicitly | 1 |
| Final regression harnesses | **3 secret + 4 dependency cases passed; zero skipped** | 0 each |
| Repository history scan at f17be77 | **17 pattern findings**; 16 generic-api-key, one curl-auth-header | 1 |
| Repository dependency scan at f17be77 | **21 vulnerable package occurrences** in supported inputs; see public advisory IDs in finding-summary.json | 1 |
| Source SBOM generation | Three inventories with source identities and declared/unresolved coverage | 0 |
| Ruff 0.17.5 final scoped check, no cache | Passed | 0 |

Pattern findings are not a determination that credentials are live. Values are
redacted; classification/remediation remains open. Do not print underlying
secrets, send them to a model, or suppress findings to manufacture green CI.
Dependency counts are occurrences across manifests, not unique advisories or
production exploitability. No dependency was upgraded in this task.

The initial Ruff check reported seven style/explicit-check findings. Safe import/
UTC fixes left one unused timezone import, which was removed; final check passed.
These style-only edits and the added malformed fixture do not alter finding exits.

## SBOM coverage honesty

The first Syft-only source run returned zero cataloged packages in all three
components. That result is retained under `actual-sbom/`, not promoted as complete
dependency coverage. The pinned Syft Python cataloger reads requirements/lockfiles
and setup.py, not PEP 621 pyproject declarations. The final generator overlays
direct runtime requirements from the committed pyproject files using tomllib:
runner **2**, guest engine **12**, each explicitly `declared-unresolved`, without
fabricating installed versions. CLI has no external module dependencies and only
its source identity. Cataloged package counts remain zero, separately reported.

Final inventories and hashes: `results/sbom-final/coverage.json`; exact scanned
revision f17be77. Build/optional extras, transitive resolution, native binary/Go
stdlib artifact identity, Firecracker/jailer, guest kernel/rootfs and OS packages
remain absent. Final artifact-bound SBOMs are required in later build/release
phases. The declared overlay is inventory metadata, not an executed environment
or schema/runtime contract implementation.

## Verification and remaining gates

`CHECK.py` verifies packet coverage/hashes, six source identities, unchanged
accepted evidence and an exact changed-path allowlist. New terminal ANSI/trailing
padding is normalized before hashing, preserving findings/counts/exits. Original
scanner JSON documents and byte-hashed SBOMs are not rewritten by sealing.
Bounded credential-pattern checks are additional hygiene, not security acceptance.

Exact-head CI must confirm regression success, genuine red finding gates, SBOM
artifacts and existing gates. GitHub branch-protection required-check enforcement
is separately unverified. BL-02 remains P5.7, blocked by C2 plus specific written
C3 approval and independent review. P3 remains red/incomplete; P2/C2 ratification,
Go provenance/frozen dependencies, scripts and compatible-mode cgroup follow-ups
remain open. No production security, real-KVM, signing, M1 or release acceptance.
