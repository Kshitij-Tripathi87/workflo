// Package exitcode defines Workflo's stable public CLI exit codes.
//
// The numeric mapping is inherited verbatim from the Python CLI
// (apps/workflo-cli/src/workflo_cli/exit_codes.py, itself documented in
// run_contract.md §6) so scripts and CI jobs that branch on Workflo exit
// codes keep working across the Go migration. Do not renumber: a change is a
// breaking CLI release and needs owner approval.
package exitcode

import "fmt"

// Code is a process exit status. It is a public developer contract.
type Code int

const (
	// Verified: teardown verified, no failing checks, no findings.
	Verified Code = 0
	// VerifiedWithFindings: a signed receipt exists, but checks failed or
	// findings were reported. The run happened; the receipt carries the truth.
	VerifiedWithFindings Code = 1
	// PolicyBlocked: a policy denied something material.
	PolicyBlocked Code = 2
	// ExecutionFailed: the sandbox did not run such that a receipt can prove it.
	ExecutionFailed Code = 3
	// VerificationFailed: the receipt's claims did not verify.
	VerificationFailed Code = 4
	// ConfigurationError: bad configuration, bad flags, or unusable credentials.
	ConfigurationError Code = 5
	// InfrastructureError: the host cannot satisfy the run contract.
	InfrastructureError Code = 6
	// Canceled reports a user cancellation. It is additive, does not collide
	// with 0-6, and is never used to claim a verified outcome.
	// Open contract item OPEN-1 in docs/agent-workspace/DS-01-CLI-CONTRACT-FREEZE.md.
	Canceled Code = 130
)

var names = map[Code]string{
	Verified:             "VERIFIED",
	VerifiedWithFindings: "VERIFIED_WITH_FINDINGS",
	PolicyBlocked:        "POLICY_BLOCKED",
	ExecutionFailed:      "EXECUTION_FAILED",
	VerificationFailed:   "VERIFICATION_FAILED",
	ConfigurationError:   "CONFIGURATION_ERROR",
	InfrastructureError:  "INFRASTRUCTURE_ERROR",
	Canceled:             "CANCELED",
}

// String returns the canonical name, or UNKNOWN(code) for unregistered codes.
func (c Code) String() string {
	if name, ok := names[c]; ok {
		return name
	}
	return fmt.Sprintf("UNKNOWN(%d)", int(c))
}

// Known reports whether c is part of the registered contract.
func (c Code) Known() bool {
	_, ok := names[c]
	return ok
}

// FromName resolves a canonical name back to its code.
func FromName(name string) (Code, bool) {
	for code, n := range names {
		if n == name {
			return code, true
		}
	}
	return 0, false
}

// All returns every registered code in numeric order, for docs and tests.
func All() []Code {
	return []Code{
		Verified,
		VerifiedWithFindings,
		PolicyBlocked,
		ExecutionFailed,
		VerificationFailed,
		ConfigurationError,
		InfrastructureError,
		Canceled,
	}
}
