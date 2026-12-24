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

