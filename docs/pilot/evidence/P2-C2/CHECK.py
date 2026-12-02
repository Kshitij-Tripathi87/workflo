"""Verify documentation/source traceability without claiming contract conformance."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

if not __debug__:
    raise RuntimeError('Assertions must be enabled')
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BASE = '0670bbb85c39b3fb3092e8cd1f4fde3b2df2b6f3'
DOCS = ['docs/pilot/contracts/C2-DECISION-PACKET.md',
        'docs/pilot/DECISIONS-AND-STATUS.md', 'docs/pilot/NEXT-STAGE-CONTRACTS.md']


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


if 'seal' in sys.argv:
    for p in HERE.glob('*.txt'):
        p.write_text('\n'.join(line.expandtabs(8).rstrip(' \t') for line in p.read_text().splitlines()) + '\n')
    (HERE / 'DOCUMENT-SHA256SUMS').write_text(''.join(f'{sha((ROOT / name).read_bytes())}  {name}\n' for name in DOCS))
    files = sorted(p for p in HERE.rglob('*') if p.is_file() and p.name != 'SHA256SUMS')
    (HERE / 'SHA256SUMS').write_text(''.join(f'{sha(p.read_bytes())}  {p.relative_to(HERE).as_posix()}\n' for p in files))

manifest = dict((name, digest) for digest, name in
                (line.split('  ', 1) for line in (HERE / 'SHA256SUMS').read_text().splitlines()))
actual = {p.relative_to(HERE).as_posix() for p in HERE.rglob('*') if p.is_file() and p.name != 'SHA256SUMS'}
assert set(manifest) == actual
for name, digest in manifest.items():
    p = HERE / name
    assert p.resolve().is_relative_to(HERE)
    assert sha(p.read_bytes()) == digest, name
identities = json.loads((HERE / 'source-identities.json').read_text())
assert len(identities) == 34
for identity in identities:
    data = git('show', f"{identity['ref']}:{identity['path']}")
    assert sha(data) == identity['sha256'] and len(data) == identity['bytes']
    if identity['label'] == 'baseline':
        assert (ROOT / identity['path']).read_bytes() == data, identity['path']
packet = ROOT / DOCS[0]
text = packet.read_text()
for target in re.findall(r'\]\(([^)]+)\)', text):
    if not target.startswith('https://'):
        assert (packet.parent / target).is_file(), target
assert 'NOT RATIFIED' in text
for number in range(15, 21):
    paths = list((ROOT / 'docs/adr').glob(f'ADR-{number:04d}-*.md'))
    assert len(paths) == 1 and '**Status:** Proposed' in paths[0].read_text()
for line in (HERE / 'DOCUMENT-SHA256SUMS').read_text().splitlines():
    digest, name = line.split('  ', 1)
    assert name in DOCS and sha((ROOT / name).read_bytes()) == digest
changed = git('diff', BASE, '--name-only').decode().splitlines()
assert changed and all(p in DOCS or p.startswith('docs/pilot/evidence/P2-C2/') for p in changed), changed
pattern = rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36,}|AKIA[0-9A-Z]{16}'
for p in [*(HERE / name for name in manifest), *(ROOT / name for name in DOCS)]:
    assert not re.search(pattern, p.read_bytes()), p.name
print(f'PASS: {len(manifest)} artifact hashes, 34 exact source identities, three documents; ADR statuses/input bytes unchanged')
print('PASS: document links and staged/tracked allowlist; no runtime conformance or security acceptance claimed')
if '--committed' in sys.argv:
    for p in [*(HERE / name for name in manifest), HERE / 'SHA256SUMS', *(ROOT / name for name in DOCS)]:
        assert git('show', f'HEAD:{p.relative_to(ROOT).as_posix()}') == p.read_bytes(), p.name
    print('PASS: packet/document identities match committed bytes')
