# WF-002-C0 | Baseline audit, 12 December 2026

Linux x86_64 LOCAL_INTEGRATION in wf002c. Control plane at 71ae098b5c5c1985d6aa40b328996db9813322c4. Next.js production build at 4892836a24257ca64db42b804fa9b87cf34748e1, which adds only README and download instructions. No application code changes between the two commits.

| Check | Exit | Passed | Failed | Skipped |
|---|---:|---:|---:|---:|
| PostgreSQL 16.2 control plane, Python 3.12.16 | 0 | 243 | 0 | 0 |
| Dashboard lint, TypeScript 5.9.3, Next.js 16.4.6 build on Node 24.24.0 | 0 | 3 | 0 | 0 |
| Home links in Chromium 158.0.8127.0 | 1 | 1 | 3 | 0 |

The dashboard build generated only / and /voice plus Next’s error route. /projects, /runs and /settings returned HTTP 404. /voice returned 200. Browser automation initially could not launch the system wrapper because its binary was absent. Repeated with a local Chromium binary. The four pytest warnings match B. The build auto-edited tsconfig.json and next-env.d.ts. Those generated edits were discarded in the new worktree.

No C acceptance or review claimed. PostgreSQL used wf_owner for bootstrap and workflo_runtime for restricted requests, both NOSUPERUSER NOBYPASSRLS. GitHub Actions ZIP availability and digests were checked via Actions metadata. No installer was signed, repackaged or released here.
