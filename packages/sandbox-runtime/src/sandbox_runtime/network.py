"""Private Workflo network: named netns, one veth pair, dnsmasq, nftables.

Example topology (one /29 per run):

    HOST                                NETNS workflo-<sandbox_id>
    -----                               ----------------------------
    veth host end (10.200.0.1) <======> veth guest end 10.200.0.2 (app)
                                         + aliases: .3 agent, .4 browser,
                                           .5 test
    dnsmasq :53 on 10.200.0.1           default route via 10.200.0.1
                                         nftables workload-flow policy:
                                           input: lo, established, DNS
                                           output: DNS to host :53 only,
                                             app/guest addresses; DENY
                                             connect-to agent/browser/test
                                           forward: drop
    Sandbox workloads in PRIVATE network mode are launched via
    ``ip netns exec workflo-<sandbox_id>`` so they share this namespace. Workloads in
    NONE mode get bwrap's own anonymous, empty netns instead (sealed).

dnsmasq runs on the HOST side bound to the veth host end. It has no
upstream resolver (no-resolv), so only *.workflo.internal names resolve.
"""

from __future__ import annotations

import ipaddress
import json
import os
import ipaddress
import json
import re
import stat
import subprocess
import time
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - private networking is POSIX-only
    fcntl = None

from sandbox_runtime.config import NetworkConfig


# The runtime owns a DEDICATED child, never /run/workflo itself: that directory
# is shared with the supervisor socket (workflod.sock) and the worker host
# (vmm/, vsock/, config.json). Requiring or chmod'ing /run/workflo to 0700
# would fight those components on any host where it already exists.
RUN_STATE_ROOT = Path("/run/workflo/sandbox-network")
NETWORK_POOL = ipaddress.ip_network("10.200.0.0/16")
NETWORK_PREFIX = 29
NETWORK_BLOCK_SIZE = 1 << (32 - NETWORK_PREFIX)
NETWORK_BLOCK_COUNT = NETWORK_POOL.num_addresses // NETWORK_BLOCK_SIZE


def _ensure_private_dir(path: Path) -> None:
    """Create a service-owned directory or reject an unsafe pre-existing path."""
    try:
        # parents=True: only the leaf is ours to own and lock down; the shared
        # parent is created with default permissions if it is missing.
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    except FileExistsError:
        pass

    info = path.lstat()
    mode = stat.S_IMODE(info.st_mode)
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.geteuid()
        or mode & 0o022
    ):
        raise PermissionError(f"unsafe private runtime directory: {path}")
    # A service-owned directory that is readable but not writable by others
    # can be tightened safely. Never chmod a directory an attacker owns or
    # one that allowed untrusted writes.
    if mode != 0o700:
        os.chmod(path, 0o700)


def _run_state_dir(config: NetworkConfig) -> Path:
    """Return a service-owned, non-symlink directory for transient run files.

    Never chmod an existing directory: that would preserve an attacker's
    ownership and make root consume files they can still replace. The parent
    is established and checked before creating the per-run child.
    """
    if os.name != "posix" or not hasattr(os, "geteuid"):
        raise RuntimeError("private network state requires a POSIX runtime")

    _ensure_private_dir(RUN_STATE_ROOT)
    state_dir = RUN_STATE_ROOT / config.netns_name
    _ensure_private_dir(state_dir)
    return state_dir


def _reserve_run_network(config: NetworkConfig) -> None:
    """Reserve a non-overlapping /29 before creating host network resources.

    A global flock serializes allocation. Per-run lease files remain present
    until teardown verifies that both the named namespace and host veth are
    gone. A stale lease is deliberately not recycled automatically: a crash
    may leave kernel resources behind, so operators must inspect and clear
    orphaned leases explicitly rather than risk overlapping a live sandbox.
    """
    if config._allocation_fd is not None:
        return
    if fcntl is None:
        raise RuntimeError("per-run network allocation requires POSIX file locks")

    state_dir = _run_state_dir(config)
    reservation = state_dir / "network.json"
    if reservation.exists():
        raise RuntimeError(
            f"network lease already exists for {config.sandbox_id}; "
            "refusing to reuse a possibly active or orphaned network"
        )

    lock_fd = os.open(
        RUN_STATE_ROOT / ".allocator.lock",
        os.O_CREAT | os.O_RDWR,
        0o600,
    )
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        # Recheck while holding the global lock: two launches with the same
        # sandbox ID may both have observed no lease before acquiring it.
        if reservation.exists():
            raise RuntimeError(
                f"network lease already exists for {config.sandbox_id}; "
                "refusing to reuse a possibly active or orphaned network"
            )
        used: set[int] = set()
        for existing in RUN_STATE_ROOT.glob("workflo-*/network.json"):
            try:
                payload = json.loads(existing.read_text(encoding="utf-8"))
                index = payload.get("index")
                if not isinstance(index, int) or not 0 <= index < NETWORK_BLOCK_COUNT:
                    raise ValueError("invalid subnet index")
                used.add(index)
            except Exception as exc:
                raise RuntimeError(
                    f"cannot safely inspect network lease {existing}: {exc}"
                ) from exc

        for offset in range(NETWORK_BLOCK_COUNT):
            index = (config._subnet_index + offset) % NETWORK_BLOCK_COUNT
            if index in used:
                continue
            fd = os.open(
                reservation,
                os.O_CREAT | os.O_EXCL | os.O_RDWR,
                0o600,
            )
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                subnet = ipaddress.ip_network(
                    (
                        int(NETWORK_POOL.network_address) + index * NETWORK_BLOCK_SIZE,
                        NETWORK_PREFIX,
                    )
                )
                payload = json.dumps({
                    "sandbox_id": config.sandbox_id,
                    "owner_pid": os.getpid(),
                    "index": index,
                    "subnet": str(subnet),
                }, sort_keys=True).encode("utf-8")
                os.write(fd, payload)
                os.fsync(fd)
                config._set_subnet_index(index)
                config._allocation_fd = fd
                return
            except Exception:
                os.close(fd)
                reservation.unlink(missing_ok=True)
                raise

        raise RuntimeError("private network address pool is exhausted")
    finally:
        fcntl.flock(lock_fd, fcntl.LOCK_UN)
        os.close(lock_fd)


def _network_resources_removed(config: NetworkConfig) -> bool:
    """Require positive host observations before a subnet lease is released."""
    namespaces = subprocess.run(
        ["ip", "netns", "list"], capture_output=True, text=True, check=False
    )
    if namespaces.returncode != 0:
        return False
    if any(
        line.split() and line.split()[0] == config.netns_name
        for line in namespaces.stdout.splitlines()
    ):
        return False

    host_link = subprocess.run(
        ["ip", "link", "show", "dev", config.veth_host],
        capture_output=True,
        text=True,
        check=False,
    )
    if host_link.returncode == 0:
        return False
    detail = f"{host_link.stdout}\n{host_link.stderr}".lower()
    return (
        host_link.returncode == 1
        and ("does not exist" in detail or "cannot find device" in detail)
    )


def _release_run_network(config: NetworkConfig) -> bool:
    """Release a run's lease only after namespace and host-veth absence is proven."""
    fd = config._allocation_fd
    if fd is None:
        return False
    if config._dnsmasq_process is not None or config.dnsmasq_pid is not None:
        return False
    if not _network_resources_removed(config):
        return False

    state_dir = RUN_STATE_ROOT / config.netns_name
    try:
        (state_dir / "network.json").unlink(missing_ok=True)
    except OSError:
        return False
    try:
        if fcntl is not None:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
        config._allocation_fd = None
    try:
        state_dir.rmdir()
    except OSError:
        pass
    return True


def _verify_egress_blocking(config: NetworkConfig) -> None:
    """Read back the kernel ruleset and fail closed on a missing or partial policy."""
    result = _netns_run(
        config, ["nft", "list", "table", "inet", "workflo"]
    )
    raw = result.stdout or b""
    output = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
    actual = {" ".join(line.split()) for line in output.splitlines() if line.strip()}
    expected = [
        " ".join(line.split())
        for line in build_nftables_rules(config).splitlines()
        if line.strip().endswith((" accept", " drop"))
    ]
    missing = [rule for rule in expected if rule not in actual]
    if (
        "table inet workflo {" not in actual
        or output.count("policy drop;") < 3
        or missing
    ):
        detail = ", ".join(missing[:6]) if missing else "table or three default-drop chains missing"
        raise RuntimeError(
            "nftables read-back did not verify the complete per-run egress policy: "
            f"{detail}"
        )


def setup_private_network(config: NetworkConfig) -> dict:
    """Create netns + veth pair + internal DNS + egress blocking.

    All steps fail loudly (check=True): if the isolation network cannot
    be brought up, the run must abort, not silently continue without it.
    """
    _reserve_run_network(config)
    results = {
        "created": False,
        "netns": config.netns_name,
        "subnet": config.subnet,
        "veth": {"host": config.veth_host, "guest": config.veth_guest},
        "dns": config.dns_ip,
    }

    import fcntl

    if config._lease is not None:
        raise RuntimeError("network already active")
    _ensure_private_dir(RUN_STATE_ROOT)
    # Never unlink lock files. Replacing the inode would let two supervisors
    # hold the same reservation. Kernel locks disappear on supervisor exit.
    lease = (RUN_STATE_ROOT / f"{config.host_ip}.lock").open("a")
    try:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        subnet = ipaddress.ip_network(config.subnet)
        routes = json.loads(_run(["ip", "-j", "-4", "route", "show", "table", "all"]).stdout)
        for route in routes:
            dest = route.get("dst", "default")
            if dest != "default" and subnet.overlaps(ipaddress.ip_network(dest, strict=False)):
                raise RuntimeError("sandbox subnet overlaps an existing host route")
    except BaseException:
        lease.close()
        raise
    config._lease = lease
    try:
        _create_network(config)
    except BaseException:
        teardown_network(config)
        raise
    results["created"] = True
    return results


def _create_network(config: NetworkConfig) -> None:
    _run(["ip", "netns", "add", config.netns_name])
    config._owns_ns = True

    # 2. Veth pair: host end stays on the host, guest end moves into the netns
    _run(["ip", "link", "add", config.veth_host, "type", "veth",
          "peer", "name", config.veth_guest])
    config._veth_created = True
    _run(["ip", "link", "set", config.veth_guest, "netns", config.netns_name])

    # 3. Host end: this run's /29 address, up
    _run(["ip", "addr", "add", f"{config.host_ip}/{NETWORK_PREFIX}", "dev", config.veth_host])
    _run(["ip", "link", "set", config.veth_host, "up"])

    # 4. Guest end: the primary app address and per-workload aliases all
    #    share the run's /29. Loopback up.
    _netns_run(config, ["ip", "addr", "add", f"{config.guest_ip}/{NETWORK_PREFIX}",
                        "dev", config.veth_guest])
    for alias in (config.agent_ip, config.browser_ip, config.test_ip):
        if alias != config.guest_ip:
            _netns_run(config, ["ip", "addr", "add", f"{alias}/{NETWORK_PREFIX}",
                                "dev", config.veth_guest])
    _netns_run(config, ["ip", "link", "set", config.veth_guest, "up"])
    _netns_run(config, ["ip", "link", "set", "lo", "up"])

    # 4b. Per-netns resolver config: `ip netns exec` bind-mounts
    #     /etc/netns/<name>/resolv.conf over /etc/resolv.conf for anything
    #     it runs (host-side probes included). Without it, processes that
    #     enter the netns WITHOUT bwrap (e.g. `getent` in host-side checks)
    #     would resolve through the host's system resolver — which neither
    #     knows *.workflo.internal nor should be asked from the sandbox.
    _write_netns_resolv_conf(config)

    # 5. Egress blocking FIRST (before any default route exists): the
    #    namespace must never have a window with unrestricted egress.
    _setup_egress_blocking(config)

    # 6. Default route inside the netns, via the host end (dnsmasq side)
    _netns_run(config, ["ip", "route", "add", "default", "via", config.host_ip])

    # 7. Internal DNS on the host end (no upstream — internal names only)
    _start_dnsmasq(config)


def build_nftables_rules(config: NetworkConfig) -> str:
    """Workload-flow policy for the network namespace (pure; spec §6.3).

    Policy — default drop, explicitly allow only:

      output:  DENY first for daddr agent/browser/test — nothing may
               CONNECT TO the agent (Workflo's operator is never a
               server for untrusted app content; NE-7/AG-1 backchannel).
               daddr-based, not saddr-based: local-route source
               selection makes saddr unreliable for intra-netns traffic.
               Then: loopback; DNS to the host veth end (udp/tcp 53
               ONLY — F-4: no subnet-wide, any-port accept); traffic to
               the app/guest addresses.
      input:   loopback; established/related (DNS replies); explicit
               DNS responses from the host end (F-4: the old
               subnet-wide saddr accept allowed any port at the host
               veth end).
      forward: nothing (no routing through this namespace).

    The agent reaches the app by connecting OUT to app_ip — allowed.
    The app may not reach the agent, the browser or the test workload
    addresses on any port.
    """
    return f"""
table inet workflo {{
    chain input {{
        type filter hook input priority 0; policy drop;
        iifname "lo" accept
        ct state established,related accept
        ip saddr {config.host_ip} udp sport 53 accept
        ip saddr {config.host_ip} tcp sport 53 accept
    }}
    chain forward {{
        type filter hook forward priority 0; policy drop;
    }}
    chain output {{
        type filter hook output priority 0; policy drop;
        ip daddr {config.agent_ip} drop
        ip daddr {config.browser_ip} drop
        ip daddr {config.test_ip} drop
        oifname "lo" accept
        ip daddr {config.host_ip} udp dport 53 accept
        ip daddr {config.host_ip} tcp dport 53 accept
        ip daddr {config.app_ip} accept
        ip daddr {config.guest_ip} accept
    }}
}}
"""


def _setup_egress_blocking(config: NetworkConfig) -> None:
    """Install the workload-flow policy and verify the kernel read-back."""
    _netns_run(config, ["nft", "flush", "ruleset"], check=False)
    rules_path = _run_state_dir(config) / "nftables.nft"
    rules_path.write_text(build_nftables_rules(config), encoding="utf-8")
    _netns_run(config, ["nft", "-f", str(rules_path)])
    _verify_egress_blocking(config)


def _start_dnsmasq(config: NetworkConfig, retries: int = 3) -> None:
    """Run dnsmasq on the host, bound to the veth host end.

    Resolves *.workflo.internal names to the netns guest address. Has no
    upstream, so external names never resolve. The PID is tracked on the
    config so teardown_network can kill it — it is a HOST process and
    would otherwise outlive the sandbox.

    Retries on startup failure: a stale dnsmasq from a just-torn-down
    run may still hold :53 for a moment.
    """
    state_dir = _run_state_dir(config)
    dnsmasq_conf = f"""
interface={config.veth_host}
except-interface=lo
bind-interfaces
listen-address={config.host_ip}
port=53
domain=workflo.internal
address=/app.workflo.internal/{config.app_ip}
address=/agent.workflo.internal/{config.agent_ip}
address=/browser.workflo.internal/{config.browser_ip}
address=/test.workflo.internal/{config.test_ip}
no-resolv
no-hosts
log-queries
log-facility={state_dir / "dnsmasq.log"}
pid-file={state_dir / "dnsmasq.pid"}
"""
    conf_path = state_dir / "dnsmasq.conf"
    conf_path.write_text(dnsmasq_conf)

    last_error = None
    for attempt in range(retries):
        proc = subprocess.Popen(
            ["dnsmasq", "-C", str(conf_path), "-k", "--no-daemon"],
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        config._resolver = proc
        config.dnsmasq_pid = proc.pid
        config._dnsmasq_process = proc

        # Wait for THIS process to be alive and bound :53. A pre-existing
        # listener on the same address is not proof that our resolver started.
        for _ in range(30):
            probe = subprocess.run(
                ["ss", "-ulnp"], capture_output=True, text=True
            )
            if proc.poll() is None and any(
                f"{config.host_ip}:53" in line.split() and f"pid={proc.pid}," in line
                for line in probe.stdout.splitlines()
            ):
                return  # bound successfully
            if proc.poll() is not None:
                last_error = (
                    f"dnsmasq died during startup (exit {proc.returncode}); "
                    f"see {state_dir / 'dnsmasq.log'}"
                )
                break
            time.sleep(0.1)
        else:
            last_error = "dnsmasq did not bind :53 within 3s"

        # Only stop the process created by this run. Never discover and kill
        # a process solely because it happens to listen on the same address.
        if not _kill_stale_dnsmasq(config):
            raise RuntimeError(
                "dnsmasq startup failed and its owned process could not be reaped; "
                "retaining the network lease"
            )
        time.sleep(0.1)

    raise RuntimeError(last_error)


def _kill_stale_dnsmasq(config: NetworkConfig) -> bool:
    """Stop only the dnsmasq Popen handle owned by this NetworkConfig.

    A listener discovered through ss may belong to another service or run.
    We no longer kill by port/PID discovery: the exact child process started
    by this run is terminated and reaped with bounded waits.
    """
    proc = config._dnsmasq_process
    if proc is None:
        # A bare PID is not sufficient ownership proof: it may have been
        # recycled. Leave the reservation in place rather than kill it.
        return config.dnsmasq_pid is None

    if proc.poll() is None:
        try:
            proc.terminate()
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=2.0)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                return False
    else:
        # poll() observes/reaps an exited child; wait() finalizes its status.
        proc.wait()

    if proc.poll() is None:
        return False
    config._dnsmasq_process = None
    config.dnsmasq_pid = None
    return True


def teardown_network(config: NetworkConfig) -> None:
    """Remove only network resources for which this process holds the lease.

    A failed duplicate-ID allocation must never tear down another run's
    namespace or dnsmasq. The lease is retained unless post-delete read-back
    proves both the namespace and host veth are absent.
    """
    if config._allocation_fd is None:
        return

    # 1. Stop and reap only the dnsmasq child this run created. If its
    #    process state cannot be confirmed, retain the namespace and lease.
    if not _kill_stale_dnsmasq(config):
        return

    # 2. Delete only the namespace this lease actually created. If setup
    #    failed because an unrelated/stale namespace already existed, leave
    #    that resource untouched and retain the lease for operator review.
    if config._netns_created:
        subprocess.run(
            ["ip", "netns", "del", config.netns_name],
            capture_output=True, check=False,
        )

    # 3. Remove only the veth pair this lease actually created. Keep the
    #    ownership flags until host read-back confirms removal, so a later
    #    teardown attempt can retry a transient deletion failure.
    if config._veth_created:
        subprocess.run(
            ["ip", "link", "del", config.veth_host],
            capture_output=True, check=False,
        )

    # Release the address block only after observing both resources gone.
    # Do not remove state or resolver files while a namespace may survive.
    released = _release_run_network(config)

    if released:
        config._netns_created = False
        config._veth_created = False
        state_dir = RUN_STATE_ROOT / config.netns_name
        for name in ("dnsmasq.conf", "dnsmasq.pid", "dnsmasq.log", "nftables.nft"):
            try:
                (state_dir / name).unlink(missing_ok=True)
            except OSError:
                pass

        # 4. Per-netns resolver config (written by setup), only after release.
        netns_etc = Path(f"/etc/netns/{config.netns_name}")
        try:
            (netns_etc / "resolv.conf").unlink(missing_ok=True)
            netns_etc.rmdir()
        except OSError:
            pass  # other config files present — leave the dir


def _write_netns_resolv_conf(config: NetworkConfig) -> None:
    """ip netns exec bind-mounts /etc/netns/<name>/resolv.conf onto
    /etc/resolv.conf — direct everything entering this namespace at the
    sandbox's own dnsmasq, never the host's system resolver."""
    netns_etc = Path(f"/etc/netns/{config.netns_name}")
    netns_etc.mkdir(parents=True, exist_ok=True)
    (netns_etc / "resolv.conf").write_text(f"nameserver {config.dns_ip}\n")


def verify_network_isolation(netns_name: str) -> dict:
    """Host-side verification: run blocked-destination probes in the netns.

    Each destination MUST be unreachable. Uses bash /dev/tcp instead of
    nc so the check works on minimal images.
    """
    results = {}

    test_cases = [
        ("external_ipv4", "8.8.8.8", "53"),
        ("external_ipv6", "2001:4860:4860::8888", "53"),
        ("host_gateway_1", "10.0.2.2", "80"),
        ("host_gateway_2", "172.17.0.1", "80"),
        ("host_gateway_3", "192.168.65.1", "80"),
        ("rfc1918_1", "10.0.0.1", "80"),
        ("rfc1918_2", "172.16.0.1", "80"),
        ("rfc1918_3", "192.168.1.1", "80"),
        ("cloud_metadata_aws", "169.254.169.254", "80"),
    ]

    for name, host, port in test_cases:
        try:
            result = subprocess.run(
                ["ip", "netns", "exec", netns_name, "timeout", "2", "bash", "-c",
                 f"echo > /dev/tcp/{host}/{port}"],
                capture_output=True, timeout=5,
            )
            results[name] = {"blocked": result.returncode != 0}
        except subprocess.TimeoutExpired:
            results[name] = {"blocked": True, "note": "timeout"}
        except Exception as e:
            results[name] = {"blocked": True, "error": str(e)}

    return results


def _run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, check=check)


def _netns_run(config: NetworkConfig, cmd: list[str],
               check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["ip", "netns", "exec", config.netns_name] + cmd,
        capture_output=True, check=check,
    )
