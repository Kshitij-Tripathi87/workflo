package apperr

import (
	"context"
	"errors"
	"fmt"
	"testing"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/exitcode"
)

func TestExitCodeMapping(t *testing.T) {
	cases := []struct {
		name string
		err  error
		want exitcode.Code
	}{
		{"nil", nil, exitcode.Verified},
		{"usage", Usagef("bad flag"), exitcode.ConfigurationError},
		{"config", Configf("bad config"), exitcode.ConfigurationError},
		{"authn", Authn("no token"), exitcode.ConfigurationError},
		{"policy", Policyf("denied"), exitcode.PolicyBlocked},
		{"infra", Infraf("no kvm"), exitcode.InfrastructureError},
		{"execution", Executionf("no receipt"), exitcode.ExecutionFailed},
		{"trust", Trustf("bad signature"), exitcode.VerificationFailed},
		{"qa", QAf("3 failures"), exitcode.VerifiedWithFindings},
		{"canceled", Canceledf("interrupted"), exitcode.Canceled},
		{"context canceled", context.Canceled, exitcode.Canceled},
		{"deadline", context.DeadlineExceeded, exitcode.InfrastructureError},
		{"unclassified", errors.New("boom"), exitcode.InfrastructureError},
	}
	for _, c := range cases {
		if got := ExitCode(c.err); got != c.want {
			t.Errorf("%s: ExitCode = %d, want %d", c.name, int(got), int(c.want))
		}
	}
}

func TestWrappedErrorKeepsClassification(t *testing.T) {
	base := Policyf("policy %s denied", "strict-egress")
	wrapped := fmt.Errorf("submit run: %w", base)
	if got := ExitCode(wrapped); got != exitcode.PolicyBlocked {
		t.Fatalf("wrapped ExitCode = %d, want POLICY_BLOCKED", int(got))
	}
	var classified *Error
	if !errors.As(wrapped, &classified) {
		t.Fatal("wrapped error must classify")
	}
	if classified.Kind != KindPolicy {
		t.Fatalf("kind = %s, want POLICY", classified.Kind)
	}
	if errors.Unwrap(wrapped) != base {
		t.Fatal("wrap chain broken")
	}
}

func TestWrapPreservesCause(t *testing.T) {
	cause := errors.New("connection refused")
	err := Wrap(cause, KindInfrastructure, exitcode.InfrastructureError, "cannot reach control plane")
	if !errors.Is(err, cause) {
		t.Fatal("Wrap must preserve the cause for errors.Is")
	}
	if got := ExitCode(err); got != exitcode.InfrastructureError {
		t.Fatalf("ExitCode = %d", int(got))
	}
}

func TestHintRendering(t *testing.T) {
	err := Configf("no config").WithHint("run workflo init")
	want := "CONFIGURATION: no config (run workflo init)"
	if got := err.Error(); got != want {
		t.Fatalf("Error() = %q, want %q", got, want)
	}
	// WithHint must not mutate the original.
	plain := Configf("x")
	_ = plain.WithHint("y")
	if plain.Hint != "" {
		t.Fatal("WithHint mutated the receiver")
	}
}
