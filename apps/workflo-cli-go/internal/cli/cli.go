// Package cli implements the deliberately limited native pilot client.
package cli

import (
	"encoding/json"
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
  doctor       Report which readiness checks have not yet been performed
  run          Preview a GitHub commit ID with --test --dry-run
  help         Show this help
  --version    Show development version and build platform

Run submission, authentication, runner and offline verification commands are
not implemented. Run supports an offline syntax preview only. Use the existing
Python CLI for its documented workflows.
This development client is not evidence of Firecracker/KVM isolation.
`

type assessment struct {
	Status string `json:"status"`
	Detail string `json:"detail"`
}

type doctorReport struct {
	Client assessment `json:"client"`
	Runner assessment `json:"runner"`
}

// Run handles only implemented commands. No repository code is executed and no
// network calls are made. Arguments are never echoed in diagnostics.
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
	if args[0] == "doctor" && (len(args) == 1 || len(args) == 2 && args[1] == "--json") {
		report := doctorReport{
			Client: assessment{Status: "NOT_ASSESSED", Detail: "Configuration, credentials, and control-plane connectivity have not been checked."},
			Runner: assessment{Status: "NOT_ASSESSED", Detail: "Strict runner eligibility and Firecracker/KVM controls have not been checked."},
		}
		if len(args) == 2 {
			if err := json.NewEncoder(out).Encode(report); err != nil {
				fmt.Fprintln(errOut, "error: could not write doctor report")
				return 6
			}
		} else {
			if _, err := fmt.Fprintf(out, "Client: %s — %s\nRunner: %s — %s\n", report.Client.Status, report.Client.Detail, report.Runner.Status, report.Runner.Detail); err != nil {
				fmt.Fprintln(errOut, "error: could not write doctor report")
				return 6
			}
		}
		return 0
	}
	fmt.Fprintln(errOut, "error: unsupported command or arguments; see workflo --help")
	return ConfigurationError
}
