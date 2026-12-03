"""Verify prior scan CI artifacts in memory; never print matched credentials."""
import hashlib
import io
import json
from pathlib import Path
import sys
import urllib.request
import zipfile

HERE = Path(__file__).resolve().parent
request = Path(sys.argv[1])
expected = HERE.parents[3].parent / '.toolchains/ci-artifact-requests.json'
if request.is_symlink() or request.resolve() != expected.resolve():
    raise RuntimeError('Refusing an input outside the exact task-created URL file')
summaries = []
try:
    for item in json.loads(request.read_text()):
        data = urllib.request.urlopen(item['url'], timeout=60).read()
        if hashlib.sha256(data).hexdigest() != item['sha']:
            raise RuntimeError('CI artifact digest mismatch')
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            suffix = {'secrets': 'actual/secrets.json', 'dependencies': 'actual/dependencies.json',
                      'sbom': 'actual/coverage.json'}[item['kind']]
            names = [name for name in archive.namelist() if name.endswith(suffix)]
            if len(names) != 1:
                raise RuntimeError('Missing/ambiguous CI report')
            report = json.loads(archive.read(names[0]))
        summary = {'artifact': item['id'], 'sha256': item['sha'], 'sha256_verified': True, 'kind': item['kind'],
                   'run': 46862646510, 'run_head': '5804391ea0f798ba7eff385c3ea023e3cc98bc21'}
        if item['kind'] == 'secrets':
            if not all(row.get('Secret') in ('REDACTED', '[REDACTED]', '') for row in report):
                raise RuntimeError('Unredacted report: stop without displaying findings')
            summary['redacted_pattern_findings'] = len(report)
        elif item['kind'] == 'dependencies':
            summary['vulnerable_package_occurrences'] = sum(bool(package.get('vulnerabilities'))
                for source in report.get('results', []) for package in source.get('packages', []))
        else:
            summary['source_revision'] = report['revision']
            summary['coverage'] = report['components']
        summaries.append(summary)
        print(json.dumps(summary))
    (HERE / 'results/scan-ci-artifact-review.json').write_text(json.dumps(summaries, indent=2) + '\n')
finally:
    # This is the exact ephemeral, task-created URL input; never Git evidence.
    request.unlink()
