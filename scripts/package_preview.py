"""Produce a deterministic source installer from the checked-out Git commit."""

import argparse
import hashlib
import subprocess
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PATHS = (
    "preview.ps1",
    "scripts/preview.py",
    "scripts/preview-requirements.txt",
    "scripts/preview_launcher_browser.py",
    "scripts/preview_enterprise_trial.py",
    "scripts/preview_enterprise_browser.py",
    "apps/control-plane/app/__init__.py",
    "apps/control-plane/app/preview.py",
    "apps/control-plane/app/preview_checks.py",
    "apps/control-plane/tests/test_preview.py",
    "packages/workflo-schema/src/workflo_schema",
    "apps/dashboard",
    "docs/pilot/WINDOWS-PREVIEW.md",
    "LICENSE",
)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def package(target):
    commit = git("rev-parse", "HEAD").decode().strip()
    files = (
        git("ls-tree", "-r", "--name-only", commit, "--", *PATHS).decode().splitlines()
    )
    if any(not any(f == p or f.startswith(p + "/") for f in files) for p in PATHS):
        raise ValueError("Missing installer input")
    with ZipFile(target, "w") as archive:
        for name in sorted(files):
            archive.writestr(
                ZipInfo("Workflo/" + name), git("show", f"{commit}:{name}")
            )
        archive.writestr(ZipInfo("Workflo/COMMIT.txt"), commit + "\n")
    print(hashlib.sha256(target.read_bytes()).hexdigest(), target.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    package(parser.parse_args().output)
