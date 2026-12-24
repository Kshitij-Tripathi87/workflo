# Run-scoped networks and offline Python wheel preparation

This review branch combines #156 and #157 on main 93e1b5b5c6851c2eab8c024b650fe513e6a8243d. It covers the Python CLI and Linux namespace supervisor. It does not qualify production, Docker, Windows, macOS, KVM, or trusted receipts.

## Operator guide

Reserve 10.200.0.0/16 for the runner. Each sandbox ID deterministically selects a /29. Overlapping host routes or a busy lease stop setup before link creation. Use a fresh run ID on collision. Lock files persist under /run/workflo/sandbox-network but kernel locks end at close or process exit. Do not delete lock files to displace a live run. After a crash, inspect namespace, route, veth and resolver ownership before operator cleanup. Setup never adopts a namespace or signals a resolver identified by its address. The shared namespace still does not enforce separate identities for processes inside one run.

For a local Python project, track both requirements.txt and workflo-wheels/ in Git. Use one exact pin per line, e.g. `example==1.0 --hash=sha256:<64 lowercase hex digits>`, with a hash computed from the reviewed wheel. Include all transitive dependencies and corresponding normalized, lowercase `example-1.0-py3-none-any.whl` files. Run:

```sh
workflo run --path /absolute/path/to/checkout --test --dry-run
workflo run --path /absolute/path/to/checkout --test
```

The plan reports offline_wheels. A dry run selects a mode only. Actual preflight runs inside a new Linux user and network namespace plus bubblewrap mount, PID, UTS and IPC isolation. It needs util-linux unshare, bwrap, /usr/bin/python3 and compatible runner-provisioned pip. Only staged inputs, system libraries, Python, trusted tooling and a fresh output directory are bound. No host installer fallback. The worker limits CPU, address space, scratch and file sizes. The 60-second wait bounds the installer. Cancellation waits for cleanup. Accepted inputs are limited to 128 pins, 64 MiB total wheel bytes and 128 MiB expanded data. Direct URLs, source builds, .pth hooks, native extensions and .data layouts are unsupported. Selected checkout symlinks now abort snapshot creation. Other ecosystems and networked installation remain blocked.

Prepared files are published to a fresh workspace/prepared-site only after success. App and test Python paths include that directory. The dependencies_resolved event records lock and output digests before workloads run. This writable workspace is untrusted after launch. A repository-provided hash proves consistency only. It cannot establish package safety or provenance. Remote runs retain vendor mode. Offline preparation does not use the workload cgroup or constitute strict microVM isolation.

## Local evidence

Linux x86_64 Debian 13, Python 3.12.16, system Python 3.13 for preparation, pip 26.3, bubblewrap 0.12.0. Tested e01cda513e7b3fce2b1671b62250b3481bdc69e7 with the development venv. Run at repository root.

```sh
export PYTHONPATH=packages/sandbox-runtime/src:packages/workflo-schema/src:packages/sandbox-isolation/src:packages/workflo-utils/src:apps/worker-engine/src:apps/workflo-cli/src:apps/sandbox-executor/src:packages/cortex-auth/src:packages/probe-engine/src:packages/workflo-datahub/src:supervisor/src:workflo-ai-integration/src
unset ALL_PROXY all_proxy
python -m pytest -q supervisor/tests --tb=short -rs --junitxml=/tmp/wf-ipc.xml
python -m pytest -q packages/sandbox-runtime/tests --ignore=packages/sandbox-runtime/tests/integration --tb=short -rs --junitxml=/tmp/wf-runtime.xml
python -m pytest -q apps/workflo-cli/tests --tb=short -rs --junitxml=/tmp/wf-cli.xml
python -m pytest -q packages/sandbox-runtime/tests/integration --tb=short -rs --junitxml=/tmp/wf-integration.xml
python -m pytest -q packages/workflo-schema/tests --tb=short -rs --junitxml=/tmp/wf-schema.xml
```

| Suite | Exit | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| Supervisor IPC | 1 | 1 | 11 | 0 |
| Runtime unit | 0 | 387 | 0 | 1 |
| Python CLI | 0 | 171 | 0 | 0 |
| Runtime integration | 0 | 7 | 0 | 34 |
| Schema | 0 | 335 | 0 | 0 |

The sandbox denies AF_UNIX creation with EPERM, blocking 11 IPC cases. The 34 root-only checks require the external Linux gate. One platform-specific seccomp test skipped. The seven integration passes include an actual offline pip install, a second isolated import, malformed wheel rejection and supervisor digest recording. The first GitHub run on a54121a stopped at firewall readback. Consult PR #159 for later commit-specific results. No production approval.
