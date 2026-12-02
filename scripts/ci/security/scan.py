"""Fail-closed source scans. No repository code, dependency builds or fixes run."""
import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import tempfile
import tomllib
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def run(command, cwd, output, label, env=None):
    started = datetime.now(UTC).isoformat()
    result = subprocess.run([str(x) for x in command], check=False, cwd=cwd, env=env,
                            capture_output=True, text=True, timeout=600)
    (output / (label + '.log')).write_text(result.stdout + result.stderr)
    with (output / 'commands.jsonl').open('a') as record:
        record.write(json.dumps({'utc': started, 'cwd': str(cwd),
                                 'command': [str(x) for x in command],
                                 'exit_code': result.returncode}) + '\n')
    print(f'{label}: actual exit {result.returncode}', flush=True)
    return result.returncode


def secret_scan(binary, source, output, history=False):
    with tempfile.TemporaryDirectory(prefix='workflo-scan-config-') as name:
        config = Path(name)
        # Use built-in detection rules, not repository-controlled suppressions.
        (config / 'gitleaks.toml').write_text('[extend]\nuseDefault = true\n')
        (config / '.gitleaksignore').write_text('')
        env = {key: value for key, value in os.environ.items() if not key.startswith('GITLEAKS_')}
        command = [binary, 'git' if history else 'dir', str(source),
                   '--redact=100', '--no-banner', '--no-color',
                   '--ignore-gitleaks-allow', '--config', config / 'gitleaks.toml',
                   '--gitleaks-ignore-path', config / '.gitleaksignore',
                   '--report-format=json', '--report-path', output / 'secrets.json',
                   '--timeout=300']
        if history:
            command.append('--log-opts=HEAD')
        return run(command, source, output, 'secrets', env)


def dependency_scan(binary, source, output):
    with tempfile.TemporaryDirectory(prefix='workflo-osv-config-') as name:
        config = Path(name) / 'osv.toml'
        config.write_text('')
        return run([binary, 'scan', 'source', '--recursive', '--no-resolve',
                    '--no-call-analysis=go', '--no-call-analysis=rust', '--all-vulns',
                    '--all-packages', '--config', config, '--format=json',
                    '--output-file', output / 'dependencies.json', str(source)],
                   source, output, 'dependencies')


def source_sboms(binary, source, output, revision):
    coverage = {'revision': revision, 'scope': 'source-only; not built binary or guest/runtime image',
                'unresolved_dependencies': 'Python ranges and absent build/image inventories are not fully resolved',
                'components': []}
    for label, relative in [('cli', 'apps/workflo-cli-go'), ('runner', 'worker'),
                            ('guest', 'apps/worker-engine')]:
        destination = output / (label + '.cdx.json')
        code = run([binary, 'scan', 'dir:' + str(source / relative),
                    '--source-name', 'workflo-' + label + '-source',
                    '--source-version', revision,
                    '-o', 'cyclonedx-json=' + str(destination)], source, output, 'sbom-' + label)
        if code:
            return code
        document = json.loads(destination.read_text())
        if document.get('bomFormat') != 'CycloneDX' or not document.get('metadata', {}).get('component'):
            raise RuntimeError('Missing source SBOM identity')
        components = document.get('components', [])
        cataloged_count = len(components)
        # Syft does not catalog PEP 621 pyproject declarations. Add an explicit
        # declared-only overlay, without inventing installed/resolved versions.
        manifest = source / relative / 'pyproject.toml'
        declared_count = 0
        if manifest.is_file():
            project = tomllib.loads(manifest.read_text())['project']
            for requirement in project.get('dependencies', []):
                match = re.match(r'([A-Za-z0-9][A-Za-z0-9._-]*)', requirement)
                if not match:
                    raise RuntimeError('Unrecognized declared dependency')
                name = re.sub(r'[-_.]+', '-', match.group(1)).lower()
                components.append({'type': 'library', 'name': name,
                                   'bom-ref': f'workflo-declared:{label}:{declared_count}',
                                   'purl': 'pkg:pypi/' + name,
                                   'properties': [{'name': 'workflo:inventory-status', 'value': 'declared-unresolved'},
                                                  {'name': 'workflo:declared-requirement', 'value': requirement}]})
                declared_count += 1
        root_component = document['metadata']['component']
        root_component.setdefault('properties', []).append(
            {'name': 'workflo:inventory-scope', 'value': 'source-only; no installed/runtime version assurance'})
        document['components'] = components
        destination.write_text(json.dumps(document, indent=2) + '\n')
        coverage['components'].append({'name': label, 'path': relative,
                                       'cataloged_packages': cataloged_count,
                                       'declared_unresolved_runtime_dependencies': declared_count,
                                       'excluded': 'build and optional extras, transitive packages, runtime/image contents',
                                       'sha256': hashlib.sha256(destination.read_bytes()).hexdigest()})
    (output / 'coverage.json').write_text(json.dumps(coverage, indent=2) + '\n')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['secrets', 'dependencies', 'sbom'])
    parser.add_argument('--bin-dir', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    tool = {'secrets': 'gitleaks', 'dependencies': 'osv-scanner', 'sbom': 'syft'}[args.mode]
    binary = args.bin_dir.resolve() / tool
    if not binary.is_file():
        raise RuntimeError(f'Required scanner unavailable: {tool}')
    if args.mode == 'secrets':
        return secret_scan(binary, ROOT, output, history=True)
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    # Scan committed files only, never local vaults, ignored installs or caches.
    data = subprocess.check_output(['git', 'archive', '--format=tar', 'HEAD'], cwd=ROOT)
    with tempfile.TemporaryDirectory(prefix='workflo-source-scan-') as name:
        source = Path(name)
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            archive.extractall(source, filter='data')
        if args.mode == 'dependencies':
            return dependency_scan(binary, source, output)
        return source_sboms(binary, source, output, revision)


if __name__ == '__main__':
    raise SystemExit(main())
