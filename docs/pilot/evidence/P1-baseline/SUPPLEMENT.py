"""Append remaining C1 checks after REPLAY.py has completed."""
import datetime
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
TOOLS = ROOT.parent / '.toolchains'
ENV = os.environ.copy()
ENV['PATH'] = ':'.join([str(TOOLS/'go/bin'), str(TOOLS/'pg16/bin'),
    str(TOOLS/'pnpm/node_modules/.bin'), str(Path.home()/'.local/bin'), ENV['PATH']])
ENV['CI'] = 'true'
ENV['NEXT_TELEMETRY_DISABLED'] = '1'

def clean(text):
    return text.replace(str(ROOT), '<worktree>').replace(str(ROOT.parent.parent), '<repo>').replace(str(Path.home()), '<home>')

def run(name, args, cwd=ROOT):
    result = subprocess.run(args, cwd=cwd, env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    (HERE/'replay'/f'{name}.log').write_text(clean(result.stdout.decode(errors='replace')))
    with (HERE/'commands.log').open('a') as log:
        log.write(f'UTC: {datetime.datetime.now(datetime.timezone.utc).isoformat()}\nCWD: {clean(str(cwd))}\n'
            f'COMMAND: {clean(shlex.join(args))}\nACTUAL EXIT CODE: {result.returncode}\nOUTPUT: replay/{name}.log\n\n')
    print(f'{name}: exit {result.returncode}', flush=True)
    return result

if '--cleanup-only' in sys.argv:
    run('dashboard-generated-diff', ['git','diff','--','apps/dashboard/next-env.d.ts','apps/dashboard/tsconfig.json'])
    result = run('restore-dashboard-generated', ['git','restore','--source=HEAD','--worktree','--',
        'apps/dashboard/next-env.d.ts','apps/dashboard/tsconfig.json'])
    if result.returncode:
        raise RuntimeError('Failed to restore build-generated changes')
    result = run('diff-check-final', ['git','diff','--check'])
    if result.returncode:
        raise RuntimeError('Whitespace check failed')
    run('worktree-status-final', ['git','--no-optional-locks','status','--short'])
    sys.exit(0)

with (HERE/'commands.log').open('a') as log:
    log.write('Common replay environment: CI=true; TURBO_TELEMETRY_DISABLED=1.\n'
        'PATH prepends <repo>/.worktrees/.toolchains/{go/bin,pg16/bin,pnpm/node_modules/.bin}, then <home>/.local/bin.\n'
        'Supplement environment: CI=true; NEXT_TELEMETRY_DISABLED=1; same tool PATH.\n\n')
run('npm-version', ['npm','--version'])
run('git-version', ['git','--version'])
run('replay-base', ['git','rev-parse','HEAD'])
for task in ['lint','build']:
    run('dashboard-'+task, ['npm','run',task], ROOT/'apps/dashboard')
binaries = []
for goos, arch in [('linux','amd64'),('darwin','arm64'),('windows','amd64')]:
    binary = TOOLS/'c1-replay'/('workflo-'+goos)
    run('go-build-'+goos+'-retained', ['env','CGO_ENABLED=0','GOOS='+goos,'GOARCH='+arch,
        'go','build','-trimpath','-o',str(binary),'./cmd/workflo'], ROOT/'apps/workflo-cli-go')
    binaries.append(str(binary))
run('linux-elf', ['readelf','-l',binaries[0]])
run('binary-digests', ['sha256sum',*binaries])
# Print only hashes/counts of the preserved checkout, never its diff/source.
original = ROOT.parent.parent
records = []
for label, args in [('status',['git','--no-optional-locks','status','--porcelain']), ('diff',['git','--no-optional-locks','diff'])]:
    result = subprocess.run(args, cwd=original, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    records.append(f'{label}_sha256={hashlib.sha256(result.stdout).hexdigest()}')
    if label == 'status':
        records.append(f'status_lines={len(result.stdout.splitlines())}')
    with (HERE/'commands.log').open('a') as log:
        log.write(f'CWD: <repo>\nCOMMAND: {shlex.join(args)}\nACTUAL EXIT CODE: {result.returncode}\nOUTPUT: replay/original-checkout-check.txt (digest/count only)\n\n')
(HERE/'replay/original-checkout-check.txt').write_text('\n'.join(records)+'\n')
run('worktree-status', ['git','--no-optional-locks','status','--short'])
run('diff-check', ['git','diff','--check'])
