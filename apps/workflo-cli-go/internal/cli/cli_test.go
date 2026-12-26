package cli

import (
	"bytes"
	"encoding/json"
	"errors"
	"strings"
	"testing"
)

func invoke(args ...string) (int, string, string) {
	var out, err bytes.Buffer
	code := Run(args, &out, &err)
	return code, out.String(), err.String()
}

func TestHelpAndVersion(t *testing.T) {
	for _, args := range [][]string{nil, {"--help"}, {"help"}} {
		code, out, _ := invoke(args...)
		if code != 0 || !strings.Contains(out, "doctor") || !strings.Contains(out, "development") || !strings.Contains(out, "worker up") || !strings.Contains(out, "receipt inspect") {
			t.Fatalf("args %v: code=%d output=%q", args, code, out)
		}
	}
	code, out, _ := invoke("--version")
	if code != 0 || !strings.Contains(out, "0.0.0-dev") {
		t.Fatalf("code=%d output=%q", code, out)
	}
}

func TestDoctorDoesNotClaimEligibility(t *testing.T) {
	code, out, errOut := invoke("doctor", "--json")
	if code != 0 || errOut != "" {
		t.Fatalf("code=%d stderr=%q", code, errOut)
	}
	var report struct {
		Client struct {
			Status string `json:"status"`
		} `json:"client"`
		Runner struct {
			Status string `json:"status"`
		} `json:"runner"`
	}
	if err := json.Unmarshal([]byte(out), &report); err != nil {
		t.Fatal(err)
	}
	if report.Client.Status != "NOT_ASSESSED" || report.Runner.Status != "NOT_ASSESSED" {
		t.Fatalf("must not claim readiness or eligibility without checks: %s", out)
	}
	code, out, _ = invoke("doctor")
	if code != 0 || !strings.Contains(out, "NOT_ASSESSED") {
		t.Fatalf("code=%d output=%q", code, out)
	}
}

func TestUnsupportedAndBadCommandsFailClosed(t *testing.T) {
	for _, args := range [][]string{{"run"}, {"verify"}, {"auth", "login"}, {"nonesuch"}, {"doctor", "--oops"}, {"--version", "extra"}} {
		code, out, err := invoke(args...)
		if code == 0 || out != "" || err == "" {
			t.Errorf("args=%v code=%d out=%q err=%q", args, code, out, err)
		}
	}
}

type brokenWriter struct{}

func (brokenWriter) Write([]byte) (int, error) { return 0, errors.New("write failed") }

func TestWriteFailuresAreNotReportedAsSuccess(t *testing.T) {
	for _, args := range [][]string{nil, {"--version"}, {"doctor"}, {"doctor", "--json"}} {
		var errOut bytes.Buffer
		if got := Run(args, brokenWriter{}, &errOut); got != 6 {
			t.Errorf("args %v: expected infrastructure error, got %d", args, got)
		}
	}
}

func TestArgumentsNotEchoedInErrors(t *testing.T) {
	const secretCanary = "fake-secret-canary-123"
	_, out, err := invoke("run", secretCanary)
	if strings.Contains(out+err, secretCanary) {
		t.Fatal("argument leaked")
	}
}
