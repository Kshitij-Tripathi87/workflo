package cli

// rootHelp lists only commands this build implements, plus a clearly labelled
// list of M1 commands that are not wired yet. Printing a command that returns
// "not implemented" would make help a false promise.
const rootHelp = `workflo - verify software changes against an exact commit and policy.

Usage:
  workflo <command> [flags]

Commands:
  init              Detect the project and create .workflo/config.yaml
  doctor            Check whether this machine is a usable client or strict runner
  config validate   Validate .workflo/config.yaml
  config show       Print the effective project configuration
  auth login        Authenticate this device against the control plane
  auth refresh      Rotate the stored access and refresh tokens
  auth status       Show the stored identity and credential backend
  auth logout       Revoke the session and remove stored credentials
  run               Submit an exact-SHA run to the control plane
  run status        Retrieve the server-side run status
  version           Print CLI version, build metadata and protocol versions
  help [command]    Show help for a command

Global flags:
  --json            Machine-readable output on stdout (per command)
  -h, --help        Show help
  -v, --version     Print build metadata

Not implemented in this build (planned, M1):
  logs              Stream bounded sanitized logs
  verify            Offline receipt and evidence verification
  runner            Enroll, drain and revoke a customer runner
  completion        Shell completion

Examples:
  workflo init --path .
  workflo doctor
  workflo doctor --json
  workflo config validate
  workflo auth login
  workflo auth status --json

Run report:
  The CLI keeps execution, QA and trust outcomes separate. Exit 0 means the
  run completed with a verified teardown and no findings. A failing test is a
  QA finding, not an infrastructure error, and an unverified receipt is never
  reported as success. See docs/agent-workspace/DS-01-CLI-CONTRACT-FREEZE.md.
`

// commandHelp is the per-command help text.
var commandHelp = map[string]string{
	"init": `workflo init - detect the project and create .workflo/config.yaml

Usage:
  workflo init [--path DIR] [--force] [--dry-run] [--json]

Flags:
  --path DIR    Project root (default: current directory)
  --force       Regenerate an existing config instead of refusing
  --dry-run     Print the proposed config and write nothing
  --json        Machine-readable result on stdout

Behavior:
  Detection reads manifest names only (pyproject.toml, requirements.txt,
  package.json, go.mod, pom.xml, build.gradle*) and never executes
  repository code, installers or test commands. An existing config is never
  overwritten without --force. No credentials are collected.

Exit codes:
  0  config written (or previewed with --dry-run)
  5  config already exists without --force, or detection/config failed
`,
	"doctor": `workflo doctor - check client readiness and runner eligibility

Usage:
  workflo doctor [--path DIR] [--json]

Flags:
  --path DIR    Project root whose config is validated (default: .)
  --json        Machine-readable report on stdout

Verdicts:
  CLIENT_READY             usable CLI client; strict runs must go to a remote
                           customer-owned Linux KVM runner
  RUNNER_STRICT_ELIGIBLE   Linux host with KVM and pinned Firecracker artifacts
  RUNNER_DEV_ONLY          Linux host that cannot satisfy the strict profile
  RUNNER_INELIGIBLE        a blocking client check failed

Behavior:
  Read-only. It never installs packages, opens privileged devices for long,
  changes policy or starts a VM. Missing artifacts are NOT_CONFIGURED, never
  silently satisfied by Docker, WSL2 or a namespace run.

Exit codes:
  0  CLIENT_READY, RUNNER_STRICT_ELIGIBLE or RUNNER_DEV_ONLY
  1  RUNNER_INELIGIBLE (blocking client check failed)
  6  unexpected internal failure
`,
	"config": `workflo config - inspect and validate the project configuration

Usage:
  workflo config validate [--path DIR] [--json]
  workflo config show [--path DIR] [--json]

Flags:
  --path DIR    Project root (default: .)
  --json        Machine-readable output on stdout

Behavior:
  validate decodes .workflo/config.yaml strictly: unknown fields are rejected
  so a misspelled security.mode cannot silently change the isolation profile.
  show prints the effective schema-v1 configuration.

Exit codes:
  0  valid
  5  missing, invalid or unsupported configuration
`,
	"auth": `workflo auth - authenticate this device and manage stored credentials

Usage:
  workflo auth login [--api-url URL] [--no-browser] [--json]
  workflo auth refresh [--api-url URL] [--json]
  workflo auth status [--json]
  workflo auth logout [--api-url URL] [--json]

Flags:
  --api-url URL   Control-plane base URL (default: WORKFLO_API_URL, then the
                  origin recorded at login)
  --no-browser    Print the verification URL instead of opening a browser
  --json          Machine-readable output on stdout

Behavior:
  login uses the control plane's RFC 8628 device flow (POST /v1/auth/device/code
  and /v1/auth/device/token). It never collects a password: you approve the
  device in a browser, and the CLI stores the resulting tokens.

  refresh rotates the stored access and refresh token pair. Rotation is
  serialized, because the server revokes the previous pair on use.

  status reports the backend, subject, scopes and expiry. logout revokes the
  refresh token server-side and then removes local credentials; if the control
  plane is unreachable it still removes local credentials and reports that
  revocation did not happen.

  No command prints a token, and the store is never inside the project. The
  file backend is a disclosed fallback: values are protected by 0600
  filesystem permissions, not by an OS vault.

Exit codes:
  0  success
  5  not logged in, denied/expired authorization, or an unusable store
  6  the control plane could not be reached, or revocation failed
  130  interrupted
`,
	"version": `workflo version - print build metadata

Usage:
  workflo version [--json]

Prints the CLI version, source commit, build date, Go toolchain, platform and
the protocol versions the binary speaks.
`,
	"run": `workflo run - submit an exact-SHA run to the control plane

Usage:
  workflo run --organization ORG --project PROJECT --repo OWNER/REPO --ref FULL_SHA [flags]
  workflo run status RUN_ID --organization ORG --project PROJECT [flags]

The command admits metadata only. A queued/accepted run is not reported as executed.
Flags: --profile python-pytest@VERSION, --policy ID, --policy-digest DIGEST,
--runner-pool POOL, --idempotency-key KEY, --api-url URL, --json
`,
	"status":     planned("status", "follow run and attempt lifecycle", "DS-03"),
	"logs":       planned("logs", "stream bounded sanitized logs", "DS-03"),
	"verify":     planned("verify", "verify a receipt and evidence bundle offline", "DS-06"),
	"runner":     planned("runner", "enroll, inspect, drain and revoke a customer runner", "DS-05"),
	"completion": planned("completion", "generate shell completion", "DS-03"),
}

// planned describes a command that the M1 design requires but this build does
// not implement. Help must not imply the command works.
func planned(command, purpose, task string) string {
	return "workflo " + command + " - " + purpose + "\n\n" +
		"Status: not implemented in this build (planned: " + task + ").\n" +
		"Run `workflo --help` for the commands this binary supports.\n"
}
