"""Create a task-owned hashed Linux CI test environment, never the original checkout."""
import argparse
import json
import os
import platform
import subprocess
import sys
import venv
from pathlib import Path

from lock import CONFIG, HERE, ROOT, inputs, normalize


def guard_workspace():
    if not (ROOT / '.git').is_file() and os.environ.get('GITHUB_ACTIONS') != 'true':
        raise RuntimeError('Use an isolated branch worktree; refusing the original/local checkout')
    if platform.system() != 'Linux' or platform.machine() != 'x86_64' or '.'.join(map(str, sys.version_info[:3])) != CONFIG['python']:
        raise RuntimeError('Frozen CI kit requires Linux amd64 CPython3.11.18; pass that interpreter explicitly')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--venv', required=True, type=Path)
    args = parser.parse_args()
    guard_workspace()
    if (HERE / 'requirements-ci.in').read_text() != inputs():
        raise RuntimeError('CI lock input/source identities differ')
    target = args.venv.resolve()
    common = Path(subprocess.check_output(['git', 'rev-parse', '--git-common-dir'], cwd=ROOT, text=True).strip())
    common = (ROOT / common).resolve()
    original = common.parent
    if target.is_relative_to(original) and not target.is_relative_to(original / '.worktrees/.toolchains'):
        raise RuntimeError('Use the isolated .worktrees/.toolchains path or an explicit temporary environment')
    if target == ROOT or ROOT.is_relative_to(target):
        raise RuntimeError('Environment cannot replace or contain source')
    marker = target / '.workflo-foundation.json'
    identity = {'source': str(ROOT.resolve()), 'python': CONFIG['python']}
    if target.exists():
        if not marker.is_file() or json.loads(marker.read_text()) != identity:
            raise RuntimeError('Refusing to change an environment not owned by this task worktree')
    else:
        venv.EnvBuilder(with_pip=True).create(target)
        marker.write_text(json.dumps(identity) + '\n')
    python = target / 'bin/python'
    env = {key: value for key, value in os.environ.items() if not key.startswith(('PIP_', 'UV_'))}
    env['PIP_CONFIG_FILE'] = os.devnull
    subprocess.run([str(python), '-m', 'pip', 'install', '--require-hashes', '--only-binary=:all:',
                    '--index-url=https://pypi.org/simple', '-r', str(HERE / 'requirements-ci.txt')],
                   cwd=ROOT, env=env, check=True)
    command = [str(python), '-m', 'pip', 'install', '--no-deps', '--no-build-isolation']
    for relative in CONFIG['projects']:
        command += ['-e', relative]
    subprocess.run(command, cwd=ROOT, env=env, check=True)
    subprocess.run([str(python), '-m', 'pip', 'check'], cwd=ROOT, env=env, check=True)
    installed = json.loads(subprocess.check_output([str(python), '-m', 'pip', 'list', '--format=json'], cwd=ROOT, env=env))
    versions = {normalize(item['name']): item['version'] for item in installed}
    baseline = ROOT / 'docs/pilot/evidence/P3.5/results/packages.log'
    for line in baseline.read_text().splitlines():
        if '==' not in line or line.startswith('-e'):
            continue
        name, version = line.split('==', 1)
        if versions.get(normalize(name)) != version:
            raise RuntimeError(f'Observed P3.5 pin changed: {name}')
    print(f'PASS: hashed external wheels, {len(CONFIG["projects"])} local projects, dependency consistency and retained P3.5 pins')


if __name__ == '__main__':
    main()
