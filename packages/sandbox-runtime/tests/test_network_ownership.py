import subprocess
from unittest.mock import Mock

import pytest

from sandbox_runtime import network as n
from sandbox_runtime.config import NetworkConfig


@pytest.fixture
def state(monkeypatch, tmp_path):
    monkeypatch.setattr(n, "RUN_STATE_ROOT", tmp_path)
    run = Mock(return_value=subprocess.CompletedProcess([], 0, b"[]"))
    monkeypatch.setattr(n, "_run", run)
    return run


@pytest.mark.parametrize("old,new", [
    ("", ""), ("policy drop", "policy accept"), ("inet", "ip"),
    ("udp dport 53", "udp dport 80"), ("oifname", "accept\n oifname"),
    ("priority 0", "priority 1"),
])
def test_readback(state, monkeypatch, old, new):
    cfg = NetworkConfig("check")
    table = n.build_nftables_rules(cfg).replace(old, new, 1)
    cmd = Mock(return_value=subprocess.CompletedProcess([], 0, table.encode()))
    monkeypatch.setattr(n, "_netns_run", cmd)
    if old:
        with pytest.raises(RuntimeError, match="readback"):
            n._setup_egress_blocking(cfg)
    else:
        n._setup_egress_blocking(cfg)
    assert cmd.call_args.args[1][-4:] == ["list", "table", "inet", "workflo"]


def test_same_slot_is_exclusive_and_reusable(state, monkeypatch):
    monkeypatch.setattr(n, "_create_network", Mock())
    a = NetworkConfig("same-prefix-one")
    b = NetworkConfig("same-prefix-two")
    assert a.veth_host != b.veth_host
    b.host_ip = a.host_ip
    n.setup_private_network(a)
    with pytest.raises(BlockingIOError):
        n.setup_private_network(b)
    n.teardown_network(b)
    assert a._lease is not None
    n.teardown_network(a)
    n.setup_private_network(b)
    n.teardown_network(b)


def test_preserve_existing_route_and_namespace(state):
    cfg = NetworkConfig("active")
    state.return_value.stdout = b'[{"dst":"10.200.0.0/16"}]'
    with pytest.raises(RuntimeError, match="route"):
        n.setup_private_network(cfg)
    assert state.call_count == 1
    state.side_effect = [subprocess.CompletedProcess([], 0, b"[]"),
                         subprocess.CalledProcessError(1, "ip", stderr=b"File exists")]
    with pytest.raises(subprocess.CalledProcessError):
        n.setup_private_network(cfg)
    n.teardown_network(cfg)
    assert state.call_count == 3
    assert cfg._lease is None


def test_unrelated_listener_cannot_satisfy_startup(state, monkeypatch):
    cfg = NetworkConfig("collision")
    child = Mock(pid=101)
    child.poll.return_value = None
    monkeypatch.setattr(n.subprocess, "Popen", Mock(return_value=child))
    monkeypatch.setattr(n.time, "sleep", lambda _: None)
    monkeypatch.setattr(n.subprocess, "run", Mock(return_value=Mock(
        stdout=f"{cfg.host_ip}:53 users:((dnsmasq,pid=201,fd=4))")))
    with pytest.raises(RuntimeError, match="bind"):
        n._start_dnsmasq(cfg, retries=1)
    child.kill.assert_called_once()
    child.wait.assert_called_once()
    assert cfg.dnsmasq_pid is None
