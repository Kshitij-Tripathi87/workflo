"""Actual pip inside nested user, network and mount namespaces on Linux."""
import subprocess
import sys

import pytest

from sandbox_runtime.deps import resolve_dependencies


pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux namespaces required")


def test_installed_module_and_manifest(tmp_path, make_wheel):
    cfg = make_wheel(tmp_path)
    result = resolve_dependencies(cfg)
    assert result.resolved and result.network_policy == "none"
    assert len(result.cache_manifest_sha256) == 64
    assert len(result.lockfile_sha256) == 64
    # Import the synthetic module in a second isolated process.
    command = ["/usr/bin/unshare", "-Urn", "/usr/bin/bwrap", "--unshare-pid",
               "--cap-drop", "ALL", "--clearenv", "--ro-bind", "/usr", "/usr",
               "--symlink", "usr/lib", "lib", "--symlink", "usr/lib64", "lib64",
               "--ro-bind", str(cfg.cache_dir), "/site",
               "--", "/usr/bin/python3", "-ISc",
               "import sys;sys.path.insert(0,'/site');import sample;print(sample.VALUE)"]
    assert subprocess.check_output(command, timeout=10).strip() == b"42"


@pytest.mark.parametrize("entry,requires", [
    ("../outside", ""), ("startup.pth", ""), ("native.so", ""),
    (None, "Requires-Dist: absent==1.0\n"),
    (None, "Requires-Dist: other @ https://invalid.example/other.whl\n"),
])
def test_reject_incompatible_wheels(tmp_path, entry, requires, make_wheel):
    cfg = make_wheel(tmp_path, entry, requires)
    with pytest.raises(RuntimeError, match="offline wheel"):
        resolve_dependencies(cfg)
    assert not cfg.cache_dir.exists()
    assert not (tmp_path / "outside").exists()


def test_supervisor_prepares_snapshot_and_emits_digest(tmp_path, make_wheel):
    import asyncio
    from unittest.mock import Mock

    from sandbox_runtime.config import RunConfig
    from sandbox_runtime.supervisor import Supervisor

    supervisor = Supervisor(RunConfig(sandbox_id="offline", evidence_dir=tmp_path))
    supervisor.emit = Mock()
    cfg = make_wheel(tmp_path / "offline" / "workspace")
    result = asyncio.run(supervisor._resolve_deps())
    assert (cfg.cache_dir / "sample" / "__init__.py").is_file()
    supervisor.emit.assert_called_once_with("dependencies_resolved", {
        "mode": "preflight_cache", "network_policy": "none",
        "lockfile_sha": result.lockfile_sha256, "cache_sha": result.cache_manifest_sha256,
    })
