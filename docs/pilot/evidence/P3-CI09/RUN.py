"""C1-authorized CI-09 evidence capture. Run inside Ubuntu WSL as non-root."""
import datetime
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
TOOLS = ROOT.parent/'.toolchains'
ENV = os.environ.copy()
ENV['PATH'] = ':'.join([str(TOOLS/'pnpm/node_modules/.bin'), str(Path.home()/'.local/bin'), ENV['PATH']])
ENV.update(CI='true', TURBO_FORCE='true', TURBO_TELEMETRY_DISABLED='1')
PNPM = str(TOOLS/'pnpm/node_modules/.bin/pnpm')
(HERE/'results').mkdir(exist_ok=True)

def clean(text):
    return text.replace(str(ROOT),'<worktree>').replace(str(ROOT.parent.parent),'<repo>').replace(str(Path.home()),'<home>')

def run(name, args, cwd=ROOT):
    output = HERE/'results'/f'{name}.log'
    if output.exists():
        raise RuntimeError('Refusing to overwrite evidence: '+name)
    with (HERE/'commands.log').open('a') as log:
        log.write(f'UTC: {datetime.datetime.now(datetime.timezone.utc).isoformat()}\nCWD: {clean(str(cwd))}\n'
            'ENV: CI=true TURBO_FORCE=true TURBO_TELEMETRY_DISABLED=1; PATH prepends toolchain pnpm and <home>/.local/bin\n'
            f'COMMAND: {clean(shlex.join(args))}\n')
    result = subprocess.run(args,cwd=cwd,env=ENV,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=1200)
    output.write_text(clean(result.stdout.decode(errors='replace')))
    run.last_output = result.stdout.decode(errors='replace')
    with (HERE/'commands.log').open('a') as log:
        log.write(f'ACTUAL EXIT: {result.returncode}\nOUTPUT: results/{name}.log\n\n')
    print(f'{name}: exit {result.returncode}',flush=True)
    return result.returncode

phase = sys.argv[1]
if phase == 'install':
    for name,args in [('node',['node','--version']),('pnpm',[PNPM,'--version']),('base',['git','rev-parse','HEAD'])]:
        if run(name,args): raise RuntimeError(name)
    if run('install',[PNPM,'install','--frozen-lockfile']): raise RuntimeError('install')
    resolved = subprocess.check_output(['node','-p',"require.resolve('turbo/package.json')"],cwd=ROOT,env=ENV,text=True).strip()
    for name,page in [('turbo-readme','README.md'),('turbo-run','reference/run.mdx')]:
        if run(name,['cat',str(Path(resolved).parent/'docs'/page)]): raise RuntimeError(name)
elif phase in ('red','green'):
    for package in ('db','events','executor'):
        cwd=ROOT/'packages'/package
        test=cwd/'tests/ci09-deliberate-failure.test.ts'
        if test.exists(): raise RuntimeError('Pre-existing fixture')
        try:
            test.write_text('import { test, expect } from "vitest";\ntest("CI09 deliberate failure", () => expect(1).toBe(2));\n')
            code=run(f'{phase}-{package}-fail',[PNPM,'exec','vitest','run',str(test.relative_to(cwd))],cwd)
            if phase=='green' and code!=1: raise RuntimeError('Failure not propagated')
            if package=='db':
                code=run(f'{phase}-root-fail',[PNPM,'check'])
                if phase=='green' and code==0: raise RuntimeError('Root check masked failure')
                if phase=='green' and 'CI09 deliberate failure' not in run.last_output:
                    raise RuntimeError('Root failed before reaching deliberate test failure')
        finally:
            test.unlink(missing_ok=True)
elif phase=='positive':
    failed=[]
    for package in ('db','events','executor'):
        if run('positive-'+package,[PNPM,'test'],ROOT/'packages'/package): failed.append(package)
    if run('positive-root',[PNPM,'check']): failed.append('root')
    if failed: raise RuntimeError('Positive checks failed: '+','.join(failed))
elif phase in ('regression','regression-final'):
    ENV['CI09_PNPM']=PNPM
    if run(phase,['node','tests/verification/ci-09/regression.mjs']):
        raise RuntimeError('Lifecycle regression failed')
elif phase in ('format','format-final','format-review','format-publish'):
    if run(phase,[PNPM,'exec','prettier','--write','tests/verification/ci-09',
        'packages/db/tests/global-setup.ts','packages/events/tests/global-setup.ts','packages/executor/tests/global-setup.ts']):
        raise RuntimeError('Formatter failed')
elif phase=='tools':
    run('kernel',['uname','-srmo'])
    run('vitest',[PNPM,'exec','vitest','--version'],ROOT/'packages/db')
elif phase=='audit':
    if run('final-cleanup',['python3',str(HERE/'CHECK.py'),'audit']):
        raise RuntimeError('Final cleanup audit failed')
elif phase=='preservation':
    if run('original-preservation',['python3',str(HERE/'CHECK.py'),'preservation']):
        raise RuntimeError('Original checkout preservation check failed')
elif phase=='cache':
    args=[PNPM,'exec','turbo','run','test','--filter=@workflo/db','--dry=json']
    def task_hash(name):
        if run(name,args): raise RuntimeError('Turbo dry run failed')
        data=json.loads(run.last_output[run.last_output.index('{'):])
        return next(task['hash'] for task in data['tasks'] if task['task']=='test' and task['package']=='@workflo/db')
    before=task_hash('cache-baseline')
    child=ROOT/'tests/verification/ci-09/postgres-child.mjs'
    original=child.read_bytes()
    try:
        child.write_bytes(original+b'\n// CI09 cache invalidation probe\n')
        changed=task_hash('cache-helper-change')
        if changed==before: raise RuntimeError('Shared helper missing from task cache hash')
    finally:
        child.write_bytes(original)
    if task_hash('cache-restored')!=before: raise RuntimeError('Restoring helper did not restore task hash')
    print('Shared helper cache invalidation/restoration: PASS',flush=True)
else:
    raise RuntimeError('Unknown phase')
