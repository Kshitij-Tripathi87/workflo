"""Run with the fresh, non-editable assurance-clean Python using -I."""
import importlib
import json
from pathlib import Path
import pkgutil
import sys

import workflo_schema
import workflo_schema.contracts as contracts
from workflo_schema.contracts import RunOutcomeV1

root = Path(__file__).resolve().parents[4]
assert 'assurance-clean' in workflo_schema.__file__, workflo_schema.__file__
modules = [workflo_schema, contracts]
modules.extend(importlib.import_module(info.name) for info in pkgutil.walk_packages(
    workflo_schema.__path__, workflo_schema.__name__ + '.'))
exports = 0
for module in modules:
    for name in getattr(module, '__all__', []):
        exported = getattr(module, name)
        assert exported is not None, (module.__name__, name)
        exports += 1
golden = json.loads((root / 'packages/workflo-schema/tests/fixtures/v1-golden.json').read_text())
for example in golden['outcomes'].values():
    model = RunOutcomeV1.model_validate(example['record'])
    assert RunOutcomeV1.model_validate_json(model.model_dump_json()) == model
print(json.dumps({'python': sys.version, 'schema_origin': workflo_schema.__file__,
                  'modules_imported': len(modules), 'public_exports_resolved': exports,
                  'outcome_roundtrips': len(golden['outcomes']),
                  'assurance_available': importlib.util.find_spec('workflo_schema.contracts.assurance') is not None}, indent=2))
