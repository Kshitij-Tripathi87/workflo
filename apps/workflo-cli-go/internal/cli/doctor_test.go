package cli

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestDoctorReturnsSeparateClientAndRunnerAssessment(t *testing.T) {
	h := newHarness(t)
	code := h.run("doctor", "--json", "--path", t.TempDir())
	if code != 0 && code != int(5) {
		t.Fatalf("doctor exit=%d stderr=%q", code, h.stderr.String())
	}
	var report DoctorReport
	if err := json.Unmarshal(h.stdout.Bytes(), &report); err != nil {
		t.Fatalf("invalid doctor JSON: %v\n%s", err, h.stdout.String())
	}
	if report.Platform == "" || len(report.Client) == 0 || len(report.Runner) == 0 {
		t.Fatalf("incomplete doctor report: %+v", report)
	}
	if report.Strict && report.Verdict != VerdictStrictEligible {
		t.Fatalf("strict=true with verdict %q", report.Verdict)
	}
}

func TestDoctorChecksControlPlaneOnlyWhenConfigured(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/v1/health" {
			http.NotFound(w, r)
			return
		}
		w.WriteHeader(http.StatusOK)
	}))
	defer server.Close()

	h := newHarness(t)
	baseGetenv := h.app.env.Getenv
	h.app.env.Getenv = func(key string) string {
		if key == "WORKFLO_API_URL" {
			return server.URL
		}
		return baseGetenv(key)
	}
	if code := h.run("doctor", "--json", "--path", t.TempDir()); code != 0 && code != 5 {
		t.Fatalf("doctor exit=%d stderr=%q", code, h.stderr.String())
	}
	var report DoctorReport
	if err := json.Unmarshal(h.stdout.Bytes(), &report); err != nil {
		t.Fatal(err)
	}
	found := false
	for _, check := range report.Client {
		if check.Name == "control plane" {
			found = true
			if check.Status != StatusOK {
				t.Fatalf("control plane status=%q detail=%q", check.Status, check.Detail)
			}
		}
	}
	if !found {
		t.Fatalf("control plane check missing: %+v", report.Client)
	}
}

func TestDoctorInvalidConfigDoesNotEchoSecrets(t *testing.T) {
	h := newHarness(t)
	project := t.TempDir()
	if code := h.run("init", "--path", project); code != 0 {
		t.Fatalf("init exit=%d stderr=%q", code, h.stderr.String())
	}
	if code := h.run("doctor", "--path", project); code != 0 && code != 5 {
		t.Fatalf("doctor exit=%d stderr=%q", code, h.stderr.String())
	}
	out := h.stdout.String() + h.stderr.String()
	if strings.Contains(out, "access_token=") || strings.Contains(out, "refresh_token=") {
		t.Fatalf("doctor output exposed credential-like values: %q", out)
	}
}
