package exitcode

import "testing"

func TestNumericContractIsStable(t *testing.T) {
	// These numbers are public API (run_contract.md §6). Changing one is a
	// breaking CLI release, so the test pins them.
	cases := []struct {
		code Code
		want int
		name string
	}{
		{Verified, 0, "VERIFIED"},
		{VerifiedWithFindings, 1, "VERIFIED_WITH_FINDINGS"},
		{PolicyBlocked, 2, "POLICY_BLOCKED"},
		{ExecutionFailed, 3, "EXECUTION_FAILED"},
		{VerificationFailed, 4, "VERIFICATION_FAILED"},
		{ConfigurationError, 5, "CONFIGURATION_ERROR"},
		{InfrastructureError, 6, "INFRASTRUCTURE_ERROR"},
	}
	for _, c := range cases {
		if int(c.code) != c.want {
			t.Errorf("%s = %d, want %d", c.name, int(c.code), c.want)
		}
		if got := c.code.String(); got != c.name {
			t.Errorf("Code(%d).String() = %q, want %q", int(c.code), got, c.name)
		}
		back, ok := FromName(c.name)
		if !ok || back != c.code {
			t.Errorf("FromName(%q) = %v, %v", c.name, back, ok)
		}
	}
}

func TestCanceledDoesNotCollide(t *testing.T) {
	if Canceled == Verified {
		t.Fatal("Canceled must not equal Verified")
	}
	for _, c := range []Code{Verified, VerifiedWithFindings, PolicyBlocked, ExecutionFailed,
		VerificationFailed, ConfigurationError, InfrastructureError} {
		if Canceled == c {
			t.Fatalf("Canceled collides with %s", c)
		}
	}
}

func TestUnknownCode(t *testing.T) {
	if got := Code(99).String(); got != "UNKNOWN(99)" {
		t.Fatalf("Code(99).String() = %q", got)
	}
	if Code(99).Known() {
		t.Fatal("Code(99) must not be known")
	}
	if _, ok := FromName("NOPE"); ok {
		t.Fatal("FromName must reject unknown names")
	}
}

func TestAllIsComplete(t *testing.T) {
	seen := map[Code]bool{}
	for _, c := range All() {
		if seen[c] {
			t.Fatalf("duplicate code %s in All()", c)
		}
		seen[c] = true
		if !c.Known() {
			t.Errorf("All() returned unknown code %d", int(c))
		}
	}
	if len(seen) != 8 {
		t.Fatalf("All() has %d codes, want 8", len(seen))
	}
}
