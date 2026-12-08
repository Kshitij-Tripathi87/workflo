"""Record non-secret repository provenance and hash this task's artifacts."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]

def git(*args, root=ROOT):
    command = ['git', '-c', 'safe.directory=' + root.as_posix(), '-C', str(root), *args]
    result = subprocess.run(command, capture_output=True, text=True)
    return {'command': command, 'exit_code': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr}

def main():
    relative = 'packages/workflo-schema/src/workflo_schema/contracts/assurance.py'
    inventory = {
        'sha': git('rev-parse', 'HEAD'), 'branch': git('branch', '--show-current'),
        'final_status': git('status', '--porcelain=v1'), 'branches': git('branch', '-a'),
        'assurance_history': git('log', '--all', '--oneline', '--', relative),
        'other_checkout_sha': git('rev-parse', 'HEAD', root=ROOT.parent / 'source'),
        'candidate_files': {str(root / path): (root / path).exists()
            for root in (ROOT, ROOT.parent / 'source')
            for path in (relative, relative.replace('assurance.py', 'test_assurance_contracts.py'))},
        'dashboard_pages': [p.relative_to(ROOT).as_posix() for p in (ROOT / 'apps/dashboard').rglob('page.tsx')],
        'diff_check': git('diff', '--check'),
    }
    (HERE / 'repository-inventory.json').write_text(json.dumps(inventory, indent=2), encoding='utf-8')
    clean_python = ROOT.parent / '.cache-m1/assurance-clean/Scripts/python.exe'
    result = subprocess.run([str(clean_python), '-I', '-c',
        "import importlib.metadata as m,json; print(json.dumps({d.metadata['Name']:d.version for d in m.distributions()},indent=2))"],
        capture_output=True, text=True, check=True)
    (HERE / 'installed-packages.json').write_text(result.stdout, encoding='utf-8')
    files = [ROOT / 'docs/architecture/CURRENT_TO_TARGET_MAP.md',
             ROOT / 'packages/sandbox-isolation/tests/test_m1_signer.py']
    files.extend(p for p in (ROOT / 'docs/deployment-assurance').rglob('*')
                 if p.is_file() and p.name != 'SHA256SUMS.json' and '__pycache__' not in p.parts)
    missing = []
    for path in files:
        if path.suffix == '.md':
            for target in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
                resolved = path.parent / target.split('#')[0]
                if '://' not in target and resolved.name != 'SHA256SUMS.json' and not resolved.exists():
                    missing.append((str(path), target))
    assert not missing, missing
    (HERE / 'SHA256SUMS.json').write_text(json.dumps({p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in sorted(set(files))}, indent=2), encoding='utf-8')
    print('Recorded inventory, installed versions, valid task links and', len(set(files)), 'artifact hashes.')
    assert inventory['diff_check']['exit_code'] == 0

if __name__ == '__main__':
    main()
