"""Summarize findings without printing credential values or matched context."""
from collections import Counter
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
results = HERE / 'results'
secrets = json.loads((results / 'actual-secrets/secrets.json').read_text())
if any(finding.get('Secret') not in ('REDACTED', '[REDACTED]', '') for finding in secrets):
    raise RuntimeError('Unredacted secret field; do not print or publish the report')
dependencies = json.loads((results / 'actual-dependencies/dependencies.json').read_text())
packages = []
for source in dependencies.get('results', []):
    for item in source.get('packages', []):
        vulnerabilities = item.get('vulnerabilities', [])
        if vulnerabilities:
            packages.append({'name': item['package']['name'], 'version': item['package']['version'],
                             'ecosystem': item['package']['ecosystem'],
                             'vulnerability_ids': [v['id'] for v in vulnerabilities]})
summary = {'source_revision': 'f17be779c62580d669378e566dc1360826b70645',
           'secret_findings': len(secrets),
           'secret_rules': dict(Counter(x['RuleID'] for x in secrets)),
           'secret_values_redacted': True,
           'dependency_occurrences_with_vulnerabilities': len(packages),
           'vulnerable_packages': packages,
           'disposition': 'OPEN; no suppression, dependency upgrade, rotation or acceptance performed'}
(results / 'finding-summary.json').write_text(json.dumps(summary, indent=2) + '\n')
print(json.dumps({key: value for key, value in summary.items() if key != 'vulnerable_packages'}, indent=2))
