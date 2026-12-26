package cli

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func workerTestEnv(t *testing.T) map[string]string {
	t.Helper()
	p := filepath.Join(t.TempDir(), "runner.key")
	if err := os.WriteFile(p, []byte(strings.Repeat("a", 64)+"\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if runtime.GOOS != "windows" {
		_ = os.Chmod(p, 0600)
	}
	return map[string]string{
		"WORKFLO_CONTROL_ORIGIN":              "https://control.example",
		"WORKFLO_ORG_ID":                      "11111111-1111-4111-8111-111111111111",
		"WORKFLO_PROJECT_ID":                  "22222222-2222-4222-8222-222222222222",
		"WORKFLO_RUNNER_ID":                   "33333333-3333-4333-8333-333333333333",
		"WORKFLO_POLICY_DIGEST":               "sha256:" + strings.Repeat("b", 64),
		"WORKFLO_RUNNER_KEY_FILE":             p,
		"WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON": `{"assign-v1":"` + strings.Repeat("c", 64) + `"}`,
	}
}
func envEntries(v map[string]string) []string {
	out := []string{}
	for k, x := range v {
		out = append(out, k+"="+x)
	}
	return out
}
func TestWorkerConfigurationAcceptsPinnedRunner(t *testing.T) {
	if err := validateGraphWorkerEnvironment(envEntries(workerTestEnv(t))); err != nil {
		t.Fatal(err)
	}
}
func TestWorkerConfigurationRejectsUnsafeValues(t *testing.T) {
	base := workerTestEnv(t)
	cases := []struct {
		name   string
		mutate func(map[string]string)
	}{
		{"missing key", func(v map[string]string) { delete(v, "WORKFLO_RUNNER_KEY_FILE") }},
		{"remote http", func(v map[string]string) { v["WORKFLO_CONTROL_ORIGIN"] = "http://control.example" }},
		{"non-loopback http", func(v map[string]string) { v["WORKFLO_CONTROL_ORIGIN"] = "http://192.0.2.1" }},
		{"bad project", func(v map[string]string) { v["WORKFLO_PROJECT_ID"] = "bad" }},
		{"bad policy", func(v map[string]string) { v["WORKFLO_POLICY_DIGEST"] = "sha256:bad" }},
		{"empty keyring", func(v map[string]string) { v["WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON"] = "{}" }},
		{"duplicate key IDs", func(v map[string]string) {
			v["WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON"] = `{"same":"` + strings.Repeat("c", 64) + `","same":"` + strings.Repeat("d", 64) + `"}`
		}},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			v := map[string]string{}
			for k, x := range base {
				v[k] = x
			}
			tc.mutate(v)
			if validateGraphWorkerEnvironment(envEntries(v)) == nil {
				t.Fatal("unsafe config accepted")
			}
		})
	}
}
func TestWorkerRejectsGroupReadableKey(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("POSIX permissions not available")
	}
	v := workerTestEnv(t)
	_ = os.Chmod(v["WORKFLO_RUNNER_KEY_FILE"], 0640)
	if validateGraphWorkerEnvironment(envEntries(v)) == nil {
		t.Fatal("group-readable key accepted")
	}
}
func TestWorkerUpHelp(t *testing.T) {
	code, out, err := invoke("worker", "up", "--help")
	if code != 0 || err != "" || !strings.Contains(out, "pre-enrolled graph worker") {
		t.Fatalf("code=%d out=%q err=%q", code, out, err)
	}
}
