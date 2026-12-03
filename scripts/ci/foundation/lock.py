"""Generate/check the Linux CPython3.11 CI kit; preserve observed P3.5 pins."""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CONFIG = json.loads((HERE / 'toolchain.json').read_text())


def normalize(name):
    return re.sub(r'[-_.]+', '-', name).lower()


def inputs():
    projects = []
    identities = []
    for relative in CONFIG['projects']:
        path = ROOT / relative / 'pyproject.toml'
        data = path.read_bytes()
        projects.append(tomllib.loads(data.decode()))
        identities.append(f'# {hashlib.sha256(data).hexdigest()}  {relative}/pyproject.toml')
    local = {normalize(project['project']['name']) for project in projects}
    requirements = set(CONFIG['build_tools'])
    for project in projects:
        metadata = project['project']
        deps = metadata.get('dependencies', []) + metadata.get('optional-dependencies', {}).get('dev', [])
        if metadata['name'] == 'workflo-control-plane':
            deps += metadata.get('optional-dependencies', {}).get('postgres', [])
        for requirement in deps:
            match = re.match(r'([A-Za-z0-9][A-Za-z0-9._-]*)', requirement)
            if not match:
                raise RuntimeError('Unrecognized declared requirement')
            if normalize(match.group(1)) not in local:
                requirements.add(requirement)
    baseline = ROOT / 'docs/pilot/evidence/P3.5/results/packages.log'
    identities.append(f'# {hashlib.sha256(baseline.read_bytes()).hexdigest()}  P3.5/results/packages.log')
    for line in baseline.read_text().splitlines():
        if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*==[^\s]+', line):
            requirements.add(line)
    return ('# Linux amd64 CPython3.11 foundation CI test kit; not a production deployment lock.\n'
            '# Frozen source input identities; regenerate explicitly after a reviewed input change.\n'
            + '\n'.join(identities) + '\n' + '\n'.join(sorted(requirements)) + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['generate', 'check'])
    parser.add_argument('--uv', default='uv')
    args = parser.parse_args()
    expected = inputs()
    path = HERE / 'requirements-ci.in'
    if args.mode == 'check':
        if path.read_text() != expected:
            raise RuntimeError('CI input identities/requirements changed; regenerate and review the lock')
        print('PASS: fourteen project declarations and observed P3.5 pins match locked inputs')
        return
    path.write_text(expected)
    with tempfile.TemporaryDirectory(prefix='workflo-lock-config-') as name:
        config = Path(name) / 'uv.toml'
        config.write_text('')
        subprocess.run([args.uv, 'pip', 'compile', str(path), '--generate-hashes',
                        '--python-version=' + CONFIG['python'], '--python-platform=x86_64-manylinux_2_28',
                        '--python', sys.executable, '--no-python-downloads',
                        '--only-binary=:all:', '--default-index=https://pypi.org/simple',
                        '--config-file', str(config), '--no-annotate', '--no-header',
                        '--output-file', str(HERE / 'requirements-ci.txt')], cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
