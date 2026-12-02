"""Copy the identical PostgreSQL fixture into the other control-plane gate."""
from pathlib import Path

root = Path(__file__).resolve().parents[4]
control = (root / '.github/workflows/control-plane.yml').read_text()
path = root / '.github/workflows/validate.yml'
review = path.read_text()
assert '    services:' not in review
fixture = control.split('    services:\n', 1)[1].split('    steps:\n', 1)[0]
review = review.replace('    runs-on: ubuntu-latest\n',
                        '    runs-on: ubuntu-latest\n    services:\n' + fixture, 1)
assert 'pip install -e "./apps/control-plane[dev]"' in review
review = review.replace('pip install -e "./apps/control-plane[dev]"',
                        'pip install -e "./apps/control-plane[dev,postgres]" "asyncpg==0.32.0"', 1)
provision = control.split('      - name: Provision separate PostgreSQL fixture roles\n', 1)[1].split('      - name: Run tests\n', 1)[0]
review = review.replace('      - name: Run architecture review\n',
                        '      - name: Provision separate PostgreSQL fixture roles\n' + provision + '\n      - name: Run architecture review\n', 1)
path.write_text(review)
print('Copied identical service/env/provision/bootstrap/evidence steps; gates unchanged')
