from pathlib import Path

import pytest

from workflo_cli.ref_resolution import RefResolutionError, is_full_sha, resolve_ref


def test_full_sha_is_accepted_without_repository(monkeypatch):
    sha = "A" * 40
    assert is_full_sha(sha.lower())
    assert resolve_ref(sha) == sha.lower()


def test_symbolic_ref_requires_repository():
    with pytest.raises(RefResolutionError, match="without a repository"):
        resolve_ref("main")


def test_local_branch_resolves_to_full_sha(tmp_path: Path):
    import subprocess

    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "Workflo Test"], check=True)
    (tmp_path / "README.md").write_text("fixture\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-qm", "fixture"], check=True)

    sha = resolve_ref("HEAD", repo_url=f"file://{tmp_path}")
    assert is_full_sha(sha)
    assert len(sha) == 40


def test_missing_local_repository_fails_closed(tmp_path: Path):
    with pytest.raises(RefResolutionError, match="does not exist"):
        resolve_ref("main", repo_url=f"file://{tmp_path / 'missing'}")
