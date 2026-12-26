# Sandbox network lease recovery

This runbook applies to the namespace sandbox runtime's per-run IPv4 leases.

The allocator stores leases below:

`/run/workflo/sandbox-network/workflo-<sandbox-id>/network.json`

The host-wide allocator lock is `/run/workflo/sandbox-network/.allocator.lock`.
Each lease assigns one `/29` from `10.200.0.0/16`; the index in the
JSON record determines the veth names:

- host end: `wf<index-as-four-lowercase-hex-digits>-h`
- guest end: `wf<index-as-four-lowercase-hex-digits>-g`

The runtime intentionally does not reclaim a lease simply because its owner
process is gone. A crash can leave a namespace, veth or dnsmasq process behind.
Reusing the subnet before proving those resources are absent could cause
cross-run traffic or terminate another workload's resolver.

## Safety rules

1. Pause new sandbox dispatch and stop the relevant Workflo supervisor/worker
   processes gracefully before manual recovery.
2. Do not reclaim a lease while a run using its sandbox ID may still be active.
3. Never kill a process merely because it listens on the lease's IP address.
   Verify its command line identifies the exact per-run dnsmasq configuration.
4. Never remove a lease when namespace/link inspection fails or returns an
   ambiguous result. Leave it reserved and escalate to the host operator.
5. Do not delete `.allocator.lock`. It is the stable serialization point used
   by concurrent allocators.

## Inspect a lease

Run as the Workflo service account or an authorized host administrator:

```bash
set -eu
STATE=/run/workflo/sandbox-network
LEASE_DIR="$STATE/workflo-<sandbox-id>"
cat "$LEASE_DIR/network.json"
```

Read `sandbox_id`, `index` and `subnet` from the record. Derive the
interface names using the four-digit lowercase hexadecimal representation of
`index`, then inspect the exact namespace and host link:

```bash
ip netns list
ip link show dev wf<index>-h
ss -ulpn
```

Replace the placeholders with the exact values; do not use a broad
`grep | kill` pipeline. Check the configured DNS process using both its
per-run PID file and command line:

```bash
cat "$LEASE_DIR/dnsmasq.pid"
tr '\0' ' ' < "/proc/<pid>/cmdline"
```

The command line must refer to
`$LEASE_DIR/dnsmasq.conf`. Also confirm that its listener (if present) is
bound to the lease's `host_ip` on UDP/TCP port 53. A PID file or matching
port by itself is not sufficient evidence of process ownership.

## Recover after a confirmed crash

Only after new dispatch is paused and the operator has established that the
run is abandoned:

1. Stop the exact dnsmasq child only after checking that its `/proc/<pid>/cmdline`
   still identifies this lease's `dnsmasq.conf`. Send TERM first; use KILL
   only after rechecking the same process identity and confirming it did not
   exit. Do not trust a stale PID without that recheck.
2. If the namespace exists, inspect its processes and ruleset. Confirm no
   workload remains, then remove the exact `workflo-<sandbox-id>` namespace.
3. If the host veth exists, remove only the exact host interface derived from
   this lease. Re-run `ip netns list` and `ip link show` to prove both
   resources are absent.
4. Confirm no dnsmasq process remains with this lease's config file open or
   command line, and confirm the lease IP is no longer bound by that process.
5. Only after all observations succeed, remove the per-run
   `/etc/netns/workflo-<sandbox-id>/resolv.conf`, then the lease's
   `network.json` and remaining files under its own state directory. Do not
   remove files for another run.
6. Keep the global `.allocator.lock` file in place. A subsequent run can now
   allocate the released subnet.

The runtime's normal teardown follows the same principle: it retains the
lease and ownership state unless namespace and host-veth absence can be
positively observed. If any command fails, the host cannot be queried, the
dnsmasq identity is uncertain, or an unexpected resource is present, **stop
and leave the lease reserved**.

## Post-recovery checks

Before resuming dispatch:

- Verify the exact namespace and host-veth names are absent.
- Verify the dnsmasq process/configuration for the abandoned run is absent.
- Verify its per-netns resolver file and lease state were removed only after
  resource absence was proven.
- Check all remaining `network.json` records for unique subnet and index
  values.
- Start one sandbox, verify its nftables table with
  `ip netns exec <namespace> nft list table inet workflo`, then run two
  independent sandboxes concurrently and verify both runs and teardown.

This is a manual recovery procedure, not an automatic stale-lease janitor.
Automated reclamation should not be enabled until host-side process identity,
namespace ownership, network-link ownership and crash recovery have their own
security review and integration tests.
