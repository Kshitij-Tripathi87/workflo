# Foundation scans

The workflow adds three independent fail-closed jobs alongside existing gates.
No ignore baseline, repository override, auto-fix or dependency upgrade is used.
GitHub required-check settings must still be verified by an authorized operator.

Linux amd64, Python 3.11+: install a pinned tool into a temporary directory:

```sh
python scripts/ci/security/install.py --dest /tmp/workflo-scanners gitleaks osv-scanner syft
python scripts/ci/security/regression.py --mode secrets --bin-dir /tmp/workflo-scanners --output /tmp/workflo-secret-regression
python scripts/ci/security/regression.py --mode dependencies --bin-dir /tmp/workflo-scanners --output /tmp/workflo-dependency-regression
python scripts/ci/security/scan.py secrets --bin-dir /tmp/workflo-scanners --output /tmp/workflo-secrets
python scripts/ci/security/scan.py dependencies --bin-dir /tmp/workflo-scanners --output /tmp/workflo-dependencies
python scripts/ci/security/scan.py sbom --bin-dir /tmp/workflo-scanners --output /tmp/workflo-sbom
```

Use fresh output directories for regression runs. Installer pins are observed
official release API asset SHA256 identities; archives and executable versions
are checked. This is not independent release-signature verification. A corrupted
cache or missing binary fails. No root access or package-manager install occurs.

Secret scanning walks HEAD history with all findings redacted. It uses built-in
rules, an empty ignore file and ignores inline allow comments; repository config
cannot silently replace the rules. Synthetic positive/negative tests verify real
tool exits and that the synthetic token is absent from retained artifacts. Reports
may contain file/commit identities, never intentional unredacted credential values.
Do not send findings or underlying credentials to an external model.

Dependency scanning uses only committed source exported through Git archive.
OSV receives public package coordinates for advisory lookup. Resolution/call
analysis is disabled; no repository build scripts, dependency install or fixes
execute. Findings and scanner/network/parse errors fail. Coverage is limited to
supported manifests/lockfiles and exact package versions the tool discovers;
unresolved Python ranges are not proof of an audited runtime. Frozen Python
dependency installation is still P3.1. No vulnerability is suppressed to green.

Syft produces separate CycloneDX source inventories for CLI, runner and guest
engine, with exact source revision, hashes and cataloged-package counts in
coverage.json. Syft does not catalog PEP 621 declarations; a standard-library
parser overlays direct runtime dependency names and original requirement strings
as explicitly **declared-unresolved** components, without fabricated versions.
Build/optional extras and transitive runtime/image packages are excluded from
that overlay and identified as missing coverage. Cataloged and declared counts
are separate. A zero-dependency Go module may have only a root source component;
do not invent runtime packages. These inventories are not built binary SBOMs,
guest rootfs/package inventories, signed provenance or release acceptance. Final
CLI/runner/guest artifacts require new artifact-bound SBOMs in their build phases.

Official references: [Gitleaks 8.30.1](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1),
[OSV Scanner 2.7.1](https://github.com/google/osv-scanner/releases/tag/v2.7.1),
[Syft 1.57.2](https://github.com/anchore/syft/releases/tag/v1.57.2).
