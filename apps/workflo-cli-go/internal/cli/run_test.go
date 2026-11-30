package cli

import "testing"

func TestValidFullCommitSHA(t *testing.T) {
	valid := "0123456789abcdef0123456789abcdef01234567"
	if !validFullCommitSHA(valid) {
		t.Fatalf("expected valid SHA to pass: %q", valid)
	}
}

func TestValidFullCommitSHARejectsMalformedValues(t *testing.T) {
	cases := []struct {
		name string
		sha  string
	}{
		{name: "too short", sha: "0123456789abcdef0123456789abcdef0123456"},
		{name: "too long", sha: "0123456789abcdef0123456789abcdef012345678"},
		{name: "uppercase", sha: "0123456789ABCDEF0123456789ABCDEF01234567"},
		{name: "non hexadecimal", sha: "g123456789abcdef0123456789abcdef01234567"},
		{name: "whitespace", sha: " 123456789abcdef0123456789abcdef01234567"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if validFullCommitSHA(tc.sha) {
				t.Fatalf("malformed SHA unexpectedly accepted: %q", tc.sha)
			}
		})
	}
}
