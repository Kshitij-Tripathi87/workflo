package cli

import (
	"bytes"
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/config"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/credstore"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/exitcode"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/version"
)

type harness struct {
	t      *testing.T
	stdout bytes.Buffer
	stderr bytes.Buffer
	home   string
	app    *App
	clock  *fakeClock
	opened []string
}

func newHarness(t *testing.T) *harness {
	t.Helper()
	home := t.TempDir()
	h := &harness{t: t, home: home, clock: newFakeClock()}
	h.app = New(Env{
		Stdout: &h.stdout,
		Stderr: &h.stderr,
		Getenv: func(key string) string {
			if key == "WORKFLO_HOME" {
				return home
			}
			return ""
		},
		Getwd: func() (string, error) { return home, nil },
		Version: version.Info{
			Version: "test", Commit: "abc123", OS: "linux", Arch: "amd64",
			RunnerProtocol: version.RunnerProtocol, CLIAPI: version.CLIAPI,
			ConfigSchema: version.ConfigSchema,
		},
		Now:   h.clock.Now,
		Sleep: h.clock.Sleep,
		OpenBrowser: func(url string) error {
			h.opened = append(h.opened, url)
			return nil
		},
	})
	return h
}

func (h *harness) run(args ...string) int {
	h.t.Helper()
	h.stdout.Reset()
	h.stderr.Reset()
	return h.app.Run(context.Background(), args)
}

func (h *harness) store() credstore.Store {
	h.t.Helper()
	store, err := h.app.openStore()
	if err != nil {
		h.t.Fatalf("openStore: %v", err)
	}
	return store
}

func (h *harness) seed(values map[string]string) {
	h.t.Helper()
	if err := h.store().SetAll(context.Background(), values); err != nil {
		h.t.Fatalf("seed: %v", err)
	}
}

func (h *harness) credential(key string) string {
	h.t.Helper()
	value, err := h.store().Get(context.Background(), key)
	if err != nil {
		h.t.Fatalf("read %s: %v", key, err)
	}
	return value
}

func (h *harness) output() string {
	h.t.Helper()
	return h.stdout.String() + h.stderr.String()
}

func TestNewDefaultsToProcessEnvironment(t *testing.T) {
	app := New(Env{})
	if app.env.getenv("PATH") == "" {
		t.Fatal("New(Env{}) must read the real process environment")
	}
}

func TestHelpListsImplementedAndPlannedCommands(t *testing.T) {
	h := newHarness(t)
	if code := h.run(); code != 0 {
		t.Fatalf("exit = %d", code)
	}
	out := h.stdout.String()
	for _, want := range []string{"Usage:", "doctor", "init", "Not implemented in this build", "verify"} {
		if !strings.Contains(out, want) {
			t.Errorf("help missing %q", want)
		}
	}
}

func TestVersionCommand(t *testing.T) {
	h := newHarness(t)
	if code := h.run("version"); code != 0 {
		t.Fatalf("exit = %d, stderr=%s", code, h.stderr.String())
	}
	if !strings.Contains(h.stdout.String(), "workflo test") {
		t.Fatalf("stdout = %q", h.stdout.String())
	}
}

func TestVersionJSON(t *testing.T) {
	h := newHarness(t)
	if code := h.run("version", "--json"); code != 0 {
		t.Fatalf("exit = %d", code)
	}
	var decoded map[string]any
	if err := json.Unmarshal(h.stdout.Bytes(), &decoded); err != nil {
		t.Fatalf("invalid JSON: %v\n%s", err, h.stdout.String())
	}
	if decoded["version"] != "test" {
		t.Fatalf("version = %v", decoded["version"])
	}
	if decoded["cli_api"] != version.CLIAPI {
		t.Fatalf("cli_api = %v", decoded["cli_api"])
	}
}

func TestUnknownCommandIsUsageError(t *testing.T) {
	h := newHarness(t)
	if code := h.run("frobnicate"); code != int(exitcode.ConfigurationError) {
		t.Fatalf("exit = %d, want 5", code)
	}
	if !strings.Contains(h.stderr.String(), "unknown command") {
		t.Fatalf("stderr = %q", h.stderr.String())
	}
	if h.stdout.Len() != 0 {
		t.Fatalf("errors must not print to stdout: %q", h.stdout.String())
	}
}

func TestUnexpectedArgumentIsRejected(t *testing.T) {
	h := newHarness(t)
	if code := h.run("version", "extra"); code != int(exitcode.ConfigurationError) {
		t.Fatalf("exit = %d, want 5", code)
	}
}

func TestPlannedCommandHelpIsHonest(t *testing.T) {
	h := newHarness(t)
	if code := h.run("help", "logs"); code != 0 {
		t.Fatalf("exit = %d", code)
	}
	if !strings.Contains(h.stdout.String(), "not implemented") {
		t.Fatalf("planned help must say it is not implemented: %q", h.stdout.String())
	}
}

func TestInitCreatesConfigAndRefusesOverwrite(t *testing.T) {
	h := newHarness(t)
	project := filepath.Join(h.home, "project")
	if err := os.MkdirAll(project, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(project, "go.mod"), []byte("module x\n"), 0o644); err != nil {
		t.Fatal(err)
	}

	if code := h.run("init", "--path", project); code != 0 {
		t.Fatalf("init exit = %d, stderr=%s", code, h.stderr.String())
	}
	cfgPath := config.Path(project)
	if _, err := os.Stat(cfgPath); err != nil {
		t.Fatalf("config not written: %v", err)
	}
	cfg, _, err := config.Load(cfgPath)
	if err != nil {
		t.Fatalf("written config is invalid: %v", err)
	}
	if cfg.Project.TestCommand != "go test ./..." {
		t.Fatalf("test command = %q", cfg.Project.TestCommand)
	}

	if code := h.run("init", "--path", project); code != int(exitcode.ConfigurationError) {
		t.Fatalf("second init exit = %d, want 5", code)
	}
	if !strings.Contains(h.stderr.String(), "--force") {
		t.Fatalf("refusal should mention --force: %q", h.stderr.String())
	}
	if code := h.run("init", "--path", project, "--force"); code != 0 {
		t.Fatalf("--force exit = %d", code)
	}
}

func TestInitDryRunWritesNothing(t *testing.T) {
	h := newHarness(t)
	project := filepath.Join(h.home, "dry")
	if err := os.MkdirAll(project, 0o755); err != nil {
		t.Fatal(err)
	}
	if code := h.run("init", "--path", project, "--dry-run"); code != 0 {
		t.Fatalf("exit = %d", code)
	}
	if _, err := os.Stat(config.Path(project)); !os.IsNotExist(err) {
		t.Fatalf("dry run wrote a file: %v", err)
	}
	if !strings.Contains(h.stdout.String(), "nothing written") {
		t.Fatalf("stdout = %q", h.stdout.String())
	}
}

func TestConfigValidateAndShow(t *testing.T) {
	h := newHarness(t)
	project := t.TempDir()
	if code := h.run("init", "--path", project); code != 0 {
		t.Fatalf("init exit = %d", code)
	}

	if code := h.run("config", "validate", "--path", project); code != 0 {
		t.Fatalf("validate exit = %d, stderr=%s", code, h.stderr.String())
	}
	if !strings.Contains(h.stdout.String(), "Config valid") {
		t.Fatalf("stdout = %q", h.stdout.String())
	}

	if code := h.run("config", "show", "--path", project, "--json"); code != 0 {
		t.Fatalf("show exit = %d", code)
	}
	var cfg config.Config
	if err := json.Unmarshal(h.stdout.Bytes(), &cfg); err != nil {
		t.Fatalf("show --json is not a config: %v", err)
	}
	if cfg.Version != 1 {
		t.Fatalf("version = %d", cfg.Version)
	}
}

func TestConfigMissingIsConfigurationError(t *testing.T) {
	h := newHarness(t)
	if code := h.run("config", "validate", "--path", t.TempDir()); code != int(exitcode.ConfigurationError) {
		t.Fatalf("exit = %d, want 5", code)
	}
}

func TestConfigRequiresSubcommand(t *testing.T) {
	h := newHarness(t)
	if code := h.run("config"); code != int(exitcode.ConfigurationError) {
		t.Fatalf("exit = %d, want 5", code)
	}
}

func TestAuthStatusWithoutCredentials(t *testing.T) {
	h := newHarness(t)
	if code := h.run("auth", "status", "--json"); code != 0 {
		t.Fatalf("exit = %d, stderr=%s", code, h.stderr.String())
	}
	var status authStatus
	if err := json.Unmarshal(h.stdout.Bytes(), &status); err != nil {
		t.Fatalf("invalid JSON: %v", err)
	}
	if status.Authenticated {
		t.Fatal("must not report authenticated without a token")
	}
	if status.Store.Backend != "file" || status.Store.Encrypted {
		t.Fatalf("store = %+v", status.Store)
	}
}

func TestAuthStatusNeverPrintsToken(t *testing.T) {
	h := newHarness(t)
	store, err := credstore.OpenFile(filepath.Join(h.home, "credentials.json"))
	if err != nil {
		t.Fatal(err)
	}
	ctx := context.Background()
	if err := store.Set(ctx, credstore.KeyAccessToken, "tok_live_SECRETVALUE"); err != nil {
		t.Fatal(err)
	}
	if err := store.Set(ctx, credstore.KeySubject, "dev@example.com"); err != nil {
		t.Fatal(err)
	}

	if code := h.run("auth", "status"); code != 0 {
		t.Fatalf("exit = %d", code)
	}
	out := h.stdout.String() + h.stderr.String()
	if strings.Contains(out, "tok_live_SECRETVALUE") {
		t.Fatalf("token leaked into output: %q", out)
	}
	if !strings.Contains(out, "dev@example.com") {
		t.Fatalf("subject missing: %q", out)
	}
}

func TestAuthLogoutIsIdempotent(t *testing.T) {
	h := newHarness(t)
	for i := 0; i < 2; i++ {
		if code := h.run("auth", "logout"); code != 0 {
			t.Fatalf("logout %d exit = %d", i, code)
		}
	}
}

func TestDoctorJSONShape(t *testing.T) {
	h := newHarness(t)
	code := h.run("doctor", "--json", "--path", t.TempDir())
	if code != 0 && code != int(exitcode.VerifiedWithFindings) {
		t.Fatalf("exit = %d, stderr=%s", code, h.stderr.String())
	}
	var report DoctorReport
	if err := json.Unmarshal(h.stdout.Bytes(), &report); err != nil {
		t.Fatalf("invalid JSON: %v\n%s", err, h.stdout.String())
	}
	switch report.Verdict {
	case VerdictClientReady, VerdictStrictEligible, VerdictDevOnly, VerdictRunnerIneligible:
	default:
		t.Fatalf("unexpected verdict %q", report.Verdict)
	}
	if len(report.Client) == 0 || len(report.Runner) == 0 {
		t.Fatalf("report must separate client and runner checks: %+v", report)
	}
	for _, c := range report.Client {
		if c.Name == "" || c.Status == "" {
			t.Fatalf("incomplete check: %+v", c)
		}
	}
}

func TestDoctorHumanOutputHasVerdict(t *testing.T) {
	h := newHarness(t)
	if code := h.run("doctor", "--path", t.TempDir()); code >= int(exitcode.InfrastructureError) {
		t.Fatalf("unexpected infrastructure failure: %d %s", code, h.stderr.String())
	}
	if !strings.Contains(h.stdout.String(), "STATUS:") {
		t.Fatalf("stdout = %q", h.stdout.String())
	}
}

func TestUnifiedPreviewMarksChanges(t *testing.T) {
	diff := unifiedPreview("a\nb\n", "a\nc\n", "old", "new")
	if !strings.Contains(diff, "- b") || !strings.Contains(diff, "+ c") {
		t.Fatalf("diff missing markers:\n%s", diff)
	}
	if !strings.Contains(diff, "  a") {
		t.Fatalf("unchanged line missing:\n%s", diff)
	}
}
