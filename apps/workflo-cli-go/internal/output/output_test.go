package output

import (
	"bytes"
	"encoding/json"
	"errors"
	"strings"
	"testing"
)

func TestEmitProducesOneJSONDocument(t *testing.T) {
	var out, errOut bytes.Buffer
	p := New(&out, &errOut, true)
	if err := p.Emit(map[string]any{"run_id": "run_1", "findings": []any{}}); err != nil {
		t.Fatalf("Emit: %v", err)
	}
	var decoded map[string]any
	if err := json.Unmarshal(out.Bytes(), &decoded); err != nil {
		t.Fatalf("output is not valid JSON: %v\n%s", err, out.String())
	}
	if decoded["run_id"] != "run_1" {
		t.Fatalf("run_id = %v", decoded["run_id"])
	}
	if errOut.Len() != 0 {
		t.Fatalf("JSON went to stderr: %s", errOut.String())
	}
}

func TestRedactMasksCredentialShapes(t *testing.T) {
	cases := []string{
		"Authorization: Bearer abcdefghijklmnop",
		"pushed with ghp_0123456789abcdefghij",
		"key sk-0123456789abcdefghijkl",
		"aws AKIA0123456789ABCDEF",
		"failed api_key=supersecretvalue",
		"token=fff&other=1",
	}
	for _, c := range cases {
		got := Redact(c)
		if !strings.Contains(got, "[REDACTED]") {
			t.Errorf("Redact(%q) = %q, want a redaction marker", c, got)
		}
		for _, leaked := range []string{"abcdefghijklmnop", "0123456789abcdefghij", "supersecretvalue", "fff"} {
			if strings.Contains(got, leaked) && strings.Contains(c, leaked) {
				t.Errorf("Redact(%q) leaked %q", c, leaked)
			}
		}
	}
}

func TestRedactLeavesOrdinaryText(t *testing.T) {
	in := "run run_123 completed with 2 findings"
	if got := Redact(in); got != in {
		t.Fatalf("Redact changed plain text: %q", got)
	}
}

func TestFailureWritesRedactedToStderr(t *testing.T) {
	var out, errOut bytes.Buffer
	p := New(&out, &errOut, false)
	p.Failure(errors.New("login failed for token=hiddenvalue123"))
	if out.Len() != 0 {
		t.Fatalf("diagnostics must not go to stdout: %q", out.String())
	}
	if strings.Contains(errOut.String(), "hiddenvalue123") {
		t.Fatalf("secret leaked to stderr: %q", errOut.String())
	}
	if !strings.Contains(errOut.String(), "[REDACTED]") {
		t.Fatalf("no redaction marker: %q", errOut.String())
	}
}
