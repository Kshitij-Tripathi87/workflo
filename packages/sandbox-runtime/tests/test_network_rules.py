"""Network workload-flow policy tests (F-4, F-10 / spec §6.3).

Generated rules are tested here; the Linux integration gate proves actual
kernel enforcement and packet-level behavior.
"""

import ipaddress
import subprocess

import pytest

from sandbox_runtime.config import NetworkConfig
from sandbox_runtime.network import (
    _setup_egress_blocking,
    build_nftables_rules,
)


def _config(sandbox_id="sbx-net"):
    return NetworkConfig(sandbox_id=sandbox_id)


class TestF4HostVethScope:
    def test_no_subnet_wide_accept(self):
        rules = _rules()
        assert cfg.subnet not in rules  # old F-4 hole is gone

    def test_host_end_only_reachable_on_dns(self):
        rules = _rules()
        # input: only sport 53 from the host end
        assert f"ip saddr {cfg.host_ip} udp sport 53 accept" in rules
        assert f"ip saddr {cfg.host_ip} tcp sport 53 accept" in rules
        # output: only dport 53 toward the host end
        assert f"ip daddr {cfg.host_ip} udp dport 53 accept" in rules
        assert f"ip daddr {cfg.host_ip} tcp dport 53 accept" in rules
        # No other rule mentions the host end
        host_rules = [ln for ln in rules.splitlines() if f"{cfg.host_ip}" in ln]
        assert len(host_rules) == 4, host_rules


class TestF10AppToAgentDeny:
    def test_daddr_agent_dropped_before_lo_accept(self):
        config = _config()
        rules = build_nftables_rules(config)
        drop = rules.index(f"ip daddr {config.agent_ip} drop")
        lo_accept = rules.index('oifname "lo" accept')
        assert drop < lo_accept

    def test_browser_and_test_addresses_dropped(self):
        config = _config()
        rules = build_nftables_rules(config)
        assert f"ip daddr {config.browser_ip} drop" in rules
        assert f"ip daddr {config.test_ip} drop" in rules

    def test_app_address_still_allowed(self):
        config = _config()
        rules = build_nftables_rules(config)
        assert f"ip daddr {config.app_ip} accept" in rules

    def test_default_drop_everywhere(self):
        assert build_nftables_rules(_config()).count("policy drop;") == 3


class TestPerRunTopology:
    def test_workload_addresses_are_distinct_within_each_run(self):
        config = _config("sbx")
        subnet = ipaddress.ip_network(config.subnet)
        assert subnet.prefixlen == 29
        assert config.host_ip == str(subnet[1])
        assert config.guest_ip == config.app_ip == str(subnet[2])
        assert config.agent_ip == str(subnet[3])
        assert config.browser_ip == str(subnet[4])
        assert config.test_ip == str(subnet[5])
        assert len({
            config.app_ip, config.agent_ip, config.browser_ip, config.test_ip,
        }) == 4

    def test_different_runs_do_not_share_subnets_or_link_names(self):
        first = _config("run-a")
        second = _config("run-b")
        assert not ipaddress.ip_network(first.subnet).overlaps(
            ipaddress.ip_network(second.subnet)
        )
        assert first.host_ip != second.host_ip
        assert first.guest_ip != second.guest_ip
        assert first.veth_host != second.veth_host
        assert first.veth_guest != second.veth_guest

    def test_nftables_rules_read_back_after_apply(self, tmp_path, monkeypatch):
        config = _config("rules-readback")
        monkeypatch.setattr(
            "sandbox_runtime.network.RUN_STATE_ROOT",
            tmp_path / "network-state",
        )
        applied_rules = build_nftables_rules(config).encode()

        def fake_netns_run(cfg, cmd, check=True):
            if cmd[:3] == ["nft", "list", "table"]:
                return subprocess.CompletedProcess(cmd, 0, stdout=applied_rules, stderr=b"")
            return subprocess.CompletedProcess(cmd, 0, stdout=b"", stderr=b"")

        monkeypatch.setattr("sandbox_runtime.network._netns_run", fake_netns_run)
        _setup_egress_blocking(config)

    def test_readback_rejects_missing_default_drop_chain(self, tmp_path, monkeypatch):
        config = _config("rules-readback-incomplete")
        monkeypatch.setattr(
            "sandbox_runtime.network.RUN_STATE_ROOT",
            tmp_path / "network-state",
        )
        incomplete = build_nftables_rules(config).replace(
            "policy drop;", "policy accept;", 1
        ).encode()

        def fake_netns_run(cfg, cmd, check=True):
            if cmd[:3] == ["nft", "list", "table"]:
                return subprocess.CompletedProcess(cmd, 0, stdout=incomplete, stderr=b"")
            return subprocess.CompletedProcess(cmd, 0, stdout=b"", stderr=b"")

        monkeypatch.setattr("sandbox_runtime.network._netns_run", fake_netns_run)
        with pytest.raises(RuntimeError, match="read-back"):
            _setup_egress_blocking(config)
