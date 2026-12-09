"""Verify every public repaired-rehearsal artifact against its committed hashes."""

import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Explicitly regenerate hashes after reviewed evidence changes",
    )
    args = parser.parse_args()
    directory = Path(__file__).parent / "evidence/customer-repair905"
    manifest = directory / "SHA256SUMS.json"
    actual = {
        file.name: hashlib.sha256(file.read_bytes()).hexdigest()
        for file in sorted(directory.iterdir())
        if file.is_file() and file != manifest
    }
    if args.refresh:
        manifest.write_text(json.dumps(actual, indent=2) + "\n", encoding="utf-8")
    expected = json.loads(manifest.read_text(encoding="utf-8"))
    if expected != actual or any(file.is_symlink() for file in directory.iterdir()):
        raise ValueError("Evidence hash, file inventory, or symlink check failed")
    print(f"Verified {len(actual)} public artifact hashes.")


if __name__ == "__main__":
    main()
