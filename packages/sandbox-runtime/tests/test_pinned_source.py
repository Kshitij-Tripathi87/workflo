"""Git object acquisition does not use HEAD, dirty changes, or replacement refs."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from sandbox_runtime.pinned_source import (
    SourceRejected,
    materialize_pinned_source,
    stage_assigned_source,
)


@pytest.fixture
def repository(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")

    def git(*args):
        result = subprocess.run(
            ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
        )
        return result.stdout.strip()

    git("init", "-q", "--template=", "--object-format=sha1")
    git("config", "user.name", "Fixture")
    git("config", "user.email", "fixture@workflo.invalid")
    return repo, git


def test_snapshot_reads_only_pinned_blobs(repository, tmp_path, monkeypatch):
    repo, git = repository
    (repo / "checks.py").write_text("original\n")
    (repo / ".aws").mkdir()
    (repo / ".aws" / "local-settings").write_text("should be excluded\n")
    git("add", "--", "checks.py", ".aws/local-settings")
    git("commit", "-qm", "baseline")
    baseline = git("rev-parse", "HEAD")
    (repo / "checks.py").write_text("candidate\n")
    git("commit", "-qam", "candidate")
    candidate = git("rev-parse", "HEAD")
    git("replace", baseline, candidate)
    (repo / "checks.py").write_text("dirty worktree\n")
    (repo / "extra.py").write_text("untracked\n")

    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere"))
    first = materialize_pinned_source(repo, baseline, tmp_path / "one")
    second = materialize_pinned_source(repo, candidate, tmp_path / "two")
    assert first.commit == baseline and second.commit == candidate
    assert first.digest() != second.digest()
    assert [file.path for file in first.files] == ["checks.py"]
    assert (tmp_path / "one/checks.py").read_text() == "original\n"
    assert (tmp_path / "two/checks.py").read_text() == "candidate\n"
    assert (repo / "checks.py").read_text() == "dirty worktree\n"


def test_snapshot_rejects_source_symlinks_before_copy(repository, tmp_path):
    repo, git = repository
    if (
        git("config", "--default", "true", "--type=bool", "--get", "core.symlinks")
        == "false"
    ):
        pytest.skip("Git cannot store symlinks on this filesystem")
    (repo / "linked").symlink_to(tmp_path / "private-data")
    git("add", "--", "linked")
    git("commit", "-qm", "symlink fixture")
    dest = tmp_path / "snapshot"
    with pytest.raises(SourceRejected, match="symlinks or submodules"):
        materialize_pinned_source(repo, git("rev-parse", "HEAD"), dest)
    assert not dest.exists()


def test_pin_must_name_a_commit_not_an_annotated_tag(repository, tmp_path):
    repo, git = repository
    (repo / "checks.py").write_text("fixture\n")
    git("add", "--", "checks.py")
    git("commit", "-qm", "baseline")
    git("tag", "-a", "v1", "-m", "annotated")
    with pytest.raises(SourceRejected, match="exact commit"):
        materialize_pinned_source(repo, git("rev-parse", "v1"), tmp_path / "snapshot")


def commit_file(repository, name="test.py", data=b"pass\n"):
    repo, git = repository
    target = repo / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    git("add", "--", name)
    git("commit", "-qm", "source fixture")
    return git("rev-parse", "HEAD")


def test_src_003_no_parent_repository_discovery(repository, tmp_path):
    repo, _ = repository
    commit = commit_file(repository, "nested/test.py")
    with pytest.raises(SourceRejected):
        materialize_pinned_source(repo / "nested", commit, tmp_path / "out")


@pytest.mark.parametrize("revision", ["0" * 40, "a" * 40, "HEAD", "1234567"])
def test_src_003_unknown_or_invalid_revision(repository, tmp_path, revision):
    commit_file(repository)
    with pytest.raises(ValueError):
        materialize_pinned_source(repository[0], revision, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_src_011_reject_lfs_and_clean_partial_output(repository, tmp_path):
    commit_file(repository, "a.py")
    commit = commit_file(
        repository,
        "z.bin",
        b"version https://git-lfs.github.com/spec/v1\noid sha256:"
        + b"a" * 64
        + b"\nsize 7\n",
    )
    with pytest.raises(SourceRejected, match="LFS"):
        materialize_pinned_source(repository[0], commit, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_src_010_depth(repository, tmp_path):
    commit = commit_file(repository, "x/" * 33 + "y")
    with pytest.raises(SourceRejected, match="depth"):
        materialize_pinned_source(repository[0], commit, tmp_path / "out")


def test_src_010_listing_limit(repository, tmp_path, monkeypatch):
    commit = commit_file(repository)
    monkeypatch.setattr(
        "sandbox_runtime.pinned_source.MAX_TREE_BYTES", 12, raising=False
    )
    with pytest.raises(SourceRejected, match="limit"):
        materialize_pinned_source(repository[0], commit, tmp_path / "out")


@pytest.fixture
def claim(repository):
    from datetime import UTC, datetime, timedelta
    from uuid import uuid4

    from workflo_schema.contracts.canonical import digest_of
    from workflo_schema.contracts.dispatch import Admission, Assignment, Policy

    commit = commit_file(repository)
    policy = Policy(
        schema_version="2",
        repository="sample/project",
        pool=uuid4(),
        image="sha256:" + "a" * 64,
        profile="python-pytest@1.0.0",
        queue_limit=10,
        timeout_seconds=60,
    )
    request = Admission(
        schema_version="2",
        project_id=uuid4(),
        repository=policy.repository,
        commit=commit,
        policy_digest=digest_of(policy.model_dump(mode="json")),
        profile=policy.profile,
        pool=policy.pool,
    )
    return Assignment(
        schema_version="2",
        runner_id=uuid4(),
        project_id=request.project_id,
        org_id=uuid4(),
        run_id=uuid4(),
        attempt_id=uuid4(),
        lease_id=uuid4(),
        generation=1,
        expires_at=(datetime.now(UTC) + timedelta(seconds=60)).isoformat(),
        heartbeat_seconds=15,
        nonce="fixture",
        request=request,
        policy=policy,
        strict_eligible=False,
    )


def test_src_002_008_012_repeatable_assignment(guest_source, claim, repository):
    commit_file(repository, data=b"changed")
    (repository[0] / "test.py").write_text("dirty")
    (repository[0] / "untracked").touch()
    with stage_assigned_source(claim, **guest_source) as (path, first):
        assert (path / "test.py").read_bytes() == b"pass\n"
        assert [entry.path for entry in first.files] == ["test.py"]
        assert first.commit == claim.request.commit
        with stage_assigned_source(claim, **guest_source) as (other, second):
            assert other != path
            assert first.digest() == second.digest()
        assert not other.exists()
    assert not path.exists()


@pytest.fixture
def guest_source(claim, repository, tmp_path):
    scratch = tmp_path / "private"
    scratch.mkdir(mode=0o700)
    return {
        "repository": "sample/project",
        "root": repository[0],
        "scratch": scratch,
        "policy_digest": claim.request.policy_digest,
    }


@pytest.mark.parametrize("field", ["repository", "policy_digest", "root", "expired"])
def test_assignment_rejects_mismatch_before_staging(guest_source, claim, field):
    if field == "expired":
        claim = claim.model_copy(update={"expires_at": "2000-01-01T00:00:00+00:00"})
    elif field == "root":
        guest_source[field] = Path("relative")
    else:
        guest_source[field] = "other"
    with pytest.raises(SourceRejected), stage_assigned_source(claim, **guest_source):
        pytest.fail("invalid assignment reached consumer")
    assert not list(guest_source["scratch"].iterdir())


def test_assignment_failure_cleanup(guest_source, claim):
    with (
        pytest.raises(RuntimeError, match="consumer"),
        stage_assigned_source(claim, **guest_source),
    ):
        raise RuntimeError("consumer failed")
    assert not list(guest_source["scratch"].iterdir())


@pytest.mark.parametrize("setting", ["MAX_SOURCE_BYTES", "MAX_SOURCE_FILES"])
def test_src_010_exact_and_over_limit(repository, tmp_path, monkeypatch, setting):
    first = commit_file(repository, data=b"x")
    second = commit_file(repository, "extra", b"y")
    monkeypatch.setattr("sandbox_runtime.pinned_source." + setting, 1)
    materialize_pinned_source(repository[0], first, tmp_path / "ok")
    with pytest.raises(SourceRejected, match="size limits"):
        materialize_pinned_source(repository[0], second, tmp_path / "over")
    assert not (tmp_path / "over").exists()


def test_src_011_gitlink_is_not_fetched(repository, tmp_path):
    repo, git = repository
    commit = commit_file(repository)
    git("update-index", "--add", "--cacheinfo", f"160000,{commit},child")
    git("commit", "-qm", "link")
    with pytest.raises(SourceRejected, match="submodules"):
        materialize_pinned_source(repo, git("rev-parse", "HEAD"), tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_source_acquisition_cancels_running_git_process(repository, tmp_path, monkeypatch):
    import threading

    repo, git = repository
    commit = commit_file(repository)
    cancel = threading.Event()
    killed = []

    class Stdout:
        def read(self, _limit):
            cancel.set()
            return b""

    class Process:
        stdout = Stdout()

        def __init__(self):
            self.returncode = None

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def wait(self):
            return self.returncode or -9

        def kill(self):
            killed.append(True)
            self.returncode = -9

    monkeypatch.setattr(
        "sandbox_runtime.pinned_source.subprocess.Popen",
        lambda *args, **kwargs: Process(),
    )
    output = tmp_path / "cancelled-source"
    with pytest.raises(SourceRejected, match="cancelled"):
        materialize_pinned_source(repo, commit, output, cancel_event=cancel)

    assert cancel.is_set()
    assert not output.exists()


def test_stage_rejects_cancelled_lease_before_allocating_workspace(
    guest_source, claim
):
    import threading

    cancel = threading.Event()
    cancel.set()
    with pytest.raises(SourceRejected, match="cancelled"):
        with stage_assigned_source(
            claim, **guest_source, cancel_event=cancel
        ):
            pytest.fail("cancelled assignment reached source staging")
    assert not list(guest_source["scratch"].iterdir())


def test_existing_destination_survives_rejection(repository, tmp_path):
    commit = commit_file(repository)
    marker = tmp_path / "marker"
    marker.write_bytes(b"preserve")
    with pytest.raises(FileExistsError):
        materialize_pinned_source(repository[0], commit, tmp_path)
    assert marker.read_bytes() == b"preserve"
