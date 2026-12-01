# Authorized KVM Test Host — Requirements (D-10)

**Status:** TRACKED PREREQUISITE. Real VM-isolation acceptance (Gate B, master plan P8) and the first full pilot run (M1, P10) remain **BLOCKED** until a host meeting these requirements is provided and authorized by the product owner.

## 1. Purpose

Run the Firecracker/KVM Gate B suite and the M1 end-to-end acceptance tests on real hardware virtualization. Results from this host may be classified `REAL_KVM_TESTED`; results from nested WSL2, Docker, bwrap or namespaces may not.

## 2. Hardware and platform

| Requirement | Minimum | Notes |
|---|---|---|
| Architecture | x86_64 | ARM64 is out of scope for M1 |
| Virtualization | Intel VT-x or AMD-V exposed to the OS; `/dev/kvm` present and read/write for the runner user | Bare metal preferred; a cloud VM is acceptable only with supported nested or bare-metal KVM, recorded as such |
| CPU / RAM / disk | 4 cores, 8 GB RAM, 50 GB free SSD | More allows concurrent-VM isolation tests |
| OS | Linux with cgroups v2 (unified), nftables, vsock (`vhost_vsock` module), kernel ≥ 5.10 | Ubuntu 22.04/24.04 LTS or Debian 12 recommended |
| Network | Outbound HTTPS to GitHub and the test control plane; no inbound exposure beyond SSH | Firewall SSH to known source addresses |

## 3. Access and credentials

- SSH access with a **dedicated test key** created for this purpose, never reused from any production or personal system.
- A dedicated non-root runner user; privileged steps (installing Firecracker/jailer, creating cgroups/netns) performed through documented, minimal `sudo` rules.
- **No production data, customer source, production signing keys, production database credentials or shared production credentials** on the host.
- Test signing keys and test GitHub credentials are generated specifically for this host and can be revoked independently.
- The owner records who holds access and how to revoke it.

## 4. Software to be installed by task P8.1 (not before)

- Firecracker and jailer from official releases, verified against published checksums; versions and SHA-256 recorded.
- Guest kernel and rootfs built by the reproducible pipeline (P8.2), digests recorded.
- Python toolchain for the `worker/` runner; PostgreSQL client for integration.

## 5. Operating rules

- The host is dedicated to Workflo testing; no unrelated workloads during Gate B runs.
- Every run records host OS, kernel, CPU model, Firecracker/jailer digests, guest image digests, commit SHA and full command logs.
- Failed teardown → host quarantined until recovery is verified.
- The host can be wiped and reprovisioned at any time; nothing on it is the only copy of evidence.

## 6. Owner checklist to unblock P8

- [ ] Host provisioned meeting §2
- [ ] Dedicated SSH key and runner user created (§3)
- [ ] Written confirmation: no production data or shared credentials (§3)
- [ ] Access details shared through a channel that does not place private keys in agent or model context
- [ ] Revocation procedure recorded
