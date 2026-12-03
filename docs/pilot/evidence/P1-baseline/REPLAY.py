"""C1 evidence replay; run with python3 from the Ubuntu WSL distribution.

Only evidence files and temporary diagnostic fixtures are written in the tree.
No historical process exit code is reconstructed from printed test results.
"""
import datetime
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

EVIDENCE = Path(__file__).resolve().parent
ROOT = EVIDENCE.parents[3]
TOOLS = ROOT.parent / '.toolchains'
OUT = EVIDENCE / 'replay'
OUT.mkdir(exist_ok=True)
LOG = EVIDENCE / 'commands.log'
ENV = os.environ.copy()
ENV['PATH'] = ':'.join([str(TOOLS / 'go/bin'), str(TOOLS / 'pg16/bin'),
    str(TOOLS / 'pnpm/node_modules/.bin'), str(Path.home() / '.local/bin'), ENV['PATH']])
ENV['TURBO_TELEMETRY_DISABLED'] = '1'
ENV['CI'] = 'true'
STATE = TOOLS / 'c1-replay'
STATE.mkdir(exist_ok=True)
PY = str(STATE / 'venv/bin/python')
PNPM = str(TOOLS / 'pnpm/node_modules/.bin/pnpm')

def clean(value):
    return value.replace(str(ROOT), '<worktree>').replace(str(ROOT.parent.parent), '<repo>').replace(str(Path.home()), '<home>')

def initialize_log():
    LOG.write_text('C1 fresh replay, not a reconstruction of historical exit codes.\n'
    'UTC start: ' + datetime.datetime.now(datetime.timezone.utc).isoformat() + '\n'
    'Base: f598cd9bd1338bfb714f28ea12755f6b0af886a7\n'
    'Environment class: MOCK_TESTED / LOCAL_INTEGRATION_TESTED; no KVM claim.\n'
    'Paths below use <worktree>, <repo>, <home> substitutions.\n'
    'Only explicitly listed environment overrides are recorded; ambient secrets are never dumped.\n'
    'Old evidence is retained unchanged. Missing historical exit codes remain unknown.\n\n')

def run(name, args, cwd=ROOT, overrides=None, timeout=1200):
    base_name = name
    attempt = 2
    while (OUT / (name + '.log')).exists():
        name = f'{base_name}-attempt-{attempt}'
        attempt += 1
    env = ENV.copy()
    env.update(overrides or {})
    with LOG.open('a') as log:
        log.write('UTC: ' + datetime.datetime.now(datetime.timezone.utc).isoformat() + '\n')
        log.write('CWD: ' + clean(str(cwd)) + '\n')
        log.write('ENV: ' + clean(shlex.join([f'{k}={v}' for k, v in (overrides or {}).items()])) + '\n')
        log.write('COMMAND: ' + clean(shlex.join([str(a) for a in args])) + '\n')
    try:
        result = subprocess.run(args, cwd=cwd, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, timeout=timeout)
        code = result.returncode
        output = result.stdout.decode(errors='replace')
    except subprocess.TimeoutExpired as error:
        code = 'TIMEOUT (no normal process exit)'
        output = (error.stdout or b'').decode(errors='replace')
    except OSError as error:
        code = 'NOT STARTED (OS error, no process exit)'
        output = str(error)
    (OUT / (name + '.log')).write_text(clean(output))
    with LOG.open('a') as log:
        log.write(f'ACTUAL EXIT CODE: {code}\nOUTPUT: replay/{name}.log\n\n')
    print(f'{name}: exit {code}', flush=True)
    return code

def require(name, args, **kwargs):
    if run(name, args, **kwargs) != 0:
        raise RuntimeError('Prerequisite failed: ' + name)

def main():
    for name, args in [('kernel', ['uname','-srmo']), ('os', ['cat','/etc/os-release']),
        ('node-version', ['node','--version']), ('pnpm-version', [PNPM,'--version']),
        ('uv-version', ['uv','--version']), ('go-version', ['go','version']),
        ('postgres-version', ['postgres','--version']), ('python-bootstrap', [sys.executable,'--version'])]:
        require(name, args)
    # Resolve and read the documentation of the installed Turbo version.
    require('turbo-resolve', ['node','-p', "require.resolve('turbo/package.json')"])
    turbo_json = Path(subprocess.check_output(['node','-p', "require.resolve('turbo/package.json')"], cwd=ROOT, env=ENV, text=True).strip())
    require('turbo-docs', ['cat', str(turbo_json.parent / 'docs/README.md')])
    require('venv', ['uv','venv','--python',str(TOOLS / 'python/cpython-3.11.18-linux-x86_64-gnu/bin/python3'), str(STATE/'venv')])
    packages = ['packages/workflo-schema','packages/workflo-utils','packages/sandbox-isolation',
        'packages/sandbox-runtime','supervisor','packages/probe-engine','packages/cortex-auth',
        'apps/sandbox-executor','apps/workflo-cli[dev]','apps/control-plane[dev]',
        'workflo-ai-integration','apps/worker-engine','worker']
    require('install', ['uv','pip','install','--python',PY,'pytest','pytest-asyncio','pytest-timeout','pytest-cov',
        *[item for package in packages for item in ('-e', package)]])
    require('python-version', [PY,'--version'])
    require('python-packages', ['uv','pip','freeze','--python',PY])
    require('js-tool-versions', [PNPM,'exec','vitest','--version'], cwd=ROOT/'packages/db')
    run('schema-export', [PY,'packages/workflo-schema/scripts/export_schemas.py','--check'])
    suites = [('schema',ROOT,['packages/workflo-schema/tests']),
        ('python-cli',ROOT/'apps/workflo-cli',['tests/','--timeout=120']),
        ('control-plane',ROOT/'apps/control-plane',[]),
        ('worker-engine',ROOT,['apps/worker-engine/tests']),
        ('gateway',ROOT,['packages/sandbox-runtime/tests/test_gateway_smoke.py']),
        ('worker',ROOT,['worker/tests'])]
    for name, cwd, tests in suites:
        run(name, [PY,'-m','pytest','-q',*tests], cwd=cwd)
    go = ROOT/'apps/workflo-cli-go'
    run('go-test', ['go','test','-race','-count=1','-json','./...'], cwd=go)
    run('gofmt', ['gofmt','-l','cmd','internal'], cwd=go)
    run('go-vet', ['go','vet','./...'], cwd=go)
    for goos, arch in [('linux','amd64'),('darwin','arm64'),('windows','amd64')]:
        run('go-build-'+goos, ['go','build','-trimpath','-o',f'/tmp/workflo-c1-{goos}','./cmd/workflo'], cwd=go,
            overrides={'CGO_ENABLED':'0','GOOS':goos,'GOARCH':arch})
    # Force fresh tasks without editing turbo configuration or running cached tests.
    run('pnpm-check', [PNPM,'check'], overrides={'TURBO_FORCE':'true'})
    for package in ['db','events','executor']:
        cwd = ROOT/'packages'/package
        test = cwd/'tests/c1-exitcode-diagnostic.test.ts'
        config = cwd/'c1-no-setup.config.ts'
        if test.exists() or config.exists():
            raise RuntimeError('Refusing to overwrite a pre-existing diagnostic')
        try:
            test.write_text('import { test, expect } from "vitest";\ntest("C1 deliberate failure", () => { expect(1).toBe(2); });\n')
            config.write_text('export default { test: { pool: "forks" } };\n')
            run('vitest-'+package+'-with-setup', [PNPM,'exec','vitest','run',str(test.relative_to(cwd))], cwd=cwd)
            run('vitest-'+package+'-without-setup', [PNPM,'exec','vitest','run','--config',config.name,str(test.relative_to(cwd))], cwd=cwd)
        finally:
            test.unlink(missing_ok=True)
            config.unlink(missing_ok=True)
    postgres()

def postgres(restored=False):
    # The normal control-plane dev extra omits this real-PG integration dependency.
    suffix = '-restored' if restored else ''
    if restored:
        if not Path(PY).exists():
            require('venv-restored', ['uv','venv','--python',str(TOOLS/'python/cpython-3.11.18-linux-x86_64-gnu/bin/python3'),str(STATE/'venv')])
        require('install-control-plane-restored', ['uv','pip','install','--python',PY,'asyncpg','-e','packages/workflo-schema','-e','packages/workflo-utils','-e','packages/sandbox-isolation','-e','apps/sandbox-executor','-e','apps/control-plane[dev]'])
    require('install-asyncpg'+suffix, ['uv','pip','install','--python',PY,'asyncpg'])
    require('python-packages-postgres', ['uv','pip','freeze','--python',PY])
    # PostgreSQL requires native Linux permission semantics, unavailable on DrvFS.
    # Create, use and stop the cluster in this single invocation.
    pgdata = Path(tempfile.mkdtemp(prefix='workflo-c1-pg-'))
    require('pg-init'+suffix, ['initdb','-D',str(pgdata),'-A','trust','--no-locale','-U','c1_admin'])
    require('pg-start'+suffix, ['pg_ctl','-D',str(pgdata),'-l',str(pgdata/'server.log'),'-o','-h 127.0.0.1 -p 55432','-w','start'])
    try:
        admin = ['psql','-X','-h','127.0.0.1','-p','55432','-U','c1_admin','-d','postgres','-v','ON_ERROR_STOP=1']
        require('pg-roles'+suffix, [*admin,'-c','CREATE ROLE workflo_owner LOGIN NOSUPERUSER NOBYPASSRLS; CREATE ROLE workflo_runtime LOGIN NOSUPERUSER NOBYPASSRLS;'])
        require('pg-database'+suffix, [*admin,'-c','CREATE DATABASE workflo_c1 OWNER workflo_owner;'])
        cp = ROOT/'apps/control-plane'
        require('pg-bootstrap'+suffix, [PY,'-m','app.db.bootstrap_schema'], cwd=cp,
            overrides={'DATABASE_URL':'postgresql+asyncpg://workflo_owner@127.0.0.1:55432/workflo_c1'})
        owner = ['psql','-X','-h','127.0.0.1','-p','55432','-U','workflo_owner','-d','workflo_c1','-v','ON_ERROR_STOP=1']
        require('pg-grants', [*owner,'-c','GRANT USAGE ON SCHEMA public TO workflo_runtime; GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO workflo_runtime; GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO workflo_runtime;'])
        require('pg-state', [*owner,'-c',"SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname IN ('workflo_owner','workflo_runtime'); SELECT tablename, tableowner FROM pg_tables WHERE schemaname='public'; SELECT count(*) AS policy_count FROM pg_policies; SELECT relname, relrowsecurity, relforcerowsecurity FROM pg_class WHERE relrowsecurity;"])
        rlsenv = {'WORKFLO_TEST_POSTGRES_URL':'postgresql+asyncpg://workflo_runtime@127.0.0.1:55432/workflo_c1'}
        run('rls-test', [PY,'-m','pytest','-q','tests/test_postgres_rls_integration.py'], cwd=cp, overrides=rlsenv)
        diagnostic = cp/'tests/test_c1_rls_diagnostic.py'
        if diagnostic.exists():
            raise RuntimeError('Pre-existing RLS diagnostic')
        try:
            diagnostic.write_text((cp/'tests/test_postgres_rls_integration.py').read_text().replace('assert db_check["rls_policies"] == 8','assert db_check["rls_policies"] == 9  # C1 diagnostic only'))
            run('rls-diagnostic', [PY,'-m','pytest','-q','tests/test_c1_rls_diagnostic.py'], cwd=cp, overrides=rlsenv)
        finally:
            diagnostic.unlink(missing_ok=True)
        runtime = ['psql','-X','-h','127.0.0.1','-p','55432','-U','workflo_runtime','-d','workflo_c1']
        run('sql-isolation-probe', [*runtime,'-f',str(EVIDENCE/'rls/sql-isolation-probe.sql')])
        run('sql-isolation-probe-2', [*runtime,'-f',str(EVIDENCE/'rls/sql-isolation-probe-2.sql')])
    finally:
        run('pg-stop'+suffix, ['pg_ctl','-D',str(pgdata),'-m','fast','-w','stop'])

if __name__ == '__main__':
    if '--postgres-only' in sys.argv:
        postgres(restored=True)
    else:
        initialize_log()
        main()
