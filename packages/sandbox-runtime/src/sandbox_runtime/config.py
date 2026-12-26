"""Configuration models for sandbox runtime."""

from __future__ import annotations

import hashlib
import ipaddress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from enum import Enum
import hashlib
import ipaddress
import re


class DepMode(str, Enum):
    PREFLIGHT_CACHE = "preflight_cache"
    VENDOR_CACHE = "vendor_cache"
    FIXTURE_MIRROR = "fixture_mirror"
    USER_APPROVED = "user_approved"


class NetworkMode(str, Enum):
    NONE = "none"
    PRIVATE = "private"


class WorkloadType(str, Enum):
    APP = "app"
    TEST = "test"
    AGENT = "agent"
    BROWSER = "browser"
    EVIDENCE = "evidence"


@dataclass
class BwrapConfig:
    sandbox_id: str
    workload_type: WorkloadType
    readonly_root: Path
    workspace_dir: Path
    evidence_dir: Path
    tmp_dir: Path
    home_dir: Path
    memory_mb: int = 2048
    cpu_cores: float = 2.0
    pids_max: int = 256
    network_mode: NetworkMode = NetworkMode.NONE
    veth_peer: Optional[str] = None
    seccomp_profile: Optional[Path] = None
    drop_caps: list[str] = field(default_factory=lambda: [
        "CAP_SYS_ADMIN", "CAP_SYS_RESOURCE", "CAP_DAC_OVERRIDE",
        "CAP_SYS_PTRACE", "CAP_SYS_MODULE", "CAP_SYS_RAWIO",
        "CAP_SYS_PACCT", "CAP_SYS_NICE", "CAP_MKNOD",
        "CAP_AUDIT_WRITE", "CAP_AUDIT_CONTROL", "CAP_MAC_OVERRIDE",
        "CAP_MAC_ADMIN", "CAP_SYSLOG", "CAP_WAKE_ALARM",
        "CAP_BLOCK_SUSPEND", "CAP_BPF", "CAP_CHECKPOINT_RESTORE",
        "CAP_PERFMON",
    ])
    keep_caps: list[str] = field(default_factory=lambda: [
        "CAP_CHOWN", "CAP_DAC_READ_SEARCH", "CAP_FOWNER",
        "CAP_FSETID", "CAP_KILL", "CAP_SETGID", "CAP_SETUID",
        "CAP_SETPCAP", "CAP_NET_BIND_SERVICE",
    ])
    uid_map: str = "0 100000 65536"
    gid_map: str = "0 100000 65536"
    # Landlock (spec §5). Non-empty landlock_rules turns ON the in-sandbox
    # pre-exec wrapper: run_bwrap writes the rules JSON, RO-binds
    # landlock_exec.py + the rules, and wraps the command with it.
    landlock_rules: list[dict] = field(default_factory=list)
    # Fail-closed policy when Landlock cannot be applied:
    #   hardened   -> the workload must not exec (exit 125 in-sandbox;
    #                 the supervisor also refuses up front on unsupported
    #                 kernels)
    #   compatible -> exec continues; the receipt records reduced isolation
    # Never silently downgrade either way.
    landlock_mode: str = "compatible"
    command: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    workdir: str = "/workspace"
    # resolv.conf to bind over /etc/resolv.conf (PRIVATE network mode).
    # None = leave the rootfs default (no DNS in NONE mode anyway).
    resolv_conf: Optional[Path] = None
    # Named network namespace to join (PRIVATE network mode). The sandbox
    # is launched via `ip netns exec <netns>` and --unshare-net is omitted.
    # None = sealed anonymous netns (--unshare-net).
    netns: Optional[str] = None
    # cgroup.procs file to join BEFORE exec. bwrap's launcher forks the
    # sandbox child at startup — attaching the launcher PID after spawn
    # would leave the child OUTSIDE the cgroup and no limit would apply.
    # Joining via a shell wrapper before exec puts the whole tree inside.
    cgroup_procs: Optional[Path] = None
    # The sealed development test path never inherits host environment or
    # terminal input and mounts the pinned workspace read-only.
    sealed_test: bool = False


@dataclass
class CgroupConfig:
    sandbox_id: str
    memory_mb: int = 2048
    cpu_cores: float = 2.0
    pids_max: int = 256
    io_weight: int = 100
    cgroup_root: Path = Path("/sys/fs/cgroup")


@dataclass
class NetworkConfig:
    """Private network topology allocated exclusively to one sandbox run.

    A run owns one /29 from the private 10.200.0.0/16 pool. The first
    allocation is deterministic from sandbox_id for reproducible plans;
    setup_private_network reserves a collision-free block under a host lock
    before creating interfaces. Workload aliases share the guest veth but
    remain distinct destinations for nftables policy.
    """

    sandbox_id: str
    subnet: str = field(init=False)
    host_ip: str = field(init=False)
    guest_ip: str = field(init=False)
    app_ip: str = field(init=False)
    agent_ip: str = field(init=False)
    browser_ip: str = field(init=False)
    test_ip: str = field(init=False)
    dns_ip: str = field(init=False)
    dnsmasq_pid: Optional[int] = None
    _dnsmasq_process: Optional[object] = field(default=None, init=False, repr=False, compare=False)
    _subnet_index: int = field(default=0, init=False, repr=False, compare=False)
    _allocation_fd: Optional[int] = field(default=None, init=False, repr=False, compare=False)
    _netns_created: bool = field(default=False, init=False, repr=False, compare=False)
    _veth_created: bool = field(default=False, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        digest = hashlib.sha256(self.sandbox_id.encode("utf-8")).digest()
        self._set_subnet_index(int.from_bytes(digest[:4], "big") % 8192)

    def _set_subnet_index(self, index: int) -> None:
        if not 0 <= index < 8192:
            raise ValueError("network subnet index is outside the private pool")
        base = int(ipaddress.ip_address("10.200.0.0")) + index * 8
        subnet = ipaddress.ip_network((base, 29))
        self._subnet_index = index
        self.subnet = str(subnet)
        self.host_ip = str(subnet[1])
        self.guest_ip = str(subnet[2])
        self.app_ip = self.guest_ip
        self.agent_ip = str(subnet[3])
        self.browser_ip = str(subnet[4])
        self.test_ip = str(subnet[5])
        self.dns_ip = self.host_ip

    @property
    def netns_name(self) -> str:
        return f"workflo-{self.sandbox_id}"

    @property
    def veth_host(self) -> str:
        # Link names are keyed by the selected subnet index, not a truncated
        # run ID: common ID prefixes must not collide across independent runs.
        # Linux IFNAMSIZ is 16 incl. NUL -> 15 usable chars.
        # "wf-" (3) + 10 + "-h"/"-g" (2) = 15.
        return f"wf-{self._tag}-h"

    @property
    def veth_guest(self) -> str:
        return f"wf-{self._tag}-g"
        return f"wf{self._subnet_index:04x}-h"

    @property
    def veth_guest(self) -> str:
        return f"wf{self._subnet_index:04x}-g"


@dataclass
class RootfsConfig:
    sandbox_id: str
    base_image: Path
    workspace_src: Path
    evidence_src: Path
    tmp_src: Path
    home_src: Path
    readonly: bool = True


@dataclass
class SnapshotConfig:
    repo_path: Path
    sandbox_id: str
    # Destination for the snapshot copy. None = snapshot in place (the
    # source already IS a run-local clone). When set, included files are
    # COPIED here and the manifest is written here — the source repo is
    # never mutated.
    dest_dir: Optional[Path] = None
    include_untracked: list[str] = field(default_factory=list)
    secret_patterns: list[str] = field(default_factory=lambda: [
        ".env", ".env.*", "*.pem", "*.key", "*.crt", "*.p12", "*.pfx",
        "id_rsa*", "id_ed25519*", "id_ecdsa*", "*.ppk",
        ".ssh/", ".aws/", ".config/gcloud/", ".azure/", ".kube/",
        "*.env", "*.secret", "*.token", "*credential*", "*password*",
        ".npmrc", ".dockercfg", ".docker/config.json",
        "git-credentials", ".git-credentials",
    ])


@dataclass
class DepConfig:
    mode: DepMode = DepMode.PREFLIGHT_CACHE
    repo_path: Path = Path(".")
    cache_dir: Path = Path(".workflo/cache")
    lockfile: Optional[str] = None


@dataclass
class RunConfig:
    sandbox_id: str
    repo_url: Optional[str] = None
    repo_path: Optional[Path] = None
    commit_sha: Optional[str] = None
    probe_groups: list[str] = field(default_factory=lambda: ["surface", "security"])
    runtime_image: Path = Path("/opt/workflo/workflo-worker")
    memory_mb: int = 2048
    cpu_cores: float = 2.0
    timeout_seconds: int = 600
    dep_mode: DepMode = DepMode.PREFLIGHT_CACHE
    evidence_dir: Path = Path(".workflo/runs")
    policy_path: Optional[Path] = None
    start_command: Optional[str] = None
    port: Optional[int] = None
    # Set by the Supervisor once isolation is created: workloads join
    # this cgroup so resource limits actually apply to them.
    cgroup_path: Optional[Path] = None
    # Host-assigned per-run network endpoints, populated by Supervisor after
    # the network lease is reserved. Workloads must not assume a shared subnet.
    network_dns_ip: Optional[str] = None
    network_app_ip: Optional[str] = None
    # True = run the agent in LLM-planner mode (batch-driven by the
    # host-side planner through the plan/observations file protocol).
    # Falls back to task-spec mode when no LLM endpoint is reachable.
    agent_planner: bool = False
    # Security posture for the whole run (spec §5.3): "hardened" refuses to
    # run when an enforcement mechanism (Landlock, cgroup attach) cannot be
    # applied; "compatible" proceeds and records reduced isolation in the
    # receipt. The default keeps current behavior; hardened mode is the
    # Phase 6 release posture.
    security_mode: str = "compatible"
    # Set by the Supervisor after the host-side Landlock ABI probe: True
    # means workloads spawn with the in-sandbox Landlock wrapper.
    landlock_requested: bool = False
    # The user's natural-language testing mission ("Test authentication and
    # checkout"). Reaches the hosted model only as bounded, secret-redacted
    # text via the planner; recorded verbatim in the receipt's agent
    # activity so a reviewer sees exactly what the agent was asked to do.
    mission: Optional[str] = None


@dataclass
class FileManifestEntry:
    path: str
    mode: str
    size: int
    sha256: str


@dataclass
class SnapshotResult:
    tree_sha256: str
    files: int
    total_bytes: int
    manifest: list[FileManifestEntry]
    excluded: list[str]
    secret_exclusion_report: list[str]


@dataclass
class DepResult:
    mode: DepMode
    network_policy: str
    lockfile_sha256: Optional[str]
    cache_manifest_sha256: Optional[str]
    resolved: bool


@dataclass
class ProbeResult:
    name: str
    passed: bool
    detail: str
    severity: str = "critical"


@dataclass
class RunResult:
    sandbox_id: str
    success: bool
    receipt_path: Optional[Path] = None
    error: Optional[str] = None
    lifecycle_events: list[dict] = field(default_factory=list)
    # Unsigned receipt payload — a SignedReceipt-compatible dict built by the
    # supervisor from verified run state (run report, teardown proof, canary,
    # evidence binding). The caller (CLI / daemon) holds the Ed25519 keypair
    # and signs this payload: the private key never enters the supervisor.
    receipt_payload: Optional[dict] = None
    # Root directory of this run's evidence bundle (hash-chained ledger +
    # manifest). Survives teardown — it backs the receipt.
    evidence_dir: Optional[Path] = None
    # True only if post-teardown verification confirmed every sandbox
    # resource (processes, cgroup, netns, writable dirs) is gone.
    teardown_verified: bool = False
    elapsed_seconds: float = 0.0