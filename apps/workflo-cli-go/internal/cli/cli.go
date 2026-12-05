// Package cli implements the limited native pilot client.
package cli

import (
	"fmt"
	"io"
	"runtime"
)

const Version = "0.0.0-dev"

// ConfigurationError matches the existing Python CLI's usage/configuration code.
const ConfigurationError = 5

const help = `workflo — native pilot client (development preview)

Usage: workflo <command>

Commands:
  auth         Authenticate with the control plane (login, status, logout)
  doctor       Report readiness; optionally check control-plane health
  run          Submit a pinned GitHub commit or preview it with --dry-run
  status       Read a run by ID
  evidence     Read recorded evidence metadata by run ID
  receipt      Download a published receipt by run ID
  verify       Check a receipt signature with a pinned Ed25519 public key
  help         Show this help
  --version    Show development version and build platform

Live commands use the control plane saved by device login.
Authentication refresh credentials are stored only in the native OS vault.
This development client is not evidence of Firecracker/KVM isolation.
`

// Run handles only implemented commands. No repository code is executed.
// Arguments are never echoed in diagnostics.
func Run(args []string, out, errOut io.Writer) int {
	if len(args) == 0 || len(args) == 1 && (args[0] == "--help" || args[0] == "-h" || args[0] == "help") {
		if _, err := fmt.Fprint(out, help); err != nil {
			fmt.Fprintln(errOut, "error: could not write help")
			return 6
		}
		return 0
	}
	if len(args) == 1 && args[0] == "--version" {
		if _, err := fmt.Fprintf(out, "workflo %s (%s/%s)\n", Version, runtime.GOOS, runtime.GOARCH); err != nil {
			fmt.Fprintln(errOut, "error: could not write version")
			return 6
		}
		return 0
	}
	switch args[0] {
	case "auth":
		return runAuth(args[1:], out, errOut)
	case "run":
		return runCommand(args[1:], out, errOut)
	case "status", "evidence", "receipt":
		return readRunCommand(args[0], args[1:], out, errOut)
	case "verify":
		return verifyCommand(args[1:], out, errOut)
	case "doctor":
		return doctor(args[1:], out, errOut)
	default:
		fmt.Fprintln(errOut, "error: unsupported command or arguments; see workflo --help")
		return ConfigurationError
	}
}
