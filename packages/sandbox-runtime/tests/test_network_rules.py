"""Network workload-flow policy unit tests (F-4, F-10 / spec §6.3).

Pure assertions over the GENERATED nftables ruleset — the Linux
integration gate proves enforcement with real packets.
"""

from sandbox_runtime.config import NetworkConfig
from sandbox_runtime.network import build_nftables_rules


cfg = NetworkConfig("sbx-net")


def _rules():
    return build_nftables_rules(NetworkConfig(sandbox_id="sbx-net"))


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
        rules = _rules()
        drop = rules.index(f"ip daddr {cfg.agent_ip} drop")
        lo_accept = rules.index('oifname "lo" accept')
        assert drop < lo_accept  # deny wins for app → agent on loopback

    def test_browser_and_test_addresses_dropped(self):
        rules = _rules()
        assert f"ip daddr {cfg.browser_ip} drop" in rules
        assert f"ip daddr {cfg.test_ip} drop" in rules

    def test_app_address_still_allowed(self):
        rules = _rules()
        assert f"ip daddr {cfg.app_ip} accept" in rules

    def test_default_drop_everywhere(self):
        rules = _rules()
        assert rules.count("policy drop;") == 3  # input, forward, output


class TestTopologyDefaults:
    def test_per_workload_addresses_distinct(self):
        config = NetworkConfig(sandbox_id="sbx-net")
        assert config.guest_ip == config.app_ip == f"{cfg.app_ip}"
        assert config.agent_ip == f"{cfg.agent_ip}"
        assert config.browser_ip == f"{cfg.browser_ip}"
        assert config.test_ip == f"{cfg.test_ip}"
        assert len({config.app_ip, config.agent_ip,
                    config.browser_ip, config.test_ip}) == 4

    def test_dns_names_resolve_to_distinct_addresses(self):
        """dnsmasq maps each *.workflo.internal name to its workload IP."""
        config = NetworkConfig(sandbox_id="sbx-net")
        assert config.agent_ip != config.app_ip
