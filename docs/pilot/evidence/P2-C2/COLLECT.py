"""Read-only exact-object donor comparison; no checkout, execution or integration."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BASE = '0670bbb85c39b3fb3092e8cd1f4fde3b2df2b6f3'
MAIN = '639199678e403bde7e3060efcb563c3113f4e160'
DONORS = {'78': '140e373d3f37f642ba6b5ff389a68a20ffc12e8d',
          '96': '566a89557e000d74cf5ded20e3aefd5cbfd34bbb',
          '97': '9667c1d56cd91bd2e9751f1ffb1087e707037d5d'}
records = []
commands = []


def git(*args):
    command = ['git', *args]
    result = subprocess.run(command, cwd=ROOT, capture_output=True)
    commands.append(f'UTC: {datetime.now(timezone.utc).isoformat()}\nCWD: <repo>/.worktrees/impl-p2-c2\nCOMMAND: {shlex.join(command)}\nACTUAL EXIT: {result.returncode}\n')
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace'))
    return result.stdout


def source(ref, path, label):
    data = git('show', f'{ref}:{path}')
    records.append({'label': label, 'ref': ref, 'path': path,
                    'sha256': hashlib.sha256(data).hexdigest(), 'bytes': len(data)})
    return data.decode()


inputs = ['AGENTS.md', 'PRODUCT_BOUNDARIES.md',
          'docs/agent-workspace/API-CONTRACT-FREEZE-M1.md',
          'docs/agent-workspace/CLI-PRODUCT-SPEC.md',
          'docs/pilot/contracts/M1-INTERFACE-DRAFT.md',
          'packages/workflo-schema/src/workflo_schema/contracts/canonical.py',
          'worker/src/workflo_worker_host/assignment.py',
          'apps/control-plane/app/api/oauth.py',
          'apps/control-plane/app/api/v1/auth.py',
          'apps/control-plane/app/services/run_service.py',
          'apps/workflo-cli-go/go.mod',
          'apps/workflo-cli-go/internal/cli/cli.go']
inputs += sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / 'docs/adr').glob('ADR-00*.md')
                 if any(p.name.startswith(f'ADR-{n:04d}-') for n in range(15, 21)))
for path in inputs:
    source(BASE, path, 'baseline')

pattern = re.compile(r'/oauth|/v1/auth|workflo:runs|run_tests|read_reports|scope|RunAttempt|DispatchOutbox|outbox|queued|queued|RLS_ENABLED|rls_enabled|keyring|plaintext|fallback|module |^go |dry.run|DryRun|canonical|sha256|sort_keys|User|membership|timeout', re.I)
snippets = []
for number, ref in DONORS.items():
    tree = git('ls-tree', '-r', '--name-only', ref, 'apps/workflo-cli-go', 'apps/control-plane').decode().splitlines()
    changed = git('diff', '--name-only', f'{MAIN}...{ref}').decode()
    (HERE / f'donor-{number}-changed-paths.txt').write_text(changed)
    candidates = ['apps/workflo-cli-go/go.mod',
                  'apps/workflo-cli-go/internal/auth/client.go',
                  'apps/workflo-cli-go/internal/auth/store.go',
                  'apps/workflo-cli-go/internal/oauth/client.go',
                  'apps/workflo-cli-go/internal/credstore/store.go',
                  'apps/workflo-cli-go/internal/cli/run.go',
                  'apps/control-plane/app/api/v2.py',
                  'apps/control-plane/integration_tests/test_v2_postgres_concurrency.py']
    for path in candidates:
        if path not in tree:
            continue
        text = source(ref, path, f'donor-{number}')
        lines = text.splitlines()
        selected = set()
        for index, line in enumerate(lines):
            if pattern.search(line):
                selected.update(range(max(0, index - 2), min(len(lines), index + 3)))
        snippets.append(f'\n## PR #{number} @ {ref}: {path}\n' + '\n'.join(f'{i + 1}: {lines[i]}' for i in sorted(selected)))
(HERE / 'source-excerpts.txt').write_text('\n'.join(snippets) + '\n')
(HERE / 'source-identities.json').write_text(json.dumps(records, indent=2) + '\n')
(HERE / 'commands.log').write_text('\n'.join(commands))
print(f'Collected {len(records)} exact Git-object identities; three donor diffs and selected numbered source excerpts')
