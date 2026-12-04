"""Regenerate/verify complete evidence coverage; optionally verify committed bytes.

Usage: python3 VERIFY.py --regenerate
       python3 VERIFY.py
       python3 VERIFY.py --committed
"""
import hashlib
from pathlib import Path
import re
import subprocess
import sys

if not __debug__:
    raise RuntimeError('Run verification without Python optimization; checks must remain enabled')

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
MANIFEST = HERE/'SHA256SUMS'
if '--normalize-logs' in sys.argv:
    # Presentation-only normalization of NEW replay text; never alter historical artifacts.
    for path in [HERE/'commands.log', *sorted((HERE/'replay').glob('*.log'))]:
        text = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', path.read_text())
        text = '\n'.join(line.expandtabs(8).rstrip(' \t') for line in text.splitlines()).rstrip('\n')
        path.write_text(text+'\n' if text else '')
files = sorted(path for path in HERE.rglob('*') if path.is_file() and path != MANIFEST)
if '--regenerate' in sys.argv:
    MANIFEST.write_text(''.join(f'{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.relative_to(HERE).as_posix()}\n' for path in files))
entries = {}
for line in MANIFEST.read_text().splitlines():
    digest, name = line.split('  ', 1)
    assert re.fullmatch('[0-9a-f]{64}', digest), 'Invalid digest'
    assert name not in entries, 'Duplicate manifest path'
    assert (HERE/name).resolve().is_relative_to(HERE), 'Path outside evidence folder'
    entries[name] = digest
assert set(entries) == {str(path.relative_to(HERE).as_posix()) for path in files}, 'Incomplete manifest coverage'
for name, expected in entries.items():
    assert hashlib.sha256((HERE/name).read_bytes()).hexdigest() == expected, f'Mismatch: {name}'
print(f'Local manifest: {len(entries)}/{len(entries)} matched; complete file coverage')
historical = subprocess.check_output(['git','show',
    'f598cd9bd1338bfb714f28ea12755f6b0af886a7:docs/pilot/evidence/P1-baseline/SHA256SUMS'], cwd=ROOT, text=True)
for line in historical.splitlines():
    expected, name = line.split(None, 1)
    assert entries[Path(name.strip()).as_posix()] == expected, f'Historical evidence changed: {name}'
print(f'Historical evidence: {len(historical.splitlines())} artifacts preserved unchanged')
patterns = [rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----',
    rb'gh[pousr]_[A-Za-z0-9]{36,}', rb'AKIA[0-9A-Z]{16}']
for path in files:
    data = path.read_bytes()
    assert not any(re.search(pattern, data) for pattern in patterns), f'Credential-pattern review needed: {path.name}'
print('Bounded evidence credential-pattern scan: no private-key blocks, GitHub tokens or AWS access-key IDs matched')
if '--committed' in sys.argv:
    prefix = HERE.relative_to(ROOT).as_posix()+'/'
    tracked = subprocess.check_output(['git','ls-files',prefix], cwd=ROOT, text=True).splitlines()
    assert set(tracked) == {prefix+name for name in [*entries, 'SHA256SUMS']}, 'Tracked coverage differs'
    assert subprocess.check_output(['git','show',f'HEAD:{prefix}SHA256SUMS'], cwd=ROOT) == MANIFEST.read_bytes(), 'Manifest differs from HEAD'
    for name, expected in entries.items():
        committed = subprocess.check_output(['git','show',f'HEAD:{prefix}{name}'], cwd=ROOT)
        assert hashlib.sha256(committed).hexdigest() == expected, f'Committed mismatch: {name}'
    print(f'Committed manifest: {len(entries)}/{len(entries)} matched; every artifact tracked')
