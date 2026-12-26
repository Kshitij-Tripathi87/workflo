"""Tests for sandbox-runtime config models."""

import ipaddress
from pathlib import Path

from sandbox_runtime.config import (
    BwrapConfig,
    NetworkConfig,
    RunConfig,
    DepMode,
    NetworkMode,
    WorkloadType,
)


def test_bwrap_config_defaults():
    config = BwrapConfig(
        sandbox_id="test-123",
        workload_type=WorkloadType.TEST,
        readonly_root=Path("/opt/workflo/rootfs"),
        workspace_dir=Path("/tmp/workspace"),
        evidence_dir=Path("/tmp/evidence"),
        tmp_dir=Path("/tmp/tmp"),
        home_dir=Path("/tmp/home"),
    )

    assert config.memory_mb == 2048
    assert config.cpu_cores == 2.0
    assert config.network_mode == NetworkMode.NONE
    assert "CAP_SYS_ADMIN" in config.drop_caps
    assert "CAP_CHOWN" in config.keep_caps


def test_run_config():
    config = RunConfig(
        sandbox_id="test-456",
        repo_url="https://github.com/test/repo.git",
        probe_groups=["surface", "security"],
    )

    assert config.memory_mb == 2048
    assert config.dep_mode == DepMode.PREFLIGHT_CACHE
    assert "surface" in config.probe_groups
    assert config.network_dns_ip is None
    assert config.network_app_ip is None


def test_network_config():
    config = NetworkConfig(sandbox_id="test-789")
    subnet = ipaddress.ip_network(config.subnet)

    assert subnet.prefixlen == 29
    assert config.host_ip == str(subnet[1])
    assert config.guest_ip == str(subnet[2])
    assert config.app_ip == config.guest_ip
    assert config.agent_ip == str(subnet[3])
    assert config.browser_ip == str(subnet[4])
    assert config.test_ip == str(subnet[5])
    assert config.dns_ip == config.host_ip
    assert config.dnsmasq_pid is None
    assert config.netns_name == "workflo-test-789"

    # Link names are valid and separate from namespace IDs.
    assert len(config.veth_host) <= 15
    assert len(config.veth_guest) <= 15
    assert config.veth_host != config.veth_guest


def test_network_config_is_deterministic_before_allocation():
    first = NetworkConfig(sandbox_id="same-run-id")
    second = NetworkConfig(sandbox_id="same-run-id")

    assert first.subnet == second.subnet
    assert first.host_ip == second.host_ip
    assert first.veth_host == second.veth_host
