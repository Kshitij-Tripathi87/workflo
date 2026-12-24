"""Offline dependency fixture shared by unit and Linux integration tests."""
import hashlib
import zipfile

import pytest



@pytest.fixture
def make_wheel():
    return _make_wheel


def _make_wheel(tmp_path, extra=None, requires=""):
    from sandbox_runtime.config import DepConfig

    repo = tmp_path / "repo"
    wheels = repo / "workflo-wheels"
    wheels.mkdir(parents=True)
    wheel = wheels / "sample-1.0-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as z:
        z.writestr("sample/__init__.py", "VALUE = 42\n")
        z.writestr("sample-1.0.dist-info/METADATA",
                   "Metadata-Version: 2.1\nName: sample\nVersion: 1.0\n" + requires)
        z.writestr("sample-1.0.dist-info/WHEEL",
                   "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n")
        z.writestr("sample-1.0.dist-info/RECORD", "")
        if extra:
            z.writestr(extra, "raise Exception('not executable')")
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    (repo / "requirements.txt").write_text(f"sample==1.0 --hash=sha256:{digest}\n")
    return DepConfig(repo_path=repo, cache_dir=tmp_path / "prepared-site")
