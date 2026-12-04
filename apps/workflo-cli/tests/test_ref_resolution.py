"""Tests for the dependency-free host-side ``--ref`` resolver."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

import pytest

from workflo_cli.ref_resolution import RefResolutionError, resolve_remote_ref


SHA_A = "a" * 40
SHA_B = "b" * 40
REPO = "https://github.com/acme/widgets.git"


def _completed(stdout="", stderr="", returncode=0):
    return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)


def test_full_sha_is_normalized_without_touching_network(monkeypatch):
    def unexpected_run(*args, **kwargs):
        raise AssertionError("a full SHA must not invoke git")

    monkeypatch.setattr(subprocess, "run", unexpected_run)
    assert resolve_remote_ref(REPO, SHA_A.upper()) == SHA_A


def test_ls_remote_uses_exact_patterns_and_disables_prompts(monkeypatch):
    seen = {}

    def fake_run(argv, **kwargs):
        seen["argv"] = argv
        seen.update(kwargs)
        return _completed(f"{SHA_A}\trefs/heads/release/v1\n")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "1")
    monkeypatch.setenv("GCM_INTERACTIVE", "Always")
    monkeypatch.delenv("GIT_SSH_COMMAND", raising=False)
    monkeypatch.delenv("GIT_SSH", raising=False)

    assert resolve_remote_ref(REPO, "release/v1") == SHA_A
    assert seen["argv"] == [
        "git", "ls-remote", "--", REPO,
        "refs/heads/release/v1", "refs/tags/release/v1",
        "refs/tags/release/v1^{}", "release/v1",
    ]
    assert seen["stdin"] is subprocess.DEVNULL
    assert seen["check"] is False
    assert seen["timeout"] == 60
    assert seen["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert seen["env"]["GCM_INTERACTIVE"] == "Never"
    assert seen["env"]["GIT_SSH_COMMAND"] == "ssh -oBatchMode=yes"
    assert seen["env"]["SSH_ASKPASS_REQUIRE"] == "never"


def test_branch_wins_over_same_named_tag_and_annotated_tag_is_peeled(monkeypatch):
    rows = {
        "refs/heads/main": SHA_A,
        "refs/tags/v1": SHA_A,
        "refs/tags/v1^{}": SHA_B,
    }

    def rows_for(argv, **kwargs):
        patterns = argv[4:]
        return _completed("".join(
            f"{sha}\t{name}\n" for name, sha in rows.items()
            if name.removesuffix("^{}") in patterns
        ))

    monkeypatch.setattr(subprocess, "run", rows_for)
    assert resolve_remote_ref(REPO, "main") == SHA_A
    assert resolve_remote_ref(REPO, "v1") == SHA_B
    assert resolve_remote_ref(REPO, "refs/tags/v1") == SHA_B


def test_git_failure_is_bounded_and_does_not_leak_url_credentials(monkeypatch):
    repo = "https://user:very-secret-token@example.com/acme/private.git"
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: _completed(
            stderr=f"fatal: Authentication failed for '{repo}/'\n" + "x" * 1000,
            returncode=128,
        ),
    )

    with pytest.raises(RefResolutionError) as caught:
        resolve_remote_ref(repo, "main")
    message = str(caught.value)
    assert "very-secret-token" not in message
    assert "user:very-secret-token" not in message
    assert "non-interactively" in message
    assert len(message) < 800


def test_git_failure_does_not_reflect_secrets_from_stderr(monkeypatch):
    marker = "SYNTHETIC_SECRET_MARKER"
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: _completed(
            stderr=f"fatal: credential={marker}", returncode=128
        ),
    )

    with pytest.raises(RefResolutionError) as caught:
        resolve_remote_ref(REPO, "main")
    message = str(caught.value)
    assert marker not in message
    assert "Git exit 128" in message


def test_missing_ref_and_invalid_ref_have_safe_errors(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: _completed())
    with pytest.raises(RefResolutionError, match="was not found"):
        resolve_remote_ref(REPO, "missing")

    def unexpected_run(*args, **kwargs):
        raise AssertionError("unsafe refs must be rejected before subprocess")

    monkeypatch.setattr(subprocess, "run", unexpected_run)
    for ref in ("", "--upload-pack=evil", "a..b", "refs/heads/"):
        with pytest.raises(RefResolutionError):
            resolve_remote_ref(REPO, ref)


def test_timeout_is_an_actionable_error(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd=args[0], timeout=60)

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(RefResolutionError, match="timed out.*credentials"):
        resolve_remote_ref(REPO, "main")


def test_real_remote_resolves_branches_lightweight_and_annotated_tags(tmp_path):
    """Exercise Git's actual wire output, including annotated-tag peeling."""
    remote = tmp_path / "origin"
    remote.mkdir()

    def git(*args):
        result = subprocess.run(
            ["git", *args], cwd=remote, capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    git("init", "-q", "-b", "main")
    git("config", "user.email", "tests@example.com")
    git("config", "user.name", "Workflo tests")
    (remote / "file.txt").write_text("one\n", encoding="utf-8")
    git("add", "file.txt")
    git("commit", "-q", "-m", "one")
    first = git("rev-parse", "HEAD")
    (remote / "file.txt").write_text("two\n", encoding="utf-8")
    git("commit", "-q", "-am", "two")
    second = git("rev-parse", "HEAD")
    git("tag", "lightweight", first)
    git("tag", "-a", "annotated", first, "-m", "release one")

    assert resolve_remote_ref(str(remote), "main") == second
    assert resolve_remote_ref(str(remote), "lightweight") == first
    assert resolve_remote_ref(str(remote), "annotated") == first
    assert resolve_remote_ref(str(remote), "refs/tags/annotated") == first
