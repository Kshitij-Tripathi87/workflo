package cli

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
)

func TestDoctorChecksOnlyExplicitControlPlane(t *testing.T) {
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprint(w, `{"status":"ok","service":"control-plane"}`)
	}))
	defer s.Close()
	code, out, stderr := invoke("doctor", "--control-plane", s.URL, "--allow-insecure-loopback", "--json")
	if code != 0 || stderr != "" {
		t.Fatalf("code=%d stderr=%q", code, stderr)
	}
	var report struct {
		Client       assessment `json:"client"`
		Runner       assessment `json:"runner"`
		ControlPlane assessment `json:"control_plane"`
	}
	if err := json.Unmarshal([]byte(out), &report); err != nil {
		t.Fatal(err)
	}
	if report.Client.Status != "NOT_ASSESSED" || report.Runner.Status != "NOT_ASSESSED" || report.ControlPlane.Status != "AVAILABLE" {
		t.Fatalf("report=%+v", report)
	}
}

func TestDoctorUnavailableAndBadOptions(t *testing.T) {
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Error(w, "fake-server-secret", http.StatusServiceUnavailable)
	}))
	defer s.Close()
	code, out, stderr := invoke("doctor", "--json", "--control-plane", s.URL, "--allow-insecure-loopback")
	if code != 6 || !strings.Contains(out, "UNAVAILABLE") || strings.Contains(out+stderr, "fake-server-secret") {
		t.Fatalf("code=%d out=%q err=%q", code, out, stderr)
	}
	cases := [][]string{
		{"doctor", "--control-plane", "http://127.0.0.1:1"},
		{"doctor", "--control-plane", "https://fake-secret@example.com"},
		{"doctor", "--allow-insecure-loopback"},
		{"doctor", "--control-plane"},
		{"doctor", "--json", "--json"},
		{"doctor", "--control-plane", "https://example.com", "--control-plane", "https://example.com"},
	}
	for _, args := range cases {
		code, out, stderr = invoke(args...)
		if code != ConfigurationError || out != "" || stderr == "" || strings.Contains(stderr, "fake-secret") {
			t.Errorf("args=%v code=%d out=%q stderr=%q", args, code, out, stderr)
		}
	}
}

func TestDoctorHelp(t *testing.T) {
	code, out, stderr := invoke("doctor", "--help")
	if code != 0 || stderr != "" || !strings.Contains(out, "--control-plane") || !strings.Contains(out, "not verify") {
		t.Fatalf("code=%d out=%q stderr=%q", code, out, stderr)
	}
	if code = Run([]string{"doctor", "--help"}, brokenWriter{}, &strings.Builder{}); code != 6 {
		t.Fatalf("write error exit %d", code)
	}
}

func TestInvalidOptionsNeverContactServer(t *testing.T) {
	var count atomic.Int32
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { count.Add(1) }))
	defer s.Close()
	code, out, _ := invoke("doctor", "--control-plane", s.URL, "--allow-insecure-loopback", "--unknown")
	if code != ConfigurationError || out != "" || count.Load() != 0 {
		t.Fatalf("invalid args reached server: code=%d requests=%d", code, count.Load())
	}
}
