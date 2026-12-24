"""Trusted entry point executed only inside the offline preparation namespace."""
from pathlib import Path
import resource
import shutil
import stat
import sys
import zipfile


def main():
    resource.setrlimit(resource.RLIMIT_AS, (512 << 20, 512 << 20))
    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    resource.setrlimit(resource.RLIMIT_FSIZE, (128 << 20, 128 << 20))
    sys.path.insert(0, "/tools")
    from pip._internal.cli.main import main as pip_main
    from pip._vendor.packaging.requirements import Requirement
    from email.parser import BytesParser

    size = count = 0
    paths = set()
    for wheel in Path("/inputs").glob("*.whl"):
        with zipfile.ZipFile(wheel) as archive:
            for entry in archive.infolist():
                path = Path(entry.filename)
                count += 1
                size += entry.file_size
                if count > 10000 or size > 128 << 20:
                    raise ValueError("wheel budget exceeded")
                if (path.is_absolute() or ".." in path.parts or "\\" in entry.filename
                        or stat.S_ISLNK(entry.external_attr >> 16)
                        or path.suffix.lower() in {".pth", ".so", ".pyd", ".pyc"}
                        or path.name.lower() in {"sitecustomize.py", "usercustomize.py"}
                        or any(part.endswith(".data") for part in path.parts)):
                    raise ValueError("unsupported wheel entry")
                if entry.is_dir():
                    continue
                if path in paths:
                    raise ValueError("overlapping wheel files")
                paths.add(path)
                if path.name == "METADATA":
                    metadata = BytesParser().parsebytes(archive.read(entry))
                    if any(Requirement(req).url for req in metadata.get_all("Requires-Dist", [])):
                        raise ValueError("direct URLs are disabled")

    # Only pure wheels from the staged lock. Never import the target or
    # process its site configuration. Pip checks transitive pins and hashes.
    result = pip_main([
        "--isolated", "--disable-pip-version-check", "--no-cache-dir",
        "install", "--no-index", "--no-input", "--ignore-installed",
        "--only-binary=:all:", "--require-hashes", "--no-compile",
        "--find-links=/inputs", "-r", "/inputs/requirements.txt", "--target=/tmp/site",
    ])
    if result:
        return result
    for path in Path("/tmp/site").rglob("*"):
        if path.is_symlink():
            raise ValueError("unexpected symlink")
    shutil.copytree("/tmp/site", "/out", dirs_exist_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
