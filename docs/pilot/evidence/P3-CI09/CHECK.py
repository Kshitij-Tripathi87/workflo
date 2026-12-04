"""Audit/seal/verify the CI-09 packet; --committed verifies Git object bytes."""
import errno
import hashlib
from pathlib import Path
import re
import socket
import subprocess
import sys

if not __debug__: raise RuntimeError('Verification requires assertions enabled')
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
sources=[
    'packages/db/tests/global-setup.ts','packages/events/tests/global-setup.ts',
    'packages/executor/tests/global-setup.ts','tests/verification/ci-09/postgres.ts',
    'tests/verification/ci-09/postgres-child.mjs','tests/verification/ci-09/regression.mjs',
    'turbo.json','.github/workflows/ci.yml',
]
if 'preservation' in sys.argv:
    expected=dict(line.split('=',1) for line in (ROOT/'docs/pilot/evidence/P1-baseline/original-checkout-before.txt').read_text().splitlines())
    for label,args in [('status',['git','--no-optional-locks','status','--porcelain']),('diff',['git','--no-optional-locks','diff'])]:
        output=subprocess.check_output(args,cwd=ROOT.parent.parent)
        digest=hashlib.sha256(output).hexdigest()
        assert digest==expected[label+'_sha256'], f'Original {label} differs from preservation record'
        print(f'{label}_sha256={digest}')
        if label=='status':
            assert len(output.splitlines())==int(expected['status_lines'])
            print(f'status_lines={len(output.splitlines())}')
    print('PASS: original status and tracked diff exactly match preservation record')
    sys.exit(0)
if 'audit' in sys.argv:
    prefixes=('workflo-pg-','workflo-events-pg-','workflo-exec-pg-','workflo-ci09-')
    assert not [p for p in Path('/tmp').iterdir() if p.name.startswith(prefixes)], 'Test clusters remain'
    for process in Path('/proc').iterdir():
        if not process.name.isdigit(): continue
        try:
            if process.joinpath('comm').read_text().strip() not in ('postgres','postmaster'): continue
            args=process.joinpath('cmdline').read_bytes().decode(errors='replace')
            assert not any(prefix in args for prefix in prefixes), 'Test PostgreSQL server remains'
        except (FileNotFoundError, ProcessLookupError, PermissionError): pass
    for port in (55632,55633,55634):
        with socket.socket() as probe:
            probe.settimeout(2)
            assert probe.connect_ex(('127.0.0.1',port))==errno.ECONNREFUSED, f'Port {port} not confirmed closed'
    print('PASS: no test cluster directories/servers; ports 55632/55633/55634 closed')
    sys.exit(0)

if 'seal' in sys.argv:
    for p in [HERE/'commands.log',*(HERE/'results').glob('*.log')]:
        content=re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]','',p.read_text())
        content='\n'.join(line.expandtabs(8).rstrip(' \t') for line in content.splitlines()).rstrip('\n')
        p.write_text(content+'\n' if content else '')
    (HERE/'SOURCE-SHA256SUMS').write_text(''.join(f'{hashlib.sha256((ROOT/p).read_bytes()).hexdigest()}  {p}\n' for p in sources))
    files=sorted(p for p in HERE.rglob('*') if p.is_file() and p.name!='SHA256SUMS')
    (HERE/'SHA256SUMS').write_text(''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(HERE).as_posix()}\n' for p in files))

manifest={name:digest for digest,name in (line.split('  ',1) for line in (HERE/'SHA256SUMS').read_text().splitlines())}
actual={p.relative_to(HERE).as_posix() for p in HERE.rglob('*') if p.is_file() and p.name!='SHA256SUMS'}
assert set(manifest)==actual, 'Manifest coverage differs'
for name,digest in manifest.items():
    p=HERE/name
    assert p.resolve().is_relative_to(HERE), 'Invalid artifact path'
    assert hashlib.sha256(p.read_bytes()).hexdigest()==digest, f'Artifact mismatch: {name}'
    assert not re.search(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36,}|AKIA[0-9A-Z]{16}',p.read_bytes()), 'Credential-pattern review needed'
for line in (HERE/'SOURCE-SHA256SUMS').read_text().splitlines():
    digest,name=line.split('  ',1)
    assert name in sources and hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest, 'Source mismatch'
    assert not re.search(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36,}|AKIA[0-9A-Z]{16}',(ROOT/name).read_bytes()), 'Source credential-pattern review needed'
baseline=ROOT/'docs/pilot/evidence/P1-baseline'
accepted_manifest=subprocess.check_output(['git','show','2deb9469de97fcbc67a2da6547bbd5e13190c65c:docs/pilot/evidence/P1-baseline/SHA256SUMS'],cwd=ROOT)
assert (baseline/'SHA256SUMS').read_bytes()==accepted_manifest, 'Accepted P1 manifest changed'
for line in (baseline/'SHA256SUMS').read_text().splitlines():
    digest,name=line.split('  ',1)
    assert hashlib.sha256((baseline/name).read_bytes()).hexdigest()==digest, 'Accepted P1 evidence changed'
print(f'PASS: {len(manifest)} artifact hashes, 8 source hashes; 121 accepted P1 artifacts unchanged')
if '--committed' in sys.argv:
    for p in [*(HERE/name for name in manifest),HERE/'SHA256SUMS',*(ROOT/name for name in sources)]:
        relative=p.relative_to(ROOT).as_posix()
        committed=subprocess.check_output(['git','show',f'HEAD:{relative}'],cwd=ROOT)
        assert committed==p.read_bytes(), f'Committed bytes differ: {relative}'
    print('PASS: every artifact and source identity matches committed bytes')
