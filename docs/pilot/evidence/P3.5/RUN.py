"""Capture required PostgreSQL CI evidence; the real suite must remain red at BL-02."""
import datetime
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
CP=ROOT/'apps/control-plane'
TOOLS=ROOT.parent/'.toolchains'
STATE=TOOLS/'p3-postgres'
STATE.mkdir(exist_ok=True)
PY=str(STATE/'venv/bin/python')
ENV=os.environ.copy()
ENV['PATH']=':'.join([str(TOOLS/'pg16/bin'),str(Path.home()/'.local/bin'),ENV['PATH']])
ENV['CI']='true'
(HERE/'results').mkdir(exist_ok=True)
def clean(text):
    return text.replace(str(ROOT),'<worktree>').replace(str(ROOT.parent.parent),'<repo>').replace(str(Path.home()),'<home>')
def run(name,args,cwd=ROOT,overrides=None):
    output=HERE/'results'/f'{name}.log'
    if output.exists(): raise RuntimeError('Refusing to overwrite '+name)
    env=ENV.copy(); env.update(overrides or {})
    with (HERE/'commands.log').open('a') as log:
        log.write(f'UTC: {datetime.datetime.now(datetime.timezone.utc).isoformat()}\nCWD: {clean(str(cwd))}\nENV: CI=true; PATH prepends pg16/bin and <home>/.local/bin\nOVERRIDES: {clean(shlex.join([k+"="+v for k,v in (overrides or {}).items()]))}\nCOMMAND: {clean(shlex.join(args))}\n')
    result=subprocess.run(args,cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=1200)
    run.last=result.stdout.decode(errors='replace')
    output.write_text(clean(run.last))
    with (HERE/'commands.log').open('a') as log:
        log.write(f'ACTUAL EXIT: {result.returncode}\nOUTPUT: results/{name}.log\n\n')
    print(f'{name}: exit {result.returncode}',flush=True)
    return result.returncode
def require(name,args,**kwargs):
    if run(name,args,**kwargs): raise RuntimeError('Prerequisite failed: '+name)

if sys.argv[1]=='install':
    require('base',['git','rev-parse','HEAD'])
    require('kernel',['uname','-srmo'])
    require('postgres-version',['postgres','--version'])
    require('uv-version',['uv','--version'])
    if not Path(PY).exists():
        require('venv',['uv','venv','--python',str(TOOLS/'python/cpython-3.11.18-linux-x86_64-gnu/bin/python3'),str(STATE/'venv')])
    require('install',['uv','pip','install','--python',PY,'asyncpg==0.32.0',
        '-e','packages/workflo-schema','-e','packages/workflo-utils',
        '-e','packages/sandbox-isolation','-e','apps/sandbox-executor','-e','apps/control-plane[dev,postgres]'])
    require('python-version',[PY,'--version'])
    require('packages',['uv','pip','freeze','--python',PY])
elif sys.argv[1]=='gates':
    before=subprocess.check_output(['git','show','0670bbb85c39b3fb3092e8cd1f4fde3b2df2b6f3:apps/control-plane/tests/test_postgres_rls_integration.py'],cwd=ROOT)
    (HERE/'BEFORE-SOURCE-SHA256SUMS').write_text(hashlib.sha256(before).hexdigest()+'  0670bbb:apps/control-plane/tests/test_postgres_rls_integration.py\n')
    with tempfile.TemporaryDirectory(prefix='workflo-p35-before-') as directory:
        old=Path(directory)/'test_before.py'; old.write_bytes(before)
        code=run('before-missing-url',[PY,'-m','pytest','-q',str(old)],CP,{'WORKFLO_TEST_POSTGRES_URL':''})
        if code!=0 or '1 skipped' not in run.last: raise RuntimeError('Baseline missing-URL observation differs')
    code=run('ci-missing-url',[PY,'-m','pytest','-q','tests/test_postgres_rls_integration.py'],CP,{'WORKFLO_TEST_POSTGRES_URL':''})
    if code!=1 or 'mandatory in CI' not in run.last: raise RuntimeError('Missing CI URL did not fail closed')
    code=run('local-optional',[PY,'-m','pytest','-q','tests/test_postgres_rls_integration.py'],CP,{'CI':'','WORKFLO_TEST_POSTGRES_URL':''})
    if code!=0 or '1 skipped' not in run.last: raise RuntimeError('Local optional behavior changed')
    host=Path(tempfile.mkdtemp(prefix='workflo-p35-'))
    data=host/'data'; password=host/'password'
    password.write_text('ci-admin\n'); password.chmod(0o600)
    try: require('initdb',['initdb','-D',str(data),'-A','scram-sha-256','--no-locale','-U','postgres','--pwfile',str(password)])
    finally: password.unlink(missing_ok=True)
    require('pg-start',['pg_ctl','-D',str(data),'-l',str(host/'server.log'),'-o','-h 127.0.0.1 -p 55432','-w','start'])
    try:
        require('roles',['psql','-X','-v','ON_ERROR_STOP=1','-h','127.0.0.1','-p','55432','-U','postgres','-d','postgres','-f','apps/control-plane/tests/postgres_ci_setup.sql'],overrides={'PGPASSWORD':'ci-admin'})
        require('bootstrap',[PY,'-m','app.db.bootstrap_schema'],cwd=CP,overrides={'DATABASE_URL':'postgresql+asyncpg://workflo_owner:ci-owner@127.0.0.1:55432/workflo_rls_ci'})
        require('role-policy-evidence',['psql','-X','-v','ON_ERROR_STOP=1','-h','127.0.0.1','-p','55432','-U','workflo_runtime','-d','workflo_rls_ci','-c',
            "SELECT version(); SELECT current_user, rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user; SELECT tablename,policyname FROM pg_policies WHERE schemaname='public' ORDER BY tablename,policyname; SELECT relname,relrowsecurity,relforcerowsecurity,pg_get_userbyid(relowner) FROM pg_class WHERE relrowsecurity ORDER BY relname;"],overrides={'PGPASSWORD':'ci-runtime'})
        suite_exit=run('full-postgres-suite',[PY,'-m','pytest','-q','--junitxml='+str(HERE/'results/control-plane.xml')],cwd=CP,overrides={'WORKFLO_TEST_POSTGRES_URL':'postgresql+asyncpg://workflo_runtime:ci-runtime@127.0.0.1:55432/workflo_rls_ci'})
        if suite_exit!=1 or 'Could not refresh instance' not in run.last:
            raise RuntimeError('Real PostgreSQL result differs from the known BL-02 failure; investigate')
    finally:
        require('pg-stop',['pg_ctl','-D',str(data),'-m','fast','-w','stop'])
    code=run('missing-database',[PY,'-m','pytest','-q','tests/test_postgres_rls_integration.py'],CP,{'WORKFLO_TEST_POSTGRES_URL':'postgresql+asyncpg://workflo_runtime:ci-runtime@127.0.0.1:55432/workflo_rls_ci'})
    if code!=1 or 'ConnectionRefusedError' not in run.last: raise RuntimeError('Missing database did not fail closed')
    print('P3.5 remains RED: BL-02 exposed; no production repair or gate suppression',flush=True)
    sys.exit(suite_exit)
elif sys.argv[1]=='lint':
    require('ruff',[PY,'-m','ruff','check','apps/control-plane/tests/test_postgres_rls_integration.py'])
else: raise RuntimeError('Unknown phase')
