"""Content-addressed staging rejects ambiguous inputs and file indirection."""

import os
from hashlib import sha256

import pytest
from workflo_worker_host.agent_graph import check_manifest

pytestmark = pytest.mark.skipif(
    not hasattr(os, "O_NOFOLLOW"), reason="POSIX staging only"
)


@pytest.mark.parametrize("data", [b"[]", b"{", b'{"x":Infinity}', b"\xff"])
def test_invalid_manifest(tmp_path, data):
    name = sha256(data).hexdigest()
    (tmp_path / name).write_bytes(data)
    assert check_manifest(tmp_path, "sha256:" + name) is False


def test_fail_closed_staging(tmp_path):
    data = b"{}"
    name = sha256(data).hexdigest()
    digest = "sha256:" + name
    file = tmp_path / name
    file.write_bytes(data)
    assert check_manifest(tmp_path, digest)
    with pytest.raises(ValueError):
        check_manifest(tmp_path, "../other")
    file.write_bytes(b'{"changed":1}')
    with pytest.raises(ValueError):
        check_manifest(tmp_path, digest)
    file.rename(tmp_path / "other")
    file.symlink_to(tmp_path / "other")
    with pytest.raises(OSError):
        check_manifest(tmp_path, digest)
    large = b" " * 262144 + data
    name = sha256(large).hexdigest()
    (tmp_path / name).write_bytes(large)
    with pytest.raises(ValueError):
        check_manifest(tmp_path, "sha256:" + name)
