// Package cli implements the deliberately limited native pilot client.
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
  doctor       Report readiness; optionally check control-plane health
  run          Preview a GitHub commit ID with --test --dry-run
  help         Show this help
  --version    Show development version and build platform

Run submission, authentication, runner and offline verification commands are
not implemented. Run supports an offline syntax preview only. Use the existing
Python CLI for its documented workflows.
This development client is not evidence of Firecracker/KVM isolation.
`

// Run handles only implemented commands. No repository code is executed.
// Network access occurs only for an explicit doctor control-plane check.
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
	if args[0] == "run" {
		return runPreview(args[1:], out, errOut)
	}
	if args[0] == "doctor" {
		return doctor(args[1:], out, errOut)
	}

	fmt.Fprintln(errOut, "error: unsupported command or arguments; see workflo --help")
	return ConfigurationError
}
