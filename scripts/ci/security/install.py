"""Install only pinned, digest-verified scan tools; Linux amd64, no privilege needed."""
import argparse
import hashlib
import io
import json
import platform
import subprocess
import tarfile
import urllib.request
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dest', required=True, type=Path)
    parser.add_argument('tools', nargs='+', choices=['gitleaks', 'osv-scanner', 'syft'])
    args = parser.parse_args()
    if platform.system() != 'Linux' or platform.machine() not in ('x86_64', 'amd64'):
        raise RuntimeError('Pinned scan toolchain supports Linux amd64 only')
    pins = json.loads(Path(__file__).with_name('tools.json').read_text())['tools']
    args.dest.mkdir(parents=True, exist_ok=True)
    for name in args.tools:
        pin = pins[name]
        archive = args.dest / (pin['sha256'] + '.download')
        if not archive.exists():
            request = urllib.request.Request(pin['url'], headers={'User-Agent': 'workflo-foundation-audit'})
            with urllib.request.urlopen(request, timeout=60) as response:
                data = response.read(128 * 1024 * 1024 + 1)
            if len(data) > 128 * 1024 * 1024:
                raise RuntimeError('Scan tool download exceeds bound')
            if hashlib.sha256(data).hexdigest() != pin['sha256']:
                raise RuntimeError(f'{name}: download digest mismatch')
            archive.write_bytes(data)
        data = archive.read_bytes()
        if hashlib.sha256(data).hexdigest() != pin['sha256']:
            raise RuntimeError(f'{name}: cached archive digest mismatch')
        if pin['archive_member']:
            with tarfile.open(fileobj=io.BytesIO(data), mode='r:gz') as package:
                member = package.getmember(pin['archive_member'])
                if not member.isfile() or member.size > 256 * 1024 * 1024:
                    raise RuntimeError('Invalid executable archive member')
                executable = package.extractfile(member).read()
        else:
            executable = data
        target = args.dest / name
        target.write_bytes(executable)
        target.chmod(0o755)
        result = subprocess.run([str(target), *pin['version_args']], check=False, capture_output=True, text=True, timeout=30)
        if result.returncode or pin['version'] not in result.stdout:
            raise RuntimeError(f'{name}: version verification failed')
        print(json.dumps({'tool': name, 'version': pin['version'], 'url': pin['url'],
                          'artifact_sha256': pin['sha256'],
                          'executable_sha256': hashlib.sha256(executable).hexdigest()}))


if __name__ == '__main__':
    main()
