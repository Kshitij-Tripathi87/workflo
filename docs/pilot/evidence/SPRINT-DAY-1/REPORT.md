# Day 1 · Shared workspace startup

**LOCAL_INTEGRATION_TESTED · 13 December 2026 · sprint/five-day-product**

[Start Workflo](../../LOCAL-WORKSPACE.md) · [Changed implementation paths](paths.txt) · [Commands](commands.log) · [Checksums](SHA256SUMS)

| Revision | SHA |
|---|---|
| Clean C7 base | `8516b49f07d63520d83b3d3f443149a519bdd613` |
| Day 1 implementation | `9484369e59999a05ec1048c2c43c58318c1b9014` |

The evidence commit adds only this packet. The six existing worktrees retained their HEADs, branches and clean status. No existing volumes or PRs changed.

## What a user can do

Start one local process from the guide. Use the private generated owner's email and password in the built dashboard. Open Projects and inspect the membership-bound project created by signup. Sign out and restart. The browser returned to the same organization and project, matched the visible name to the real API response and rejected the previously revoked cookie with HTTP 401.

## Acceptance

Linux x86_64, CPython 3.12.16, pytest 9.2.0, PostgreSQL 16.2, Redis 6.2.14, Node 24.24.0, Next 16.4.6, Playwright 1.62.0 and Chromium 158.0.8127.0. Application tests used the unchanged C7 control plane and dashboard in the sprint worktree. The launcher and restart checks used the implementation content committed above. A further fresh smoke ran after commit.

| Check | Exit | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| Root Compose configuration, standalone Compose 1.29.2 | 0 | 1 | 0 | 0 |
| Startup, quota and login peer subset | 0 | 44 | 0 | 0 |
| [Full control plane including that subset](junit.xml) | 0 | 262 | 0 | 0 |
| [Dashboard preflight](dashboard.txt) | 0 | 13 | 0 | 0 |
| Dashboard lint, strict TypeScript and production build | 0 each | 3 | 0 | 0 |
| Launcher refusal tests | 0 | 5 | 0 | 0 |
| Ruff lint and format checks | 0 each | 2 | 0 | 0 |
| Fresh pip install, pip check and isolated npm ci | 0 each | 3 | 0 | 0 |
| [Fresh and restarted smoke checkpoints](smoke.txt) | 0 | 19 | 0 | 0 |
| [Committed fresh smoke checkpoints](committed.txt) | 0 | 9 | 0 | 0 |

The full backend run used a separate temporary PostgreSQL cluster. JUnit hostname removed. Pytest reported four warnings involving dependencies, collection and parametrization, plus an initial asyncio configuration warning. The previous SQLite callback warning did not recur here. Its cause remains open. npm reported peer warnings. Next warned about module type and rewrote two generated configuration files during build. Only those generated edits were reversed. The build used a separate copy of C7 dashboard dependencies. A separate clean npm install validated the unchanged lockfile. No hosted CI result is claimed.

## Boundaries and failures observed

Root Compose defines db, redis and minio. No Docker daemon was available, so container startup was **NOT_RUN**. The API Dockerfile launches Uvicorn with proxy rewriting disabled. There is no dashboard Dockerfile in apps/dashboard. The launcher uses the actual Python app with normal lifespan and the existing Node TLS ingress. PostgreSQL uses SCRAM, three checksummed migrations, forced tenant policies and separate session storage. Redis requires authentication and persists quota data. Local database connections use loopback. Readiness signals include migration count, Redis process identity, C7 probes and HTTPS responses. No new services, API, schema, permissions or production guard changes.

During development the launcher initially lacked a build, the Compose parser needed requests and the system Chromium wrapper lacked its binary. The initial smoke selected a hidden option, raced logout navigation, assumed a fixed redirect, used a second TLS client and read project data before render. Corrections wait for the specific visible row, exercise logout through the pinned browser and verify denial using the original cookie. A missing-cluster refusal test failed before its guard was added. The table reports final runs only. Raw credentials and browser debug logs are excluded.

**Production NO-GO.** No external ingress, real runner execution, KVM teardown, inference, agent evaluations or trusted receipt were exercised. The next slice is owner project and policy setup followed by Developer-only submission under that pin. Keep execution, QA and trust separately visible.
