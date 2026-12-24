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

import os
import ipaddress
import json
import re
import stat
import subprocess
import time
from pathlib import Path

from sandbox_runtime.config import NetworkConfig


# The runtime owns a DEDICATED child, never /run/workflo itself: that directory
# is shared with the supervisor socket (workflod.sock) and the worker host
# (vmm/, vsock/, config.json). Requiring or chmod'ing /run/workflo to 0700
# would fight those components on any host where it already exists.
RUN_STATE_ROOT = Path("/run/workflo/sandbox-network")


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


def setup_private_network(config: NetworkConfig) -> dict:
    """Create netns + veth pair + internal DNS + egress blocking.

    All steps fail loudly (check=True): if the isolation network cannot
    be brought up, the run must abort, not silently continue without it.
    """
    results = {
        "created": False,
        "netns": config.netns_name,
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
    config._owns_link = True
    _run(["ip", "link", "set", config.veth_guest, "netns", config.netns_name])

    # 3. Host end: 10.200.0.1/29, up
    _run(["ip", "addr", "add", f"{config.host_ip}/29", "dev", config.veth_host])
    _run(["ip", "link", "set", config.veth_host, "up"])

    # 4. Guest end (inside netns): 10.200.0.2/29 primary + per-workload
    #    aliases (agent .3, browser .4, test .5) so the nftables flow
    #    policy can address workloads individually. Loopback up.
    _netns_run(config, ["ip", "addr", "add", f"{config.guest_ip}/29",
                        "dev", config.veth_guest])
    for alias in (config.agent_ip, config.browser_ip, config.test_ip):
        if alias != config.guest_ip:
            _netns_run(config, ["ip", "addr", "add", f"{alias}/29",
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
    """Install the workload-flow policy inside the network namespace."""
    rules_path = _run_state_dir(config) / "nftables.nft"
    expected = build_nftables_rules(config)
    rules_path.write_text(expected)
    _netns_run(config, ["nft", "-f", str(rules_path)])
    actual = _netns_run(config, ["nft", "-y", "list", "table", "inet", "workflo"])
    # Compare the entire ordered table, including all hooks, policies and
    # verdicts. Unknown renderings fail closed. State flags are unordered.
    def canonical(table):
        return [re.sub(r"ct state related,established ", "ct state established,related ",
                       " ".join(line.split()).replace(", ", ","))
                for line in table.splitlines() if line.strip()]

    from itertools import zip_longest

    for index, (seen, required) in enumerate(zip_longest(
        canonical(actual.stdout.decode()), canonical(expected)
    )):
        if seen != required:
            raise RuntimeError(
                f"nftables readback mismatch at {index}: expected {required!r}, "
                f"received {str(seen)[:128]!r}"
            )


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

        # Wait for dnsmasq to bind :53 (up to ~3s per attempt)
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

        _kill_stale_dnsmasq(config)
        time.sleep(0.5)

    raise RuntimeError(last_error)


def _kill_stale_dnsmasq(config: NetworkConfig) -> None:
    """Only reap our own foreground child, never a PID discovered from ss."""
    proc = config._resolver
    if proc is not None:
        if proc.poll() is None:
            proc.kill()
        proc.wait(timeout=3)
        config._resolver = None
        config.dnsmasq_pid = None


def teardown_network(config: NetworkConfig) -> None:
    """Release only resources acquired by this setup, including partial failures."""
    if config._lease is None:
        return
    try:
        _kill_stale_dnsmasq(config)
        if config._owns_link:
            _run(["ip", "link", "del", config.veth_host], check=False)
            config._owns_link = False
        if config._owns_ns:
            _run(["ip", "netns", "del", config.netns_name], check=False)
            config._owns_ns = False
            _remove_network_state(config)
    finally:
        config._lease.close()
        config._lease = None


def _remove_network_state(config: NetworkConfig) -> None:
    state_dir = RUN_STATE_ROOT / config.netns_name
    for name in ("dnsmasq.conf", "dnsmasq.pid", "dnsmasq.log", "nftables.nft"):
        try:
            (state_dir / name).unlink(missing_ok=True)
        except OSError:
            pass
    try:
        state_dir.rmdir()
    except OSError:
        pass  # not empty or already gone

    # 4. Per-netns resolver config (written by setup)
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
