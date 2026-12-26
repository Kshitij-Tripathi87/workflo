"""Regression tests for run-scoped private network leases."""

import json

import pytest

from sandbox_runtime import network
from sandbox_runtime.config import NetworkConfig


def test_allocator_reserves_distinct_subnets_and_link_names(tmp_path, monkeypatch):
    monkeypatch.setattr(network, "RUN_STATE_ROOT", tmp_path / "network-state")

    first = NetworkConfig(sandbox_id="run-a")
    second = NetworkConfig(sandbox_id="run-b")
    network._reserve_run_network(first)
    network._reserve_run_network(second)

    assert first.subnet != second.subnet
    assert first.host_ip != second.host_ip
    assert first.veth_host != second.veth_host
    assert first._allocation_fd is not None
    assert second._allocation_fd is not None

    first_lease = json.loads(
        (network.RUN_STATE_ROOT / first.netns_name / "network.json").read_text()
    )
    second_lease = json.loads(
        (network.RUN_STATE_ROOT / second.netns_name / "network.json").read_text()
    )
    assert first_lease["index"] != second_lease["index"]

    monkeypatch.setattr(network, "_network_resources_removed", lambda config: True)
    assert network._release_run_network(first) is True
    assert network._release_run_network(second) is True
    assert first._allocation_fd is None
    assert second._allocation_fd is None


def test_duplicate_run_id_cannot_take_or_release_an_active_lease(tmp_path, monkeypatch):
    monkeypatch.setattr(network, "RUN_STATE_ROOT", tmp_path / "network-state")

    owner = NetworkConfig(sandbox_id="same-id")
    duplicate = NetworkConfig(sandbox_id="same-id")
    network._reserve_run_network(owner)

    with pytest.raises(RuntimeError, match="lease already exists"):
        network._reserve_run_network(duplicate)

    def unexpected_run(*args, **kwargs):
        raise AssertionError("non-owner attempted network teardown")

    monkeypatch.setattr(network.subprocess, "run", unexpected_run)
    network.teardown_network(duplicate)
    assert owner._allocation_fd is not None

    monkeypatch.setattr(network, "_network_resources_removed", lambda config: True)
    assert network._release_run_network(owner) is True


def test_stale_lease_is_not_reused_after_owner_process_loses_fd(tmp_path, monkeypatch):
    monkeypatch.setattr(network, "RUN_STATE_ROOT", tmp_path / "network-state")

    owner = NetworkConfig(sandbox_id="orphaned-run")
    network._reserve_run_network(owner)
    # Model a hard process loss: the lock is no longer held while the file
    # remains, so a new run with that ID must not assume the resources are gone.
    owner._allocation_fd = None

    retry = NetworkConfig(sandbox_id="orphaned-run")
    with pytest.raises(RuntimeError, match="lease already exists"):
        network._reserve_run_network(retry)



class _FakeProcess:
    def __init__(self, pid=4242, *, exits_on_terminate=True):
        self.pid = pid
        self.returncode = None
        self.terminated = False
        self.killed = False
        self.exits_on_terminate = exits_on_terminate

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        if self.exits_on_terminate:
            self.returncode = -15

    def kill(self):
        self.killed = True
        self.returncode = -9

    def wait(self, timeout=None):
        if self.returncode is None:
            import subprocess
            raise subprocess.TimeoutExpired("dnsmasq", timeout)
        return self.returncode


def test_dnsmasq_teardown_terminates_and_reaps_owned_process(tmp_path, monkeypatch):
    monkeypatch.setattr(network, "RUN_STATE_ROOT", tmp_path / "network-state")
    config = NetworkConfig(sandbox_id="dns-owner")
    process = _FakeProcess()
    config._dnsmasq_process = process
    config.dnsmasq_pid = process.pid

    assert network._kill_stale_dnsmasq(config) is True
    assert process.terminated is True
    assert config._dnsmasq_process is None
    assert config.dnsmasq_pid is None


def test_dnsmasq_teardown_escalates_when_owned_process_ignores_term(tmp_path, monkeypatch):
    monkeypatch.setattr(network, "RUN_STATE_ROOT", tmp_path / "network-state")
    config = NetworkConfig(sandbox_id="dns-owner-kill")
    process = _FakeProcess(exits_on_terminate=False)
    config._dnsmasq_process = process
    config.dnsmasq_pid = process.pid

    assert network._kill_stale_dnsmasq(config) is True
    assert process.terminated is True
    assert process.killed is True
    assert config._dnsmasq_process is None


def test_dnsmasq_pid_without_process_handle_is_not_killed(tmp_path, monkeypatch):
    monkeypatch.setattr(network, "RUN_STATE_ROOT", tmp_path / "network-state")
    config = NetworkConfig(sandbox_id="dns-unowned")
    config.dnsmasq_pid = 4242
    calls = []

    def fake_run(*args, **kwargs):
        calls.append(args)
        raise AssertionError("must not discover/kill processes by address or PID")

    monkeypatch.setattr(network.subprocess, "run", fake_run)
    assert network._kill_stale_dnsmasq(config) is False
    assert calls == []


def test_failed_network_deletion_retains_lease_and_can_be_retried(tmp_path, monkeypatch):
    monkeypatch.setattr(network, "RUN_STATE_ROOT", tmp_path / "network-state")
    config = NetworkConfig(sandbox_id="retry-teardown")
    network._reserve_run_network(config)
    config._netns_created = True
    config._veth_created = True
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return network.subprocess.CompletedProcess(
            cmd, 0, stdout="", stderr=""
        )

    monkeypatch.setattr(network.subprocess, "run", fake_run)
    monkeypatch.setattr(network, "_network_resources_removed", lambda cfg: False)

    network.teardown_network(config)

    assert config._netns_created is True
    assert config._veth_created is True
    assert config._allocation_fd is not None
    assert (network.RUN_STATE_ROOT / config.netns_name / "network.json").exists()

    monkeypatch.setattr(network, "_network_resources_removed", lambda cfg: True)
    network.teardown_network(config)

    assert config._netns_created is False
    assert config._veth_created is False
    assert config._allocation_fd is None
    assert not (network.RUN_STATE_ROOT / config.netns_name / "network.json").exists()
    assert len(calls) == 4  # delete namespace + veth on each attempt
