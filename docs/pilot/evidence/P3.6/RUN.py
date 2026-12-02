"""Retain actual foundation-tool commands/results without changing source inputs."""
from datetime import datetime, timezone
import os
from pathlib import Path
import shlex
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BIN = ROOT.parent / '.toolchains/security'
SCRIPT = ROOT / 'scripts/ci/security'
RESULTS = HERE / 'results'
RESULTS.mkdir(exist_ok=True)
phase = sys.argv[1]


def run(label, command):
    start = datetime.now(timezone.utc).isoformat()
    env = dict(os.environ, SYFT_CHECK_FOR_APP_UPDATE='false', PYTHONDONTWRITEBYTECODE='1')
    result = subprocess.run([str(x) for x in command], cwd=ROOT, env=env,
                            capture_output=True, text=True, timeout=900)
    (RESULTS / (label + '.log')).write_text(result.stdout + result.stderr)
    with (HERE / 'commands.log').open('a') as record:
        record.write(f'UTC: {start}\nCWD: {ROOT}\nENV: SYFT_CHECK_FOR_APP_UPDATE=false PYTHONDONTWRITEBYTECODE=1\nCOMMAND: {shlex.join([str(x) for x in command])}\nACTUAL EXIT: {result.returncode}\nOUTPUT: results/{label}.log\n\n')
    print(f'{label}: actual exit {result.returncode}', flush=True)
    return result.returncode


if phase == 'tools':
    raise SystemExit(run('installed-tool-identities', ['python3', SCRIPT / 'install.py', '--dest', BIN,
                                                     'gitleaks', 'osv-scanner', 'syft']))
if phase in ('regression', 'regression-final'):
    exits = []
    for mode in ('secrets', 'dependencies'):
        label = phase + '-' + mode
        exits.append(run(label, ['python3', SCRIPT / 'regression.py', '--mode', mode,
                                '--bin-dir', BIN, '--output', RESULTS / label]))
    raise SystemExit(next((code for code in exits if code), 0))
if phase == 'scan':
    exits = []
    for mode in ('secrets', 'dependencies', 'sbom'):
        exits.append(run('actual-' + mode, ['python3', SCRIPT / 'scan.py', mode,
                                          '--bin-dir', BIN, '--output', RESULTS / ('actual-' + mode)]))
    raise SystemExit(next((code for code in exits if code), 0))
if phase == 'sbom-final':
    raise SystemExit(run('sbom-final', ['python3', SCRIPT / 'scan.py', 'sbom',
                                      '--bin-dir', BIN, '--output', RESULTS / 'sbom-final']))
raise SystemExit('Unknown phase')
