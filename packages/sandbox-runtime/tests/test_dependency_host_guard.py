"""Host dependency prefetch must not execute repository-controlled lifecycle hooks."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import call, patch

from sandbox_runtime.deps import (
    _generate_cache_manifest,
    _npm_cache_install,
    _pip_cache_install,
    _fixture_mirror,
)
from sandbox_runtime.config import DepConfig, DepMode


def test_pip_prefetch_downloads_wheels_without_installing_or_building(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "requirements.txt").write_text("hostile-package==1.0\n")
    cache = tmp_path / "cache"

    with patch("sandbox_runtime.deps.subprocess.run") as run:
        _pip_cache_install(repo, cache)

    command = run.call_args.args[0]
    assert command[:4] == [
        __import__("sys").executable,
        "-m",
        "pip",
        "download",
    ]
    assert "--no-deps" in command
    assert "--only-binary=:all:" in command
    assert "--dest" in command
    assert "-r" in command
    assert "install" not in command
    assert "--no-build-isolation" not in command
    assert run.call_args.kwargs["cwd"] == repo


def test_npm_prefetch_disables_all_lifecycle_scripts(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "package.json").write_text('{"scripts":{"postinstall":"touch /tmp/pwned"}}')
    cache = tmp_path / "cache"

    with patch("sandbox_runtime.deps.subprocess.run") as run:
        _npm_cache_install(repo, cache)

    command = run.call_args.args[0]
    assert command[:2] == ["npm", "ci"]
    assert "--ignore-scripts" in command
    assert "--no-audit" in command
    assert "--no-fund" in command
    assert "--offline" in command
    assert "run" not in command
    assert run.call_args.kwargs["cwd"] == repo


def test_fixture_mirror_uses_the_same_non_executing_prefetch_helpers(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "requirements.txt").write_text("hostile-package==1.0\n")
    config = DepConfig(
        mode=DepMode.FIXTURE_MIRROR,
        repo_path=repo,
        cache_dir=tmp_path / "cache",
    )

    with (
        patch.dict("os.environ", {"WORKFLO_PACKAGE_MIRROR": "https://mirror.example"}),
        patch("sandbox_runtime.deps._pip_cache_install") as pip_prefetch,
        patch("sandbox_runtime.deps._generate_cache_manifest", return_value="a" * 64),
    ):
        result = _fixture_mirror(config, None)

    pip_prefetch.assert_called_once_with(
        repo, config.cache_dir, index_url="https://mirror.example"
    )
    assert result.resolved is True
    assert result.network_policy == "internal-only"


def test_cache_manifest_binds_relative_file_names_and_contents(tmp_path: Path):
    left = tmp_path / "left"
    right = tmp_path / "right"
    left.mkdir()
    right.mkdir()
    (left / "alpha.whl").write_bytes(b"same content")
    (right / "beta.whl").write_bytes(b"same content")

    assert _generate_cache_manifest(left) != _generate_cache_manifest(right)


def test_cache_manifest_rejects_symlinks(tmp_path: Path):
    target = tmp_path / "outside"
    target.write_text("not part of the cache")
    cache = tmp_path / "cache"
    cache.mkdir()
    (cache / "outside-link").symlink_to(target)

    try:
        _generate_cache_manifest(cache)
    except RuntimeError as exc:
        assert "symlink" in str(exc)
    else:
        raise AssertionError("cache manifest accepted a symlink")
