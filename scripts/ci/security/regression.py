"""Exercise actual pinned scanners on synthetic public fixtures; never real secrets."""
import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from scan import ROOT, dependency_scan, secret_scan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bin-dir', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--mode', required=True, choices=['secrets', 'dependencies'])
    args = parser.parse_args()
    binary = args.bin_dir.resolve() / ('gitleaks' if args.mode == 'secrets' else 'osv-scanner')
    args.output.mkdir(parents=True, exist_ok=True)
    passed = 0
    with tempfile.TemporaryDirectory(prefix='workflo-scan-regression-') as name:
        source = Path(name)
        for label, vulnerable in [('clean', False), ('deliberate-finding', True)]:
            output = args.output / label
            output.mkdir()
            if args.mode == 'secrets':
                value = 'ghp_' + 'A7b3C9d2E8f4G6h1J5k0L3m7N9p2Q4r6S8t0' if vulnerable else 'public fixture only'
                (source / 'credential.txt').write_text('github_token = "' + value + '"\n')
                code = secret_scan(binary, source, output)
                if vulnerable:
                    for artifact in output.iterdir():
                        if value in artifact.read_text():
                            raise RuntimeError('Synthetic value escaped redaction')
            else:
                (source / 'package-lock.json').write_text(json.dumps({
                    'name': 'public-fixture', 'version': '1.0.0', 'lockfileVersion': 3,
                    'packages': {'': {'name': 'public-fixture', 'version': '1.0.0'},
                                 'node_modules/minimist': {'version': '0.0.8' if vulnerable else '1.2.8'}}}))
                code = dependency_scan(binary, source, output)
            if code != (1 if vulnerable else 0):
                raise RuntimeError(f'{label}: unexpected actual exit {code}')
            if vulnerable and args.mode == 'dependencies':
                report = json.loads((output / 'dependencies.json').read_text())
                if not report.get('results'):
                    raise RuntimeError('Known vulnerable fixture produced no vulnerability report')
            passed += 1
        if args.mode == 'dependencies':
            (source / 'package-lock.json').write_text('{invalid json')
            malformed = args.output / 'malformed-input'
            malformed.mkdir()
            code = dependency_scan(binary, source, malformed)
            if code == 0:
                raise RuntimeError('Malformed lockfile returned success')
            passed += 1
    missing = subprocess.run([sys.executable, str(Path(__file__).with_name('scan.py')),
                              args.mode, '--bin-dir', '/nonexistent-workflo-scanner',
                              '--output', str(args.output / 'missing-tool')],
                             check=False, cwd=ROOT, capture_output=True, text=True)
    (args.output / 'missing-tool.log').write_text(missing.stdout + missing.stderr)
    if missing.returncode == 0:
        raise RuntimeError('Missing scanner returned success')
    passed += 1
    print(f'{args.mode}: {passed} actual-process regression cases passed; zero skipped')


if __name__ == '__main__':
    main()
