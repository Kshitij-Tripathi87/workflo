"""Verify the scoped foundation packet and preserved prior committed evidence."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

if not __debug__:
    raise RuntimeError('Evidence assertions must be enabled')
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BASE = '5804391ea0f798ba7eff385c3ea023e3cc98bc21'
SOURCES = ['Makefile', 'scripts/bootstrap.sh', 'scripts/check.sh', 'scripts/baseline.sh']
SOURCES += ['scripts/ci/foundation/' + name for name in
            ('setup.py', 'run.py', 'lock.py', 'toolchain.py', 'README.md', 'toolchain.json',
             'requirements-ci.in', 'requirements-ci.txt')]
SOURCES += ['.github/workflows/' + name for name in ('control-plane.yml', 'validate.yml', 'native-cli.yml')]
DOCS = ['docs/pilot/DECISIONS-AND-STATUS.md', 'docs/pilot/NEXT-STAGE-CONTRACTS.md']


def sha(data):
    return hashlib.sha256(data).hexdigest()


def entries(path):
    return dict((name, digest) for digest, name in
                (line.split('  ', 1) for line in path.read_text().splitlines()))


def blob(ref, name):
    return subprocess.check_output(['git', 'show', f'{ref}:{name}'], cwd=ROOT)


if 'audit' in sys.argv:
    first = (HERE / 'results/setup-freeze.log').read_bytes()
    repeated = (HERE / 'results/setup-repeat-freeze.log').read_bytes()
    assert first == repeated, 'Repeat package inventories differ'
    packages = sum(bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*==\S+', line)) for line in first.decode().splitlines())
    identity = {'same_environment_freeze': True, 'external_pinned_packages': packages,
                'freeze_sha256': sha(first), 'local_projects': 14}
    (HERE / 'results/environment-repeat.json').write_text(json.dumps(identity, indent=2) + '\n')
    assert json.loads((HERE / 'results/lock-repeat-identity.json').read_text())['identical']
    go = json.loads((HERE / 'results/official-go-final-distribution.log').read_text())
    assert go['distribution_files_verified'] == 14500 and go['exact_file_inventory']
    assert go['archive_sha256'] == '9e9b755d63b36acf30c12a9a3fc379243714c1c6d3dd72861da637f336ebb35b'
    baseline = json.loads((HERE / 'results/baseline/summary.json').read_text())
    failed = [item['name'] for item in baseline['results'] if item['actual_exit']]
    assert failed == ['control-plane'], failed
    assert 'Could not refresh instance' in (HERE / 'results/baseline/control-plane.log').read_text()
    assert len(baseline['build_artifacts']) == 3
    # The first root TS result was cached. A separate final-driver fresh run is
    # mandatory before reporting new TS execution, rather than laundering cache hits.
    fresh = json.loads((HERE / 'results/ts-fresh/summary.json').read_text())
    assert fresh['fresh_turbo_execution']
    ts = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', (HERE / 'results/ts-fresh/typescript-root.log').read_text())
    assert re.search(r'Cached:\s+0 cached', ts)
    assert not re.search(r'Cached:\s+[1-9][0-9]* cached', ts)
    print(json.dumps(identity))
    print('PASS: fixed-input lock repeat, exact Go identity, baseline exits/build identities and explicit fresh TS metadata')
    raise SystemExit(0)

if 'seal' in sys.argv:
    # The Windows artifact reader emitted CRLF. Normalize only this new summary;
    # its JSON values and the independently verified ZIP digests stay identical.
    summary = HERE / 'results/scan-ci-artifact-review.json'
    summary.write_text(summary.read_text(), newline='\n')
    for path in HERE.rglob('*.log'):
        text = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', path.read_text())
        text = '\n'.join(line.expandtabs(8).rstrip(' \t') for line in text.splitlines()).rstrip('\n')
        path.write_text(text + '\n' if text else '')
    for filename, names in [('SOURCE-SHA256SUMS', SOURCES), ('DOCUMENT-SHA256SUMS', DOCS)]:
        (HERE / filename).write_text(''.join(f'{sha((ROOT / name).read_bytes())}  {name}\n' for name in names))
    files = sorted(path for path in HERE.rglob('*') if path.is_file() and path.name != 'SHA256SUMS')
    (HERE / 'SHA256SUMS').write_text(''.join(f'{sha(path.read_bytes())}  {path.relative_to(HERE).as_posix()}\n' for path in files))
manifest = entries(HERE / 'SHA256SUMS')
assert set(manifest) == {path.relative_to(HERE).as_posix() for path in HERE.rglob('*') if path.is_file() and path.name != 'SHA256SUMS'}
for name, digest in manifest.items():
    path = HERE / name
    assert path.resolve().is_relative_to(HERE) and sha(path.read_bytes()) == digest, name
for filename, names in [('SOURCE-SHA256SUMS', SOURCES), ('DOCUMENT-SHA256SUMS', DOCS)]:
    identities = entries(HERE / filename)
    assert set(identities) == set(names)
    for name, digest in identities.items():
        assert sha((ROOT / name).read_bytes()) == digest, name
for packet, ref, count in [('P1-baseline', '2deb9469de97fcbc67a2da6547bbd5e13190c65c', 121),
                           ('P3-CI09', '0670bbb85c39b3fb3092e8cd1f4fde3b2df2b6f3', 37),
                           ('P3.5', 'f17be779c62580d669378e566dc1360826b70645', 35),
                           ('P3.6', BASE, 69)]:
    folder = HERE.parent / packet
    relative = folder.relative_to(ROOT).as_posix()
    assert (folder / 'SHA256SUMS').read_bytes() == blob(ref, relative + '/SHA256SUMS')
    old = entries(folder / 'SHA256SUMS')
    assert len(old) == count
    for name, digest in old.items():
        assert sha((folder / name).read_bytes()) == digest, f'Prior committed evidence changed: {packet}/{name}'
for name in ('apps/control-plane/app/services/api_key_service.py',
             'apps/control-plane/app/db/database.py', 'apps/control-plane/db/rls/001_tenant_rls.sql'):
    assert (ROOT / name).read_bytes() == blob(BASE, name), 'Production transaction/RLS source changed'
changed = subprocess.check_output(['git', 'diff', BASE, '--name-only'], cwd=ROOT, text=True).splitlines()
assert changed and all(name in SOURCES + DOCS or name.startswith('docs/pilot/evidence/P3-repro/') for name in changed), changed
pattern = rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{36,}|AKIA[0-9A-Z]{16}'
for path in [*(HERE / name for name in manifest), *(ROOT / name for name in SOURCES)]:
    assert not re.search(pattern, path.read_bytes()), f'Credential-pattern review required: {path.name}'
print(f'PASS: {len(manifest)} artifacts, 15 source/two document identities; 121/37/35/69 prior artifacts and production RLS source unchanged')
if '--committed' in sys.argv:
    for path in [*(HERE / name for name in manifest), HERE / 'SHA256SUMS', *(ROOT / name for name in SOURCES + DOCS)]:
        assert blob('HEAD', path.relative_to(ROOT).as_posix()) == path.read_bytes(), path.name
    print('PASS: all packet/source/document identities match committed bytes')
