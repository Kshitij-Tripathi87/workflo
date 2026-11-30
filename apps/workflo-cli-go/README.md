# Native Workflo CLI — development skeleton

This is an early implementation of ADR-0024. It currently provides `--help`,
`--version`, `doctor [--json]`, and an offline `run --dry-run` preview.
`doctor` reports `NOT_ASSESSED` for client and strict runner readiness. An
explicit `--control-plane` may check the existing health endpoint only; this
does not establish authentication, run readiness or isolation.
Native authentication, run submission, cancellation and receipt verification do
not exist yet. Existing Python CLI functionality is unchanged.

With Go 1.25.5:

```sh
cd apps/workflo-cli-go
go test ./...
go run ./cmd/workflo --help
go run ./cmd/workflo doctor --json
go run ./cmd/workflo doctor --control-plane https://control.example.com --json
go run ./cmd/workflo run --repo https://github.com/acme/project \
  --ref 0123456789abcdef0123456789abcdef01234567 --test --dry-run --json
```

The preview requires a GitHub HTTPS repository and a full lowercase 40-character
commit SHA. It only checks syntax: it does not check repository access, commit
existence, policy, profile or runner eligibility. It does not submit a run or
create a sandbox.

Network access occurs only when a control-plane health check is explicitly
requested. HTTPS is required except for numeric loopback HTTP with an explicit
`--allow-insecure-loopback` flag for local development. Redirects and ambient
HTTP proxies are not used. The CLI executes no repository code. It is
not a release binary and does not prove Firecracker/KVM or receipt acceptance.
