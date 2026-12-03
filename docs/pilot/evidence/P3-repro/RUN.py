"""Capture reproducible foundation setup/check evidence in isolated environments."""
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
TOOLS = ROOT.parent / '.toolchains'
PYTHON = TOOLS / 'python/cpython-3.11.18-linux-x86_64-gnu/bin/python3'
ENVIRONMENT = TOOLS / 'foundation-impl-p3-repro'
SCRIPT = ROOT / 'scripts/ci/foundation'
RESULTS = HERE / 'results'
RESULTS.mkdir(exist_ok=True)
phase = sys.argv[1]
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
ENV['PATH'] = ':'.join([str(TOOLS / 'pnpm/node_modules/.bin'), str(TOOLS / 'go/bin'), str(Path.home() / '.local/bin'), ENV['PATH']])


def run(label, command, cwd=ROOT, overrides=None):
    destination = RESULTS / (label + '.log')
    if destination.exists():
        raise RuntimeError('Refusing to overwrite ' + label)
    started = datetime.now(timezone.utc).isoformat()
    env = dict(ENV, **(overrides or {}))
    result = subprocess.run([str(x) for x in command], cwd=cwd, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1800)
    run.last = result.stdout.decode(errors='replace')
    destination.write_text(run.last)
    with (HERE / ('commands-' + phase + '.log')).open('a') as record:
        record.write(f'UTC: {started}\nCWD: {cwd}\nENV: PYTHONDONTWRITEBYTECODE=1; PATH prepends approved pnpm/bin, go/bin and local uv\nOVERRIDES: {shlex.join([k + "=" + v for k, v in (overrides or {}).items()])}\nCOMMAND: {shlex.join([str(x) for x in command])}\nACTUAL EXIT: {result.returncode}\nOUTPUT: results/{label}.log\n\n')
    print(f'{label}: actual exit {result.returncode}', flush=True)
    return result.returncode


if phase in ('lock', 'lock-repeat'):
    before = hashlib.sha256((SCRIPT / 'requirements-ci.txt').read_bytes()).hexdigest()
    code = run(phase + '-generate', [PYTHON, SCRIPT / 'lock.py', 'generate', '--uv', str(Path.home() / '.local/bin/uv')])
    if code:
        raise SystemExit(code)
    after = hashlib.sha256((SCRIPT / 'requirements-ci.txt').read_bytes()).hexdigest()
    (RESULTS / (phase + '-identity.json')).write_text(__import__('json').dumps({'first_lock_sha256': before, 'repeat_sha256': after, 'identical': before == after}) + '\n')
    raise SystemExit(run(phase + '-input-check', [PYTHON, SCRIPT / 'lock.py', 'check']))
if phase in ('setup', 'setup-repeat'):
    code = run(phase, [PYTHON, SCRIPT / 'setup.py', '--venv', ENVIRONMENT])
    if code:
        raise SystemExit(code)
    raise SystemExit(run(phase + '-freeze', [ENVIRONMENT / 'bin/python', '-m', 'pip', 'freeze', '--all']))
if phase in ('go', 'go-final'):
    raise SystemExit(run('official-' + phase + '-distribution', [PYTHON, SCRIPT / 'toolchain.py',
                                                   '--archive', TOOLS / 'dl/go1.25.5.linux-amd64.tar.gz',
                                                   '--go-root', TOOLS / 'go']))
if phase in ('node', 'node-retry', 'node-final'):
    raise SystemExit(run(phase + '-pnpm-frozen-install', ['pnpm', 'install', '--frozen-lockfile', '--ignore-scripts']))
if phase == 'guidance':
    code = run('turbo-package', ['node', '-p', 'require.resolve("turbo/package.json")'])
    if code:
        raise SystemExit(code)
    package = Path(run.last.strip()).parent
    raise SystemExit(run('turbo-readme', [PYTHON, '-c', 'from pathlib import Path; import sys; print(Path(sys.argv[1]).read_text())', package / 'docs/README.md']))
if phase == 'guidance-run':
    package = Path((RESULTS / 'turbo-package.log').read_text().strip()).parent
    (RESULTS / 'baseline-run-source.py.txt').write_bytes((SCRIPT / 'run.py').read_bytes())
    raise SystemExit(run('turbo-run-reference', [PYTHON, '-c', 'from pathlib import Path; import sys; print(Path(sys.argv[1]).read_text())', package / 'docs/reference/run.mdx']))
if phase == 'negative':
    with tempfile.TemporaryDirectory(prefix='workflo-foundation-negative-') as name:
        directory = Path(name)
        bad = directory / 'invalid-requirements.txt'
        bad.write_text('wheel==0.48.0 --hash=sha256:' + '0' * 64 + '\n')
        code = run('bad-wheel-hash', [ENVIRONMENT / 'bin/python', '-m', 'pip', 'download',
                                     '--no-deps', '--only-binary=:all:', '--require-hashes',
                                     '--index-url=https://pypi.org/simple', '-r', bad, '-d', directory / 'wheels'],
                   overrides={'PIP_CONFIG_FILE': os.devnull})
        if code != 1 or 'DO NOT MATCH THE HASHES' not in run.last:
            raise RuntimeError('Hash failure did not propagate as expected')
        bad.write_text('invalid archive')
        code = run('bad-go-hash', [PYTHON, SCRIPT / 'toolchain.py', '--archive', bad, '--go-root', TOOLS / 'go'])
        if code != 1 or 'SHA256 mismatch' not in run.last:
            raise RuntimeError('Go archive hash mismatch did not fail')
    code = run('missing-pnpm-root', ['make', 'test-ts', 'PYTHON=' + str(PYTHON), 'PNPM=/nonexistent-workflo-pnpm',
                                    'FOUNDATION_ENV=' + str(ENVIRONMENT), 'REPORT_DIR=' + str(RESULTS / 'missing-pnpm')])
    if code == 0:
        raise RuntimeError('Root target masked the missing tool')
    code = run('shell-check-failure', ['bash', 'scripts/check.sh', 'PYTHON=/nonexistent-workflo-python'])
    if code == 0:
        raise RuntimeError('Shell wrapper masked the command failure')
    code = run('rls-url-missing-root', ['make', 'test-rls', 'PYTHON=' + str(PYTHON),
                                       'FOUNDATION_ENV=' + str(ENVIRONMENT), 'REPORT_DIR=' + str(RESULTS / 'missing-url')],
               overrides={'WORKFLO_TEST_POSTGRES_URL': ''})
    if code == 0 or 'actual exit 1' not in run.last:
        raise RuntimeError('Missing PostgreSQL URL was hidden')
    print('Five actual negative cases passed; gate failures retained, not converted in production checks', flush=True)
    raise SystemExit(0)
if phase == 'ts-fresh':
    raise SystemExit(run('make-ts-fresh', ['make', 'test-ts', 'FRESH=1', 'PYTHON=' + str(PYTHON),
                                         'FOUNDATION_ENV=' + str(ENVIRONMENT),
                                         'REPORT_DIR=' + str(RESULTS / 'ts-fresh')]))
if phase == 'versions':
    for label, command in [('python', [PYTHON, '--version']), ('node', ['node', '--version']),
                            ('pnpm', ['pnpm', '--version']), ('uv', [str(Path.home() / '.local/bin/uv'), '--version'])]:
        if run(label + '-version', command):
            raise SystemExit(1)
    raise SystemExit(0)
if phase == 'baseline':
    pg = TOOLS / 'pg16/bin'
    host = Path(tempfile.mkdtemp(prefix='workflo-repro-pg-'))
    data = host / 'data'
    password = host / 'password'
    password.write_text('ci-admin\n')
    password.chmod(0o600)
    try:
        code = run('pg-init', [pg / 'initdb', '-D', data, '-A', 'scram-sha-256', '--no-locale', '-U', 'postgres', '--pwfile', password])
    finally:
        password.unlink(missing_ok=True)
    if code:
        raise SystemExit(code)
    code = run('pg-start', [pg / 'pg_ctl', '-D', data, '-l', host / 'server.log', '-o', '-h 127.0.0.1 -p 55433', '-w', 'start'])
    if code:
        raise SystemExit(code)
    try:
        code = run('pg-roles', [pg / 'psql', '-X', '-v', 'ON_ERROR_STOP=1', '-h', '127.0.0.1', '-p', '55433', '-U', 'postgres', '-d', 'postgres', '-f',
                                ROOT / 'apps/control-plane/tests/postgres_ci_setup.sql'], overrides={'PGPASSWORD': 'ci-admin'})
        if code:
            raise SystemExit(code)
        code = run('pg-bootstrap', [ENVIRONMENT / 'bin/python', '-m', 'app.db.bootstrap_schema'], ROOT / 'apps/control-plane',
                   {'DATABASE_URL': 'postgresql+asyncpg://workflo_owner:ci-owner@127.0.0.1:55433/workflo_rls_ci'})
        if code:
            raise SystemExit(code)
        code = run('make-baseline', ['make', 'baseline', 'PYTHON=' + str(PYTHON),
                                     'FOUNDATION_ENV=' + str(ENVIRONMENT), 'GO=' + str(TOOLS / 'go/bin/go'),
                                     'REPORT_DIR=' + str(RESULTS / 'baseline')],
                   overrides={'WORKFLO_TEST_POSTGRES_URL': 'postgresql+asyncpg://workflo_runtime:ci-runtime@127.0.0.1:55433/workflo_rls_ci'})
    finally:
        stopped = run('pg-stop', [pg / 'pg_ctl', '-D', data, '-m', 'fast', '-w', 'stop'])
        if stopped:
            raise RuntimeError('Test PostgreSQL shutdown failed')
    raise SystemExit(code)
raise SystemExit('Unknown phase')
