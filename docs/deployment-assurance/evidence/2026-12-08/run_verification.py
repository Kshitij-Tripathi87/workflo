"""Reproduce checkout-pinned checks without the shared venv's editable imports."""
from pathlib import Path
import json
import os
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
DEPENDENCIES = ROOT.parent / '.venv-m1/Lib/site-packages'
PATHS = [ROOT / 'apps/control-plane'] + sorted(ROOT.glob('packages/*/src')) + [
    ROOT / 'worker/src', ROOT / 'apps/worker-engine/src',
    ROOT / 'apps/sandbox-executor/src', DEPENDENCIES,
]

def run(name, code):
    temp = ROOT.parent / '.cache-m1' / ('assurance-' + name)
    temp.mkdir(parents=True, exist_ok=True)
    if 'pytest.main([' in code:
        code = code.replace('pytest.main([', 'pytest.main(["--basetemp=' + str(temp / 'pytest').replace('\\', '/') + '", ')
    bootstrap = 'import sys; sys.path[:0] = ' + repr([str(p) for p in PATHS]) + '; ' + code
    command = [sys.executable, '-I', '-c', bootstrap]
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True,
                            encoding='utf-8', errors='replace',
                            env={**os.environ, 'PYTHONIOENCODING': 'utf-8', 'TEMP': str(temp), 'TMP': str(temp)})
    (HERE / (name + '.txt')).write_text(result.stdout + result.stderr, encoding='utf-8')
    return {'name': name, 'command': command, 'exit_code': result.returncode}

if __name__ == '__main__':
    jobs = {
        'schema-pinned': "import workflo_schema, pytest; print('schema origin:', workflo_schema.__file__); raise SystemExit(pytest.main(['packages/workflo-schema/tests', '-ra', '--tb=long', '--junitxml=' + str(__import__('pathlib').Path('docs/deployment-assurance/evidence/2026-12-08/schema-pinned.xml'))]))",
        'trust-pinned': "import sandbox_isolation, workflo_schema, pytest; print('isolation origin:', sandbox_isolation.__file__); print('schema origin:', workflo_schema.__file__); raise SystemExit(pytest.main(['packages/sandbox-isolation/tests', '-ra', '--tb=long', '--junitxml=docs/deployment-assurance/evidence/2026-12-08/trust-pinned.xml']))",
        'schema-exports': "import runpy; sys.argv = ['export_schemas.py', '--check']; runpy.run_path('packages/workflo-schema/scripts/export_schemas.py', run_name='__main__')",
    }
    jobs['trust-writable-temp'] = jobs['trust-pinned'].replace('trust-pinned.xml', 'trust-writable-temp.xml')
    jobs['worker-contracts'] = "import pytest; raise SystemExit(pytest.main(['worker/tests/test_assignment.py', 'worker/tests/test_assignment_v2.py', 'worker/tests/test_m1_assignment.py', 'worker/tests/test_protocol.py', '-ra', '--tb=long', '--junitxml=docs/deployment-assurance/evidence/2026-12-08/worker-contracts.xml']))"
    jobs['control-regression'] = "import pytest; raise SystemExit(pytest.main(['apps/control-plane/tests/test_identity_binding.py', 'apps/control-plane/tests/test_durable_dispatch.py', 'apps/control-plane/tests/test_run_subresource_authz.py', 'apps/control-plane/tests/test_inference_gateway.py', 'apps/control-plane/tests/test_m1_verified_evidence_postgres.py', '-ra', '--tb=long', '--junitxml=docs/deployment-assurance/evidence/2026-12-08/control-regression.xml']))"
    selected = sys.argv[1:] or ['schema-pinned', 'trust-writable-temp', 'schema-exports']
    results = [run(name, jobs[name]) for name in selected]
    (HERE / ('results-' + '-'.join(selected) + '.json')).write_text(json.dumps(results, indent=2), encoding='utf-8')
    for result in results:
        print(result['name'], 'exit=', result['exit_code'])
    raise SystemExit(int(any(r['exit_code'] for r in results)))
