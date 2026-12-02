"""Seal this evidence; verify unchanged accepted packets and source allowlist."""
import hashlib
from pathlib import Path
import re
import subprocess
import sys

if not __debug__:
    raise RuntimeError('Assertions must be enabled')
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BASE = 'f17be779c62580d669378e566dc1360826b70645'
SOURCES = ['.github/workflows/foundation-security.yml'] + [
    'scripts/ci/security/' + name for name in ('install.py', 'tools.json', 'scan.py', 'regression.py', 'README.md')]
DOCS = ['docs/pilot/DECISIONS-AND-STATUS.md', 'docs/pilot/NEXT-STAGE-CONTRACTS.md']


def digest(data):
    return hashlib.sha256(data).hexdigest()


def entries(path):
    return dict((name, sha) for sha, name in
                (line.split('  ', 1) for line in path.read_text().splitlines()))


def blob(ref, path):
    return subprocess.check_output(['git', 'show', f'{ref}:{path}'], cwd=ROOT)


if 'seal' in sys.argv:
    for p in HERE.rglob('*.log'):
        content = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', p.read_text())
        p.write_text('\n'.join(line.expandtabs(8).rstrip(' \t') for line in content.splitlines()).rstrip('\n') + '\n')
    (HERE / 'SOURCE-SHA256SUMS').write_text(''.join(f'{digest((ROOT / name).read_bytes())}  {name}\n' for name in SOURCES))
    files = sorted(p for p in HERE.rglob('*') if p.is_file() and p.name != 'SHA256SUMS')
    (HERE / 'SHA256SUMS').write_text(''.join(f'{digest(p.read_bytes())}  {p.relative_to(HERE).as_posix()}\n' for p in files))
manifest = entries(HERE / 'SHA256SUMS')
assert set(manifest) == {p.relative_to(HERE).as_posix() for p in HERE.rglob('*') if p.is_file() and p.name != 'SHA256SUMS'}
for name, sha in manifest.items():
    p = HERE / name
    assert p.resolve().is_relative_to(HERE) and digest(p.read_bytes()) == sha, name
assert set(entries(HERE / 'SOURCE-SHA256SUMS')) == set(SOURCES)
for name, sha in entries(HERE / 'SOURCE-SHA256SUMS').items():
    assert digest((ROOT / name).read_bytes()) == sha, name
for packet, ref, count in [('P1-baseline', '2deb9469de97fcbc67a2da6547bbd5e13190c65c', 121),
                           ('P3-CI09', '0670bbb85c39b3fb3092e8cd1f4fde3b2df2b6f3', 37),
                           ('P3.5', BASE, 35)]:
    folder = HERE.parent / packet
    relative = folder.relative_to(ROOT).as_posix()
    assert (folder / 'SHA256SUMS').read_bytes() == blob(ref, relative + '/SHA256SUMS')
    old = entries(folder / 'SHA256SUMS')
    assert len(old) == count
    for name, sha in old.items():
        assert digest((folder / name).read_bytes()) == sha, f'Accepted packet changed: {packet}/{name}'
changed = subprocess.check_output(['git', 'diff', BASE, '--name-only'], cwd=ROOT, text=True).splitlines()
assert changed and all(name in SOURCES + DOCS or name.startswith('docs/pilot/evidence/P3.6/') for name in changed), changed
pattern = rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36,}|AKIA[0-9A-Z]{16}'
for p in [*(HERE / name for name in manifest), *(ROOT / name for name in SOURCES)]:
    assert not re.search(pattern, p.read_bytes()), f'Credential-pattern review required: {p.name}'
print(f'PASS: {len(manifest)} artifact hashes, six source identities; 121 P1/37 CI09/35 P3.5 artifacts unchanged; path allowlist valid')
if '--committed' in sys.argv:
    for p in [*(HERE / name for name in manifest), HERE / 'SHA256SUMS', *(ROOT / name for name in SOURCES)]:
        assert blob('HEAD', p.relative_to(ROOT).as_posix()) == p.read_bytes(), p.name
    print('PASS: all packet/source identities match committed bytes')
