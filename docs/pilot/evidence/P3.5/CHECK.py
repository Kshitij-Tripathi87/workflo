"""Seal/verify this packet, source identities and untouched accepted evidence."""
import hashlib
from pathlib import Path
import re
import subprocess
import sys

if not __debug__:
    raise RuntimeError('Verification requires assertions enabled')
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BASE = '0670bbb85c39b3fb3092e8cd1f4fde3b2df2b6f3'
SOURCES = ['.github/workflows/control-plane.yml', '.github/workflows/validate.yml',
           'apps/control-plane/tests/test_postgres_rls_integration.py',
           'apps/control-plane/tests/postgres_ci_setup.sql']
PRODUCTION = ['apps/control-plane/app/services/api_key_service.py',
              'apps/control-plane/app/db/database.py',
              'apps/control-plane/db/rls/001_tenant_rls.sql']


def blob(ref, name):
    return subprocess.check_output(['git', 'show', f'{ref}:{name}'], cwd=ROOT)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def entries(path):
    return dict((name, sha) for sha, name in
                (line.split('  ', 1) for line in path.read_text().splitlines()))


if 'seal' in sys.argv:
    for p in [HERE / 'commands.log', *(HERE / 'results').glob('*.log')]:
        content = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', p.read_text())
        content = '\n'.join(line.expandtabs(8).rstrip(' \t') for line in content.splitlines()).rstrip('\n')
        p.write_text(content + '\n' if content else '')
    # Pytest embeds traceback padding in JUnit text. Remove trailing padding
    # only; keep testcase names, attributes, messages and failure counts.
    for p in (HERE / 'results').glob('*.xml'):
        p.write_text('\n'.join(line.rstrip(' \t') for line in p.read_text().splitlines()) + '\n')
    for filename, paths in [('SOURCE-SHA256SUMS', SOURCES), ('PRODUCTION-UNCHANGED-SHA256SUMS', PRODUCTION)]:
        (HERE / filename).write_text(''.join(f'{digest((ROOT / p).read_bytes())}  {p}\n' for p in paths))
    files = sorted(p for p in HERE.rglob('*') if p.is_file() and p.name != 'SHA256SUMS')
    (HERE / 'SHA256SUMS').write_text(''.join(f'{digest(p.read_bytes())}  {p.relative_to(HERE).as_posix()}\n' for p in files))

manifest = entries(HERE / 'SHA256SUMS')
actual = {p.relative_to(HERE).as_posix() for p in HERE.rglob('*') if p.is_file() and p.name != 'SHA256SUMS'}
assert actual == set(manifest), 'Packet manifest coverage differs'
for name, sha in manifest.items():
    p = HERE / name
    assert p.resolve().is_relative_to(HERE), 'Invalid artifact path'
    assert digest(p.read_bytes()) == sha, f'Artifact mismatch: {name}'
for filename, paths in [('SOURCE-SHA256SUMS', SOURCES), ('PRODUCTION-UNCHANGED-SHA256SUMS', PRODUCTION)]:
    identities = entries(HERE / filename)
    assert set(identities) == set(paths)
    for name, sha in identities.items():
        assert digest((ROOT / name).read_bytes()) == sha, f'Source mismatch: {name}'
        if name in PRODUCTION:
            assert digest(blob(BASE, name)) == sha, f'Production changed: {name}'

for folder, ref, count in [('P1-baseline', '2deb9469de97fcbc67a2da6547bbd5e13190c65c', 121),
                           ('P3-CI09', BASE, 37)]:
    packet = HERE.parent / folder
    relative = packet.relative_to(ROOT).as_posix()
    assert (packet / 'SHA256SUMS').read_bytes() == blob(ref, relative + '/SHA256SUMS')
    old = entries(packet / 'SHA256SUMS')
    assert len(old) == count
    for name, sha in old.items():
        assert digest((packet / name).read_bytes()) == sha, f'Accepted evidence changed: {folder}/{name}'
    if folder == 'P3-CI09':
        for name, sha in entries(packet / 'SOURCE-SHA256SUMS').items():
            assert digest((ROOT / name).read_bytes()) == sha, f'CI09 source changed: {name}'

pattern = rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36,}|AKIA[0-9A-Z]{16}'
for p in [*(HERE / name for name in manifest), *(ROOT / name for name in SOURCES)]:
    assert not re.search(pattern, p.read_bytes()), f'Credential-pattern review needed: {p.name}'
print(f'PASS: {len(manifest)} artifacts, 4 changed source identities, 3 production identities unchanged')
print('PASS: 121 accepted P1 artifacts and 37 CI09 artifacts/eight source identities unchanged')
if '--committed' in sys.argv:
    for p in [*(HERE / name for name in manifest), HERE / 'SHA256SUMS', *(ROOT / name for name in SOURCES + PRODUCTION)]:
        assert blob('HEAD', p.relative_to(ROOT).as_posix()) == p.read_bytes(), f'Committed bytes differ: {p}'
    print('PASS: all packet/source identities match committed Git bytes')
