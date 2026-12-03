"""Verify the official pinned Go archive and every installed distribution file."""
import argparse
import hashlib
import json
import os
import platform
import subprocess
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', required=True, type=Path)
    parser.add_argument('--go-root', required=True, type=Path)
    args = parser.parse_args()
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        raise RuntimeError('This artifact pin is Linux amd64 only')
    pin = json.loads((HERE / 'toolchain.json').read_text())['go']
    data = args.archive.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if sha != pin['sha256']:
        raise RuntimeError('Official Go archive SHA256 mismatch')
    verified = 0
    expected = set()
    with tarfile.open(args.archive, 'r:gz') as archive:
        for member in archive:
            if member.isdir():
                continue
            if not member.isfile() or not member.name.startswith('go/'):
                raise RuntimeError('Unexpected archive member')
            relative = Path(member.name).relative_to('go')
            expected.add(relative.as_posix())
            target = args.go_root / relative
            if not target.resolve().is_relative_to(args.go_root.resolve()) or target.is_symlink():
                raise RuntimeError('Unexpected installed Go path')
            content = archive.extractfile(member).read()
            if not target.is_file() or hashlib.sha256(target.read_bytes()).digest() != hashlib.sha256(content).digest():
                raise RuntimeError(f'Installed Go file differs from official archive: {relative}')
            verified += 1
    actual = {path.relative_to(args.go_root).as_posix() for path in args.go_root.rglob('*')
              if path.is_file() or path.is_symlink()}
    if actual != expected:
        raise RuntimeError('Installed Go distribution contains unexpected or missing paths')
    environment = dict(os.environ, GOROOT=str(args.go_root.resolve()), GOTOOLCHAIN='local')
    result = subprocess.run([str(args.go_root / 'bin/go'), 'version'], check=True,
                            env=environment, capture_output=True, text=True)
    if f'go{pin["version"]} linux/amd64' not in result.stdout:
        raise RuntimeError('Installed Go version mismatch')
    print(json.dumps({'url': pin['url'], 'archive_sha256': sha,
                      'distribution_files_verified': verified, 'exact_file_inventory': True,
                      'version': result.stdout.strip(),
                      'scope': 'fresh observed official archive/file identity, not historical wheel or release acceptance'}))


if __name__ == '__main__':
    main()
