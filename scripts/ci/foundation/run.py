"""Run scoped foundation checks with actual exits; PostgreSQL/KVM claims stay explicit."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from lock import CONFIG, ROOT
from setup import guard_workspace


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', choices=['check', 'baseline', 'ts', 'python', 'go', 'rls'])
    parser.add_argument('--venv', required=True, type=Path)
    parser.add_argument('--pnpm', default='pnpm')
    parser.add_argument('--go', default='go')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--fresh', action='store_true', help='Re-execute Turbo tasks instead of using cached results')
    args = parser.parse_args()
    guard_workspace()
    output = args.output.resolve() if args.output else Path(tempfile.mkdtemp(prefix='workflo-foundation-'))
    output.mkdir(parents=True, exist_ok=True)
    if (output / 'summary.json').exists():
        raise RuntimeError('Refusing to overwrite an earlier check report')
    env = dict(os.environ, CI='true', GOTOOLCHAIN='local', PYTHONDONTWRITEBYTECODE='1')
    if args.fresh or args.target == 'baseline':
        env['TURBO_FORCE'] = 'true'
    python = args.venv.resolve() / 'bin/python'
    results = []
    artifacts = []

    def run(label, command, cwd=ROOT, overrides=None, reject_stdout=False):
        started = datetime.now(UTC).isoformat()
        environment = dict(env, **(overrides or {}))
        try:
            result = subprocess.run([str(x) for x in command], cwd=cwd, env=environment,
                                    capture_output=True, text=True, timeout=1200, check=False)
            text, code = result.stdout + result.stderr, result.returncode
            if reject_stdout and result.stdout.strip() and code == 0:
                code = 1
                text += '\nFormatting gate failed: gofmt listed changed files.\n'
        except FileNotFoundError:
            text, code = 'Required executable is unavailable.\n', 127
        except subprocess.TimeoutExpired:
            text, code = 'Foundation command timed out.\n', 124
        (output / (label + '.log')).write_text(text)
        results.append({'name': label, 'utc': started, 'cwd': str(cwd),
                        'command': [str(x) for x in command], 'actual_exit': code,
                        'environment': {key: environment[key] for key in
                                        ('CI', 'GOTOOLCHAIN', 'PYTHONDONTWRITEBYTECODE', 'TURBO_FORCE', 'GOROOT')
                                        if key in environment},
                        'overrides': overrides or {},
                        'log': label + '.log'})
        print(f'{label}: actual exit {code}', flush=True)
        return code

    if args.target in ('check', 'baseline', 'ts'):
        pnpm = shutil.which(args.pnpm)
        if not pnpm:
            run('pnpm-version', [args.pnpm, '--version'])
        else:
            version = subprocess.check_output([pnpm, '--version'], text=True).strip()
            if version != CONFIG['pnpm']:
                raise RuntimeError('pnpm version differs from packageManager pin')
            run('typescript-root', [pnpm, 'check'])
            run('ci09-process-regression', ['node', 'tests/verification/ci-09/regression.mjs'])
    if args.target in ('check', 'baseline', 'python', 'rls'):
        url = os.environ.get('WORKFLO_TEST_POSTGRES_URL', '')
        if url:
            parsed = urlsplit(url)
            if parsed.hostname not in ('127.0.0.1', 'localhost', '::1') or parsed.path != '/workflo_rls_ci' or parsed.username != 'workflo_runtime':
                raise RuntimeError('Only the isolated loopback workflo_rls_ci runtime fixture is authorized')
        if args.target != 'rls':
            run('schema-export', [python, 'packages/workflo-schema/scripts/export_schemas.py', '--check'])
            for label, relative in [('schema', 'packages/workflo-schema/tests'),
                                    ('python-cli', 'apps/workflo-cli/tests'),
                                    ('worker-host', 'worker/tests'),
                                    ('worker-engine', 'apps/worker-engine/tests'),
                                    ('gateway', 'packages/sandbox-runtime/tests/test_gateway_smoke.py')]:
                run(label, [python, '-m', 'pytest', '-q', relative])
        run('postgres-rls' if args.target == 'rls' else 'control-plane',
            [python, '-m', 'pytest', '-q', 'tests/test_postgres_rls_integration.py'] if args.target == 'rls'
            else [python, '-m', 'pytest', '-q'], ROOT / 'apps/control-plane')
    if args.target in ('check', 'baseline', 'go'):
        go = shutil.which(args.go) or args.go
        directory = ROOT / 'apps/workflo-cli-go'
        gofmt = str(Path(go).with_name('gofmt')) if Path(go).is_absolute() else 'gofmt'
        if Path(go).is_absolute():
            env.update(GOROOT=str(Path(go).resolve().parents[1]), GOOS='linux', GOARCH='amd64')
        run('go-version', [go, 'version'], directory)
        run('go-format', [gofmt, '-l', 'cmd', 'internal'], directory, reject_stdout=True)
        run('go-race', [go, 'test', '-race', '-count=1', '-v', './...'], directory)
        run('go-vet', [go, 'vet', './...'], directory)
        build_directory = Path(tempfile.mkdtemp(prefix='workflo-foundation-builds-'))
        for system, architecture in [('linux', 'amd64'), ('darwin', 'arm64'), ('windows', 'amd64')]:
            binary = build_directory / f'workflo-{system}-{architecture}'
            code = run(f'go-build-{system}-{architecture}',
                       [go, 'build', '-o', binary, './cmd/workflo'],
                       directory, {'GOOS': system, 'GOARCH': architecture, 'CGO_ENABLED': '0'})
            if code == 0:
                data = binary.read_bytes()
                artifacts.append({'path': str(binary), 'size_bytes': len(data),
                                  'sha256': hashlib.sha256(data).hexdigest(),
                                  'scope': 'development cross-build; not platform install/release acceptance'})
    summary = {'target': args.target, 'source_revision': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(),
               'results': results, 'build_artifacts': artifacts,
               'fresh_turbo_execution': args.fresh or args.target == 'baseline',
               'overall_exit': 1 if any(item['actual_exit'] for item in results) else 0,
               'scope': 'foundation/local development checks only',
               'real_kvm': 'BLOCKED / NOT RUN: separately authorized host and P8/P10 tasks required',
               'acceptance': 'not production security, signer, KVM, M1 or release acceptance'}
    (output / 'summary.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(f'Actual command evidence: {output / "summary.json"}', flush=True)
    return summary['overall_exit']


if __name__ == '__main__':
    raise SystemExit(main())
