# Native Workflo CLI — development skeleton

This is an early implementation of ADR-0024. It currently provides `--help`,
`--version`, and `doctor [--json]` only. `doctor` reports `NOT_ASSESSED` for
both client and strict runner: it does not establish readiness or isolation.
Native authentication, run submission, cancellation and receipt verification do
not exist yet. Existing Python CLI functionality is unchanged.

With Go 1.25.5:

```sh
cd apps/workflo-cli-go
go test ./...
go run ./cmd/workflo --help
go run ./cmd/workflo doctor --json
```

This program makes no network requests and executes no repository code. It is
not a release binary and does not prove Firecracker/KVM or receipt acceptance.
