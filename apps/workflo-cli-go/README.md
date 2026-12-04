# Native Workflo CLI — development pilot

This is an incremental implementation of ADR-0024. It currently provides
--help, --version, OAuth device authentication (auth login/status/logout),
doctor [--json], and an offline run --dry-run preview.

## Authentication

The native CLI uses the existing control-plane OAuth device endpoints:
POST /oauth/device/authorize, POST /oauth/token, and POST /oauth/revoke.
The client requests the existing workflo_cli client scopes and does not
receive or handle the user's password.

Hosted control plane (HTTPS):

    export WORKFLO_AUTH_BASE_URL=https://control.example.com
    workflo auth login
    workflo auth status
    workflo auth logout

Local development control plane:

    workflo auth login --base-url http://127.0.0.1:3001 \
      --allow-insecure-loopback

The device code is never printed; only the user code and same-origin
verification URL are displayed. OAuth responses and HTTP headers are bounded.
The client does not follow redirects or use ambient HTTP proxies. HTTP is
accepted only for an explicitly enabled numeric loopback address.

Refresh credentials are stored only in the native OS credential vault through
github.com/zalando/go-keyring (macOS Keychain, Windows Credential Manager,
or Linux Secret Service). There is deliberately no plaintext file fallback:
if the OS vault is unavailable, login fails and the newly issued refresh token
is best-effort revoked. auth status confirms only local credential presence;
the server decides whether a token remains valid when it is used. auth logout
removes local credentials even when server-side revocation cannot be confirmed,
and reports that limitation.

## Current limits

doctor reports NOT_ASSESSED for client and strict runner readiness. An
explicit --control-plane may check the existing health endpoint only; this
does not establish authentication, run readiness or isolation.

The Go CLI does not yet submit runs, cancel runs, enroll or claim runners,
execute sandbox workloads, or verify receipts. The run preview requires a
GitHub HTTPS repository and a full lowercase 40-character commit SHA. It only
checks syntax: it does not check repository access, commit existence, policy,
profile or runner eligibility. It does not submit a run or create a sandbox.

With Go 1.25.5:

    cd apps/workflo-cli-go
    go test ./...
    go run ./cmd/workflo --help
    go run ./cmd/workflo auth --help
    go run ./cmd/workflo doctor --json
    go run ./cmd/workflo doctor --control-plane https://control.example.com --json
    go run ./cmd/workflo run --repo https://github.com/acme/project \
      --ref 0123456789abcdef0123456789abcdef01234567 --test --dry-run --json

This is not a release binary and does not prove Firecracker/KVM isolation,
host-side teardown, signed receipt binding, or offline receipt acceptance.
