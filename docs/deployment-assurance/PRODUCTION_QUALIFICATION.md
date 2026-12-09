# Authoritative production qualification boundary

Owner-confirmed boundary, 9 December 2026. Completed local checks remain accepted;
production gates are independent acceptance requirements.

| Area | Current status | Acceptance requirement |
| --- | --- | --- |
| Local deployment workflow/integration | **QUALIFIED locally** | Retain the existing `905b9b4` evidence. |
| Local resilience | **PASSED: 8 scenarios** | Retain `d50a938` and the preserved attempts; do not repeat the passed campaign as a prerequisite. |
| 1. Real Firecracker/KVM execution and isolation | **OPEN — qualifying host unavailable** | Dedicated approved Linux x86_64/KVM host; approved pinned binaries and signed guest artifacts; authenticated boot; adversarial isolation/resource tests and independent teardown; Gate B with no required skips. |
| 2. Production signing custody, availability and administrator separation | **OPEN** | Customer-controlled production identity, independently distributed public anchor, availability/recovery and administrator separation demonstrated. Existing local customer Vault is preserved. |
| 3. Credentials for independently deployed customer workers | **OPEN** | Enrolled, scoped, revocable worker credentials and a customer data-plane protocol without control-plane database credentials. |
| 4. Enforced network isolation and enterprise TLS trust | **OPEN** | Actual default-deny guest egress/namespace enforcement and enterprise certificate distribution/verification, with negative evidence. |
| Production readiness declaration | **NOT QUALIFIED** | All four production gates satisfied and reviewed. |

The [local workflow record](M1_REPAIRED_REHEARSAL.md) and
[resilience record](M1_LOCAL_RESILIENCE.md) are completed evidence, not outstanding
blockers. This record does not downgrade or replace them.

## Firecracker/KVM work performed

Actual preflight ran on the existing Ubuntu WSL host as both root and the
dedicated `m1-worker` identity. Hardware virtualization is exposed: root passed
KVM API version 12 and created/closed a real KVM VM descriptor. **No guest or
Firecracker VMM was started.**

- Root diagnostic: KVM usable, but nested WSL cannot qualify this host.
- `m1-worker`: `/dev/kvm` is not read/write-accessible to that service identity.
- Firecracker and jailer are absent. No approved binary digest configuration or
  signed guest kernel/rootfs has been supplied to this preflight.
- cgroups v2, nftables, iproute2 and vhost-vsock are present. Their presence is
  not resource enforcement, network isolation or teardown evidence.
- The owner confirmed that no separate dedicated Linux/KVM host is available.

Both actual probes exited **2 (BLOCKED)**, with `gate_b=NOT_RUN` and
`production_qualified=false`:
[root facts](evidence/production-kvm-20261209/root-preflight.json),
[runner facts](evidence/production-kvm-20261209/m1-worker-preflight.json).
Capacity/health fields inherited from the admission probe are not a capacity or
host-health qualification; disk capacity is unmeasured (the legacy probe reports 0).

The existing [host requirements](../pilot/KVM-TEST-HOST-REQUIREMENTS.md) explicitly
exclude nested WSL from `REAL_KVM_TESTED`. That boundary was not weakened to turn
the successful low-level KVM diagnostic into a production pass.

## Production admission hardening

`worker/src/workflo_worker_host/admission.py` now:

1. Opens the actual KVM device, requires API version 12 and successful VM creation,
   and closes both descriptors. Permission bits alone no longer imply usable KVM.
2. Rejects nested WSL kernels even when KVM works.
3. Enforces the current M1 x86_64 host requirement.

No guest code runs during the probe, no fallback backend was added, and assignment
or capability wire schemas did not change. This is admission hardening, not proof
that all production admission requirements are implemented.

The new `scripts/linux/kvm_host_preflight.py` records prerequisites without changing
KVM permissions, firewall/cgroup state, keys or cloud resources. It accepts separately
approved binary hashes and never emits a Gate B or production-qualified result.

Linux admission/manager/slice regressions: **50 passed, 0 skipped**.
[JUnit](evidence/production-kvm-20261209/linux-admission-regression.xml).
These include mocked lifecycle tests; they do not establish isolation. The initial
Windows invocation produced 24 passes and 26 failures because these tests use POSIX
paths and Unix sockets. It is retained separately as an unsupported-platform attempt:
[Windows report](evidence/production-kvm-20261209/windows-attempt.xml).
Production checks were not relaxed for Windows. Ruff and `git diff --check` passed.

Hosted regression confirmation on `66f89116899759d24fa146d68dfade80215de3c1`
also passed: [Worker Engine CI](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48242988253)
and [Control Plane CI](https://github.com/Kshitij-Tripathi87/workflo/actions/runs/48242988160).
[Selected actual logs](evidence/production-kvm-20261209/hosted-ci.json) retain
test counts and skipped cases. These hosted regressions do not close Gate B.

## Gate B implementation and access still required

A host alone will not close this gate. The current Gate B seed test is not the full
production acceptance suite: it allows an unsigned fixture assignment, runs the
jailer as UID 0 and derives version pins from the probed executables. The current
manager explicitly creates no per-sandbox cgroup or network namespace. Its absence
checks cannot demonstrate enforcement of resources it never created.

Before claiming production isolation, complete the accepted
[Gate B criteria](../implementation/PHASE_B_MICROVM_WORKER_GATE_B_PLAN.md#7-gate-b-acceptance-criteria):
independently approved executable hashes and versions; signed guest artifact
provenance; non-root jailed execution; authenticated attempt-bound guest handshake;
real cgroup/netns enforcement; cross-VM and forbidden-access tests; exhaustion/crash
tests; independent teardown and quarantine. The hardware-gated seed test was not
run and no skipped test was credited as a pass.

**Access needed:** an existing dedicated native Linux x86_64 host at zero additional
cost, with at least the CPU/RAM/disk specified in the host requirements, a dedicated
runner account with read/write KVM access, and narrowly authorized setup permissions
for jailer, cgroups, namespaces, nftables and vsock. Supply an SSH alias/non-secret
connection reference only; leave private SSH keys in the credential store. A local
native Linux installation on existing hardware can be considered, but this task
does not authorize repartitioning disks, rebooting the workstation or changing its
boot configuration. No paid cloud host will be provisioned.

A read-only local feasibility check found no installed Hyper-V PowerShell module,
`New-VM`/`Get-VM` commands, QEMU system binary or VirtualBox CLI. The Windows
machine reports a hypervisor and approximately 16 GB physical RAM. No local VM
was created and no virtualization feature, boot setting or disk layout was changed.

Receipt/assignment/image trust roles must remain separately approved. No customer
receipt key was substituted, exported, regenerated or accessed by this work. Vault
was not started. Production signing qualification remains gate 2.

## Reproduction

On an authorized prepared Linux host, run the preflight as the intended service
identity using the worker environment and separately approved hashes:

```bash
python scripts/linux/kvm_host_preflight.py \
  --firecracker-sha256 APPROVED_EXECUTABLE_SHA256 \
  --jailer-sha256 APPROVED_EXECUTABLE_SHA256
```

`PATH` must resolve the approved absolute binary locations. Exit 0 means only
prerequisites observed; it is never production acceptance. Exit 2 means blocked.
Use `record_kvm_preflight.py` only for the documented local diagnostic environment;
it refuses to overwrite existing evidence and expects that WSL remains blocked.

No local deployment/resilience workflow was rerun. Prior evidence remains intact,
no signing material was read and cloud resources created remain **zero**.
