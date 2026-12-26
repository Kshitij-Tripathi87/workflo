package cli

import (
	"fmt"
	"io"
	"runtime"
)

const Version = "0.0.0-dev"
const ConfigurationError = 5

const help = `workflo — native pilot client (development preview)

Usage: workflo <command>

Commands:
  auth                 Authenticate with the control plane (login, status, logout)
  doctor               Report readiness; optionally check control-plane health
  run --dry-run ...    Preview a GitHub commit without submitting it
  run trigger ...      Admit a pinned commit against the project's current policy
  worker up            Start an already-enrolled graph worker in watch mode
  receipt inspect ...  Inspect a signed independent-probe receipt
  help                 Show this help
  --version            Show development version and build platform

The Go CLI can admit runs, start a pre-enrolled graph worker, and verify the
integrity of a signed PR43 probe receipt. It does not enroll hosts, provision
KVM guests, prove cross-host failover, or turn a receipt signature into a QA
verdict. Worker credentials must be provisioned securely by an operator.
Authentication refresh credentials are stored only in the native OS vault.
`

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
		if len(args) > 1 && args[1] == "trigger" {
			return runTrigger(args[2:], out, errOut)
		}
		return runPreview(args[1:], out, errOut)
	case "worker":
		return runWorker(args[1:], out, errOut)
	case "receipt":
		return runReceipt(args[1:], out, errOut)
	case "doctor":
		return doctor(args[1:], out, errOut)
	default:
		fmt.Fprintln(errOut, "error: unsupported command or arguments; see workflo --help")
		return ConfigurationError
	}
}
