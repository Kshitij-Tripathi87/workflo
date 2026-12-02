# P2/C2 reconciliation evidence

Task [#103](https://github.com/Kshitij-Tripathi87/workflo/issues/103), frozen base
`0670bbb85c39b3fb3092e8cd1f4fde3b2df2b6f3`. DOCUMENT_REVIEW only. No production,
test, workflow, schema, ADR, V1 snapshot or original-checkout file changed.

The [decision packet](../../contracts/C2-DECISION-PACKET.md) proposes twenty
owner decisions and explicit ADR amendments. ADR-0015–0020 retain Proposed
status; neither C2 ratification nor C3/P5/donor authorization is granted here.

`COLLECT.py` reads exact Git objects, without checking out or executing donor
code. `source-identities.json` records 34 source identities at the frozen base
and PR #78/#96/#97 heads. `source-excerpts.txt` contains selected numbered
source lines, not full files. Three changed-path lists document donor scope.
`commands.log` records each successful Git invocation, cwd, UTC and exit code.
The initial wrong outbox filename and its corrected collection attempt are
disclosed in `collection-notes.log`; no source was missing after locating the
actual `run_service.py` path. Donor test results were not reproduced or accepted.

Source review found conflicts beyond endpoint naming: #96 and #97 both use
Go 1.23/lowercase module casing and an unencrypted file-only credential store;
both admit queued runs without attempts/outbox; their concurrency fixture
disables RLS and substitutes auth. #78 retains the current Go foundation and
uses an OS vault but calls the other OAuth family. Proposed reuse is selective
and requires a later exact-file integration approval.

Additional contract issues are made explicit: ASCII-key/integer bounds and
legacy hash preservation; assignment digest-string signing versus draft byte
signing; DSSE signing input and isolated validator custody; assignment V2 naming
collision; five finding categories described as four; pending/incomplete CLI
outcomes versus trust failure; preserving existing preview/doctor JSON.

`CHECK.py` verifies source bytes against Git objects, unchanged baseline inputs,
document links/status markers, exact changed-path allowlist and packet hashes.
It performs a bounded credential-pattern check, not a full security scan. No
runtime/contract conformance tests are claimed. Executable golden fixtures and
schema/OpenAPI changes follow an approved semantic contract and separate task.

`p35-ci-review.md` retains the concurrent P3.5 checkpoint review. No known red
gate is bypassed; P3 remains incomplete. No signing, runner enforcement, real KVM,
M1 or release acceptance is implied. The Go provenance discrepancy and compatible-
mode cgroup attachment finding remain open follow-ups.
