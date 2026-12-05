package cli

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"strings"

	"github.com/Kshitij-Tripathi87/workflo/apps/workflo-cli-go/internal/controlplane"
)

type assessment struct {
	Status string `json:"status"`
	Detail string `json:"detail"`
}

type doctorReport struct {
	Client       assessment  `json:"client"`
	Runner       assessment  `json:"runner"`
	ControlPlane *assessment `json:"control_plane,omitempty"`
}

// doctor checks only explicitly requested control-plane health. This is not an
// authentication, execution, runner eligibility, or isolation assessment.
func doctor(args []string, out, errOut io.Writer) int {
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") {
		_, err := fmt.Fprint(out, "Usage: workflo doctor [--json] [--control-plane <HTTPS origin>] [--allow-insecure-loopback]\n\nAn explicit origin checks /v1/health only. HTTP requires the loopback flag and a numeric loopback IP. This does not verify authentication, run capability, or sandbox isolation.\n")
		if err != nil {
			fmt.Fprintln(errOut, "error: could not write doctor help")
			return 6
		}
		return 0
	}
	seen := make(map[string]bool)
	var origin string
	for i := 0; i < len(args); i++ {
		flag := args[i]
		if seen[flag] {
			fmt.Fprintln(errOut, "error: invalid doctor options")
			return ConfigurationError
		}
		seen[flag] = true
		switch flag {
		case "--control-plane":
			if i+1 >= len(args) || strings.HasPrefix(args[i+1], "--") {
				fmt.Fprintln(errOut, "error: invalid doctor options")
				return ConfigurationError
			}
			i++
			origin = args[i]
		case "--json", "--allow-insecure-loopback":
		default:
			fmt.Fprintln(errOut, "error: invalid doctor options")
			return ConfigurationError
		}
	}
	if (seen["--control-plane"] && origin == "") || (seen["--allow-insecure-loopback"] && !seen["--control-plane"]) {
		fmt.Fprintln(errOut, "error: invalid doctor options")
		return ConfigurationError
	}
	report := doctorReport{
		Client: assessment{Status: "NOT_ASSESSED", Detail: "Configuration, credentials, and client readiness have not been checked."},
		Runner: assessment{Status: "NOT_ASSESSED", Detail: "Strict runner eligibility and Firecracker/KVM controls have not been checked."},
	}
	code := 0
	if origin != "" {
		err := controlplane.CheckHealth(context.Background(), origin, seen["--allow-insecure-loopback"])
		if err == controlplane.ErrInvalidOrigin {
			fmt.Fprintln(errOut, "error: invalid control-plane origin; use HTTPS or explicitly allowed loopback HTTP")
			return ConfigurationError
		}
		if err != nil {
			code = 6
			report.ControlPlane = &assessment{Status: "UNAVAILABLE", Detail: "The unauthenticated health check failed; no readiness or isolation was verified."}
		} else {
			report.ControlPlane = &assessment{Status: "AVAILABLE", Detail: "The unauthenticated /v1/health endpoint responded. Authentication and run capability were not checked."}
		}
	}
	var err error
	if seen["--json"] {
		err = json.NewEncoder(out).Encode(report)
	} else {
		_, err = fmt.Fprintf(out, "Client: %s — %s\nRunner: %s — %s\n", report.Client.Status, report.Client.Detail, report.Runner.Status, report.Runner.Detail)
		if err == nil && report.ControlPlane != nil {
			_, err = fmt.Fprintf(out, "Control plane: %s — %s\n", report.ControlPlane.Status, report.ControlPlane.Detail)
		}
	}
	if err != nil {
		fmt.Fprintln(errOut, "error: could not write doctor report")
		return 6
	}
	return code
}
