package cli

import (
	"strings"
	"testing"
)

func invoke(args ...string) (int, string, string) {
	var stdout, stderr strings.Builder
	code := Run(args, &stdout, &stderr)
	return code, stdout.String(), stderr.String()
}

// The package-level Run function remains as a compatibility wrapper, but
// production uses New(...).Run(...) to inject process dependencies.
func TestCompatibilityRunnerUsesCurrentCommandTree(t *testing.T) {
	code, out, stderr := invoke("--help")
	if code != 0 || stderr != "" {
		t.Fatalf("help: code=%d stderr=%q", code, stderr)
	}
	for _, want := range []string{"doctor", "auth", "run"} {
		if !strings.Contains(out, want) {
			t.Fatalf("help missing %q: %s", want, out)
		}
	}

	code, out, stderr = invoke("--version")
	if code != 0 || stderr != "" || !strings.Contains(out, "workflo") {
		t.Fatalf("version: code=%d stdout=%q stderr=%q", code, out, stderr)
	}
}

func TestCompatibilityRunnerRejectsInvalidRunBeforeNetworkAccess(t *testing.T) {
	code, out, stderr := invoke("run")
	if code == 0 || out != "" || stderr == "" {
		t.Fatalf("invalid run: code=%d stdout=%q stderr=%q", code, out, stderr)
	}
}

func TestCompatibilityRunnerRejectsUnknownCommand(t *testing.T) {
	code, out, stderr := invoke("not-a-command")
	if code == 0 || out != "" || stderr == "" {
		t.Fatalf("unknown command: code=%d stdout=%q stderr=%q", code, out, stderr)
	}
}
