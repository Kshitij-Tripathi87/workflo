"""Refresh reviewed public resilience evidence hashes or verify their inventory."""

import argparse
import hashlib
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args()
    total = 0
    for name in ["resilience01", "resilience02", "resilience03", "resilience04"]:
        folder = Path(__file__).parent / ("evidence/customer-" + name)
        manifest = folder / "SHA256SUMS.json"
        if any(file.is_symlink() for file in folder.rglob("*")):
            raise ValueError("Unexpected symlink in public evidence")
        actual = {
            file.relative_to(folder).as_posix(): hashlib.sha256(
                file.read_bytes()
            ).hexdigest()
            for file in sorted(folder.rglob("*"))
            if file.is_file() and file != manifest
        }
        if args.refresh and name in ["resilience03", "resilience04"]:
            manifest.write_text(json.dumps(actual, indent=2) + "\n", encoding="utf-8")
        expected = json.loads(manifest.read_text(encoding="utf-8"))
        if actual != expected:
            raise ValueError("Public artifact hash or inventory mismatch: " + name)
        total += len(actual)
    print(
        f"Verified {total} public resilience artifact hashes; setup-attempt manifests preserved."
    )


if __name__ == "__main__":
    main()
