"""Repository dependencies must never execute on the host during preparation."""

import pytest

from sandbox_runtime.config import DepConfig, DepMode
from sandbox_runtime.deps import resolve_dependencies


@pytest.mark.parametrize("mode", [DepMode.PREFLIGHT_CACHE, DepMode.USER_APPROVED, DepMode.FIXTURE_MIRROR])
@pytest.mark.parametrize("manifest", ["requirements.txt", "package.json", "go.mod", "Cargo.toml"])
def test_unisolated_preparation_fails_before_running_commands(tmp_path, monkeypatch, mode, manifest):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / manifest).write_text("untrusted fixture")
    monkeypatch.setenv("WORKFLO_PACKAGE_MIRROR", "https://mirror.invalid")
    spawned = []
    monkeypatch.setattr("subprocess.run", lambda *args, **kwargs: spawned.append(args))
    config = DepConfig(mode=mode, repo_path=repo, cache_dir=tmp_path / "cache")
    with pytest.raises(RuntimeError, match="isolated dependency preparation"):
        resolve_dependencies(config)
    assert not spawned
    assert not config.cache_dir.exists()


@pytest.mark.parametrize("manifest", ["package.json", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile", "go.mod", "Cargo.toml"])
def test_vendor_mode_rejects_unvendored_declared_dependencies(tmp_path, manifest):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / manifest).write_text("untrusted fixture")
    config = DepConfig(mode=DepMode.VENDOR_CACHE, repo_path=repo, cache_dir=tmp_path / "cache")
    with pytest.raises(RuntimeError, match="vendor"):
        resolve_dependencies(config)
