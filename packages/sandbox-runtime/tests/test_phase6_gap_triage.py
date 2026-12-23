"""Day 2 — Phase 6 gap triage: one failing test per open gap.

Each test encodes a Day-4/Day-5 acceptance criterion (PRD SEC-003/004/
005/007, plan Days 4-5) while the gap still exists, so every test in this
file FAILS today, for the right reason, and goes green only when the gap
is fixed.  See STATUS.md §4 for the triage verdicts.

Rules (CONTEXT §4): never quarantine, skip, or loosen these to turn CI
green.  Two of them intentionally contradict tests that currently
ensorine the defective behavior — the fix PR must update those in the
same change, with a Security Reviewer pass:

- test_landlock_status_files_aggregate_into_attestation (supervisor
  receipt tests) asserts today's "workload-writable file is trusted"
  behavior and must be revised together with Gap 1's fix.

Gap 1  Landlock ABI attestation is forgeable (GAP-09)
       -> test_landlock_attestation_fails_closed_on_workload_status_only
Gap 2  nftables scope: no read-back after apply; shared subnet (GAP-06)
       -> test_nftables_rules_read_back_after_apply
       -> test_network_addresses_scoped_per_run
       -> test_kill_stale_dnsmasq_spares_other_run
Gap 3  cgroup attach: default path does not fail closed (SEC-005);
       receipt reports attach failures for already-reaped PIDs (GAP-10)
       -> test_injected_cgroup_attach_failure_aborts_default_run
       -> test_receipt_ignores_esrch_on_reaped_workloads
Gap 4  teardown/kill: timeout path kills only the direct child (GAP-05)
       -> test_timeout_kills_whole_process_tree
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import threading
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from sandbox_runtime import network
from sandbox_runtime.config import DepMode, NetworkConfig, RunConfig
from sandbox_runtime.evidence import EvidenceCollector
from sandbox_runtime.supervisor import Supervisor
from sandbox_runtime.workloads.test import run_test_workload

pytestmark = pytest.mark.skipif(
    os.name != "posix" or not hasattr(os, "geteuid"),
    reason="Phase-6 gap tests need POSIX process control",
)


# --------------------------------------------------------------------------
# Scaffolding: minimal mocked lifecycle (mirrors test_supervisor_receipt).
# Duplicated rather than imported so this triage file stays self-contained
# and does not touch the existing suite.
# --------------------------------------------------------------------------

def _probe_report_json(*, canary_succeeded=False, critical_failures=()):
    probes = [
        {"name": "host_home_not_mounted", "passed": True, "detail": "ok", "severity": "critical"},
        {"name": "external_ipv4_blocked", "passed": True, "detail": "blocked", "severity": "critical"},
        {"name": "only_internal_routes_accessible", "passed": False, "detail": "app not started",
         "severity": "warning"},
    ]
    for name in critical_failures:
        probes.append({"name": name, "passed": False, "detail": "isolation broken", "severity": "critical"})
    return json.dumps({
        "probes": probes,
        "canary": {
            "target_host": "8.8.8.8:53",
            "request_succeeded": canary_succeeded,
            "error": None if canary_succeeded else "blocked",
        },
    }).encode()


def _fake_bwrap_proc(stdout=b"", returncode=0):
    proc = MagicMock()
    proc.poll.return_value = returncode
    proc.returncode = returncode
    proc.communicate.return_value = (stdout, b"")
    return proc


def _make_config(tmp_path, probe_groups=None):
    return RunConfig(
        sandbox_id="sbx-test-001",
        repo_path=tmp_path / "repo",
        probe_groups=probe_groups or ["surface"],
        runtime_image=tmp_path / "rootfs",
        memory_mb=1024,
        cpu_cores=1.0,
        timeout_seconds=60,
        dep_mode=DepMode.VENDOR_CACHE,
        evidence_dir=tmp_path / "runs",
    )


async def _noop(self):
    return None


async def _fake_test_workload(config, evidence):
    return {
        "proc": None,
        "pid": 123,
        "returncode": 0,
        "total": 3,
        "passed": 3,
        "failed": 0,
        "skipped": 0,
        "duration_seconds": 0.1,
        "collection_error": None,
    }


async def _fake_app_workload(config, evidence):
    return {"proc": _fake_bwrap_proc(), "app_log_path": None, "app_log": None}


async def _fake_browser_workload(config, evidence):
    return {"proc": _fake_bwrap_proc()}


async def _fake_test_workload_with_reaped_proc(config, evidence):
    """Test workload that has already run to completion and been reaped.

    register_process("test") runs after run_test_workload awaited the
    workload to completion — the kernel answers ESRCH for its PID (GAP-10).
    """
    result = await _fake_test_workload(config, evidence)
    result["proc"] = _fake_bwrap_proc()  # poll() is not None: reaped
    return result


def _patch_lifecycle(tmp_path, *, attach_side_effect=None, probe_stdout=None):
    """Patch every host-touching step of the supervisor lifecycle.

    attach_side_effect: fault injection for supervisor.attach_process —
    None keeps the original always-succeed mock.
    """
    (tmp_path / "repo").mkdir(exist_ok=True)
    (tmp_path / "rootfs").mkdir(exist_ok=True)

    probe_proc = _fake_bwrap_proc(stdout=probe_stdout or _probe_report_json())

    if attach_side_effect is None:
        attach_patch = patch("sandbox_runtime.supervisor.attach_process")
    else:
        attach_patch = patch(
            "sandbox_runtime.supervisor.attach_process",
            side_effect=attach_side_effect,
        )

    return [
        patch.object(Supervisor, "_preflight", new=_noop),
        patch.object(Supervisor, "_snapshot_repo", new=_noop),
        patch("sandbox_runtime.supervisor.resolve_dependencies"),
        patch("sandbox_runtime.supervisor.prepare_rootfs"),
        patch("sandbox_runtime.supervisor.setup_cgroup", return_value=tmp_path / "cgroup" / "sbx"),
        patch("sandbox_runtime.supervisor.setup_private_network"),
        attach_patch,
        patch("sandbox_runtime.supervisor.run_bwrap", return_value=probe_proc),
        patch("sandbox_runtime.supervisor.run_test_workload", side_effect=_fake_test_workload),
        patch("sandbox_runtime.teardown.verify_network_namespace_removed", return_value=True),
    ]


def _run_with_patches(supervisor, patches, extra=()):
    with ExitStack() as stack:
        mocks = [stack.enter_context(p) for p in list(patches) + list(extra)]
        # resolve_dependencies() result consumed by the deps stage
        # (mocks[2]: patches are entered first, extras appended after)
        mocks[2].return_value = MagicMock(
            mode=DepMode.VENDOR_CACHE, lockfile_sha256=None, cache_manifest_sha256=None
        )
        return asyncio.run(supervisor.run())


# --------------------------------------------------------------------------
# Gap 1 — Landlock ABI attestation (GAP-09 / SEC-003 / EV-004)
# --------------------------------------------------------------------------

class TestGap1LandlockAttestation:
    def test_landlock_attestation_fails_closed_on_workload_status_only(self, tmp_path):
        """A workload-writable landlock-status file must never prove enforcement.

        The status file is written into the artifacts directory, which is
        bind-mounted read-write into the sandbox (bwrap.py --bind
        evidence_dir /workflo/artifacts) and is in the Landlock write
        allow-list (the workload must be able to write pytest-report.json
        there).  A hostile workload can therefore overwrite it — audit
        repro GAP-09 produced a signed receipt whose landlock attestation
        was `applied=False, reason=FORGED_BY_WORKLOAD`, and the opposite
        forgery (claiming LANDLOCK_APPLIED when no ruleset was ever
        applied) is accepted today.

        Required: with only a workload-writable file as input — no
        host-observed confirmation channel — the attestation must fail
        closed (applied=False with a reason), never claim enforcement.
        """
        config = _make_config(tmp_path)
        supervisor = Supervisor(config)
        supervisor.landlock_requested = True
        supervisor.landlock_abi = 3  # capable host: the case where forgery matters

        artifacts = supervisor.evidence.artifacts_dir
        (artifacts / "landlock-status-test.json").write_text(json.dumps({
            "workload": "test",
            "mode": "compatible",
            "abi": 3,
            "status": "LANDLOCK_APPLIED",
            # Exactly what a hostile workload can write:
            "note": "FORGED_BY_WORKLOAD",
        }))

        applied, reason = supervisor._landlock_outcome()

        assert applied is False, (
            "GAP-09: receipt claimed LANDLOCK_APPLIED from a file the workload "
            "can overwrite; attestation must fail closed without a host-observed "
            f"confirmation channel (got applied={applied}, reason={reason!r})"
        )
        assert reason is not None, (
            "GAP-09: fail-closed attestation must say WHY enforcement is unverified"
        )


# --------------------------------------------------------------------------
# Gap 2 — nftables scope (SEC-004, GAP-06)
# --------------------------------------------------------------------------

class TestGap2NftablesScope:
    def test_nftables_rules_read_back_after_apply(self, tmp_path, monkeypatch):
        """Rules must be read back after `nft -f` and a silent no-op must fail closed.

        CONTEXT §3/§9: every control has a read-back verification after
        applying it; PRD SEC-004's enforcement check is "ruleset loaded".
        Today `_setup_egress_blocking` runs `nft -f` and never looks at
        the result — a ruleset that silently failed to load (wrong table
        family, missing module, permissions) would go unnoticed and the
        run would proceed claiming network isolation.
        """
        monkeypatch.setattr(network, "RUN_STATE_ROOT", tmp_path / "run")
        config = NetworkConfig(sandbox_id="sbx-readback")

        def fake_netns_run(cfg, cmd, check=True):
            # `nft -f` reports success, but the ruleset is in fact absent —
            # simulate with an empty read-back answer for any `nft list`.
            return subprocess.CompletedProcess(cmd, 0, stdout=b"", stderr=b"")

        monkeypatch.setattr(network, "_netns_run", fake_netns_run)

        with pytest.raises(RuntimeError):
            # Must fail closed: the read-back finds no rules where the
            # applied ruleset must be.  Today this does not raise at all
            # because no read-back is ever performed.
            network._setup_egress_blocking(config)

    def test_network_addresses_scoped_per_run(self):
        """Two concurrent runs must not share the10.200.0.0/24 address space (GAP-06).

        Plan Day 10 requires 2 concurrent jobs; audit repro: c2's setup
        killed c1's dnsmasq because every run uses the same host_ip
        (:53 cannot be bound twice), and `_kill_stale_dnsmasq` then
        killed whoever held the shared address.  Per-run scoping (or an
        equivalent non-colliding design) is required by SEC-004 "other
        host traffic unaffected".
        """
        run_a = NetworkConfig(sandbox_id="run-a")
        run_b = NetworkConfig(sandbox_id="run-b")
        assert run_a.host_ip != run_b.host_ip, (
            "GAP-06: concurrent runs share host_ip "
            f"({run_a.host_ip}); run B's setup will collide with run A"
        )
        assert run_a.guest_ip != run_b.guest_ip, (
            "GAP-06: concurrent runs share guest_ip "
            f"({run_a.guest_ip})"
        )

    def test_kill_stale_dnsmasq_spares_other_run(self, tmp_path, monkeypatch):
        """`_kill_stale_dnsmasq` must not kill another active run's dnsmasq (GAP-06).

        With the shared address, run B's startup retry greps `ss` for
        `host_ip:53` and kills the first dnsmasq it sees — which is run
        A's live resolver (audit: idle rerun c1 ok / c2 failed at probes
        in 49.28 s).  A pid recorded in another run's live state
        directory (or bound to a different run's subnet) is not stale.
        """
        monkeypatch.setattr(network, "RUN_STATE_ROOT", tmp_path / "run")
        config_b = NetworkConfig(sandbox_id="run-b")
        # Run A is alive: its state dir records its dnsmasq pid.
        state_a = tmp_path / "run" / "workflo-run-a"
        state_a.mkdir(parents=True)
        (state_a / "dnsmasq.pid").write_text("4242")

        ss_output = (
            "UNCONN   0      0            10.200.0.1:53        0.0.0.0:*"
            '    users:(("dnsmasq",pid=4242,fd=4))\n'
        )
        killed: list[str] = []

        def fake_run(cmd, **kwargs):
            if cmd and cmd[0] == "ss":
                return subprocess.CompletedProcess(cmd, 0, stdout=ss_output, stderr="")
            if cmd and cmd[0] == "kill":
                killed.append(str(cmd[1]))
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        monkeypatch.setattr(network.subprocess, "run", fake_run)

        network._kill_stale_dnsmasq(config_b)

        assert "4242" not in killed, (
            "GAP-06: run B killed run A's live dnsmasq (pid 4242) during its "
            "own startup retry — shared-subnet stale-kill breaks concurrent runs"
        )


# --------------------------------------------------------------------------
# Gap 3 — cgroup attach failure handling (SEC-005, GAP-10)
# --------------------------------------------------------------------------

class TestGap3CgroupAttach:
    def test_injected_cgroup_attach_failure_aborts_default_run(self, tmp_path):
        """PRD SEC-005 / plan Day 4: injected attach failure aborts before target code runs.

        With an attach failure injected, the run must abort, no target
        code may execute, and the receipt must carry run_status=failed
        plus a failure_stage.  This is the PILOT DEFAULT path
        (security_mode=compatible, what `workflo run` uses).

        CONFLICT TO RESOLVE ON DAY 4: register_process currently
        implements F-5 "compatible mode records and continues", which
        contradicts PRD SEC-005 (P0, never-cut) and the plan's Day-4
        acceptance criterion.  The plan/PRD win for the pilot; the F-5
        design needs an ADR amendment in the fix PR.
        """
        config = _make_config(tmp_path, probe_groups=["web"])
        assert config.security_mode == "compatible"  # the pilot default under test
        supervisor = Supervisor(config)
        (tmp_path / "cgroup" / "sbx").mkdir(parents=True)

        patches = _patch_lifecycle(
            tmp_path, attach_side_effect=OSError(1, "injected attach failure")
        )
        extra = [
            patch("sandbox_runtime.supervisor.run_app_workload",
                  side_effect=_fake_app_workload),
            # "web" tier also starts the browser workload (supervisor step 11.5)
            patch("sandbox_runtime.supervisor.run_browser_workload",
                  side_effect=_fake_browser_workload),
        ]

        result = _run_with_patches(supervisor, patches, extra=extra)

        assert result.success is False, (
            "SEC-005: run continued after an injected cgroup attach failure "
            "(compatible mode records and continues); the pilot requires abort"
        )
        payload = result.receipt_payload
        assert payload is not None, "SEC-005: an aborted run must still produce a receipt"
        assert payload.get("run_status") == "failed"
        assert payload.get("failure_stage"), (
            "SEC-005: receipt must show the failure stage after an injected "
            "attach failure"
        )
        events = [e["event"] for e in result.lifecycle_events]
        assert "tests_completed" not in events, (
            "SEC-005: target test code executed after the attach failure — "
            "the run must abort before any workload runs"
        )

    def test_receipt_ignores_esrch_on_reaped_workloads(self, tmp_path):
        """GAP-10 / EV-004: attaching an already-reaped PID is not an enforcement failure.

        register_process("test") runs AFTER run_test_workload has
        awaited the workload to completion (supervisor step 9), so the
        PID is already reaped and the kernel answers ESRCH.  Membership
        was established before exec by the pre-exec cgroup join
        (bwrap.run_bwrap's `echo $$ > cgroup.procs && exec ...`).
        Recording ESRCH as an attach failure makes EVERY healthy run's
        receipt claim cgroup_attached=false — audit GAP-10 observed
        exactly that while limits were demonstrably enforced.

        Required: a healthy run's receipt must not carry
        cgroup_attach_failures for reaped workloads, and must report
        cgroup_attached=true.  (errno 3 = ESRCH: expected-after-exit;
        other errnos still fail closed per SEC-005 — see the test above.)
        """
        config = _make_config(tmp_path)
        supervisor = Supervisor(config)
        (tmp_path / "cgroup" / "sbx").mkdir(parents=True)

        # Faithful kernel semantics for post-exit attaches: ESRCH.
        patches = _patch_lifecycle(
            tmp_path, attach_side_effect=OSError(3, "No such process")
        )
        extra = [patch("sandbox_runtime.supervisor.run_test_workload",
                       side_effect=_fake_test_workload_with_reaped_proc)]

        result = _run_with_patches(supervisor, patches, extra=extra)

        assert result.success is True, result.error  # the run itself is healthy
        attestation = result.receipt_payload["security_attestation"]
        assert attestation["cgroup_attach_failures"] == [], (
            "GAP-10: receipt records ESRCH-on-reaped-workload as an attach "
            f"failure: {attestation['cgroup_attach_failures']}"
        )
        assert attestation["cgroup_attached"] is True, (
            "GAP-10: healthy run (pre-exec join applied limits) reports "
            "cgroup_attached=false — receipt does not reflect actual enforcement"
        )


# --------------------------------------------------------------------------
# Gap 4 — teardown/kill on timeout (GAP-05 / SEC-007)
# --------------------------------------------------------------------------

class TestGap4TimeoutKill:
    @pytest.mark.timeout(40)
    def test_timeout_kills_whole_process_tree(self, tmp_path):
        """SEC-007 / plan Day 5: the timeout path must kill the whole tree, promptly.

        Audit GAP-05: `workflo run --timeout 15` took 1682 s wall
        clock.  Every timeout handler (workloads/test.py:77-82, agent,
        browser, supervisor probes) calls proc.kill() — which signals
        only the DIRECT child — and then calls proc.communicate() with
        NO timeout, blocking the ORCHESTRATOR THREAD on pipes still
        held by orphaned sandbox descendants.  The event loop freezes
        with it, so no in-loop watchdog can fire, the run never reaches
        teardown, and the cgroup drain never runs.

        This test stands in a faithful bwrap stand-in: a direct child
        (the exec'd sleeper) plus a background sibling that inherits the
        stdout/stderr pipes.  Because the defect freezes the loop
        itself, the watchdog must live OUTSIDE it (the same way the
        real CLI's parent observes a 1682 s wall clock): the workload
        runs in a worker thread and the test joins with a deadline.

        Required: within the deadline the workload raises TimeoutError
        (tree killed, pipes closed).  Today the thread is still frozen
        at the deadline — the test fails naming GAP-05.
        """
        spawned: list[subprocess.Popen] = []

        def fake_run_bwrap(config, capture=True, stdout_file=None, stderr_file=None):
            proc = subprocess.Popen(
                ["sh", "-c", "sleep 300 & exec sleep 300"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
            spawned.append(proc)
            return proc

        def kill_spawned():
            for proc in spawned:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError, OSError):
                    pass
                try:
                    proc.kill()
                except Exception:
                    pass

        config = RunConfig(
            sandbox_id="sbx-timeout",
            repo_path=tmp_path / "repo",
            probe_groups=["surface"],
            runtime_image=tmp_path / "rootfs",
            timeout_seconds=2,
            evidence_dir=tmp_path / "runs",
        )
        evidence = EvidenceCollector(tmp_path / "evidence")

        async def tagged():
            try:
                await run_test_workload(config, evidence)
                return "completed"
            except TimeoutError:
                return "product_raised_timeout"

        async def drive():
            with patch("sandbox_runtime.workloads.test.run_bwrap", new=fake_run_bwrap):
                return await tagged()

        result_box: dict = {}

        def runner():
            try:
                result_box["outcome"] = asyncio.run(drive())
            except BaseException as e:  # noqa: BLE001 — surfaced in the assert
                result_box["error"] = repr(e)

        thread = threading.Thread(target=runner, daemon=True)
        thread.start()
        thread.join(timeout=12)
        if thread.is_alive():
            # The orchestrator thread is frozen (the defect).  Free it so
            # nothing leaks, then fail with the GAP-05 diagnosis.
            kill_spawned()
            thread.join(timeout=5)
            outcome = "hung"
        else:
            outcome = result_box.get("outcome", f"error:{result_box.get('error')!r}")

        assert outcome == "product_raised_timeout", (
            "GAP-05/SEC-007: timeout path did not raise TimeoutError within the "
            "12 s external watchdog — proc.kill() signaled only the direct child "
            "and the follow-up communicate() with no timeout froze the "
            "orchestrator thread on pipes held by the orphaned tree "
            f"(outcome={outcome!r}); the run must kill the whole process tree "
            "(cgroup drain) and then raise"
        )
