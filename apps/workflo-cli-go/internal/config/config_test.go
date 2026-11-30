package config

import (
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func writeFile(t *testing.T, dir, name, content string) string {
	t.Helper()
	path := filepath.Join(dir, name)
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(content), 0o644); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestLoadAppliesDefaultsForAbsentFields(t *testing.T) {
	dir := t.TempDir()
	path := writeFile(t, dir, "config.yaml", "version: 1\nproject:\n  name: demo\n")

	cfg, warnings, err := Load(path)
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	if len(warnings) != 0 {
		t.Fatalf("unexpected warnings: %v", warnings)
	}
	if cfg.Project.Name != "demo" {
		t.Fatalf("name = %q", cfg.Project.Name)
	}
	// Absent fields must keep the schema defaults, not zero values.
	if cfg.Project.TestCommand != "pytest" {
		t.Errorf("test_command = %q, want pytest", cfg.Project.TestCommand)
	}
	if cfg.Execution.TimeoutSeconds != 300 {
		t.Errorf("timeout = %d, want 300", cfg.Execution.TimeoutSeconds)
	}
	if cfg.Security.Mode != "compatible" || !cfg.Security.LandlockRequested {
		t.Errorf("security defaults lost: %+v", cfg.Security)
	}
	if cfg.Resources.MemoryMB != 4096 || cfg.Resources.PIDs != 256 {
		t.Errorf("resource defaults lost: %+v", cfg.Resources)
	}
	if cfg.Outputs.RunsDir != ".workflo/runs" {
		t.Errorf("runs_dir = %q", cfg.Outputs.RunsDir)
	}
}

func TestLoadRejectsUnknownFields(t *testing.T) {
	dir := t.TempDir()
	// A typo in security.mode must not be silently ignored: that would leave
	// the isolation profile at its default while the user believes otherwise.
	path := writeFile(t, dir, "config.yaml", "version: 1\nsecurity:\n  mod: hardened\n")

	_, _, err := Load(path)
	if err == nil {
		t.Fatal("expected unknown-field rejection")
	}
	if !strings.Contains(err.Error(), "mod") {
		t.Fatalf("error should name the offending field: %v", err)
	}
}

func TestLoadRejectsUnsupportedVersion(t *testing.T) {
	dir := t.TempDir()
	path := writeFile(t, dir, "config.yaml", "version: 2\nproject:\n  test_command: pytest\n")
	_, _, err := Load(path)
	if err == nil || !strings.Contains(err.Error(), "unsupported config schema version 2") {
		t.Fatalf("err = %v", err)
	}
}

func TestLoadWarnsWhenVersionMissing(t *testing.T) {
	dir := t.TempDir()
	path := writeFile(t, dir, "config.yaml", "project:\n  test_command: pytest\n")
	cfg, warnings, err := Load(path)
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	if cfg.Version != 1 {
		t.Fatalf("version = %d, want 1", cfg.Version)
	}
	if len(warnings) != 1 || !strings.Contains(warnings[0], "no schema version") {
		t.Fatalf("warnings = %v", warnings)
	}
}

func TestLoadEmptyFileUsesDefaults(t *testing.T) {
	dir := t.TempDir()
	path := writeFile(t, dir, "config.yaml", "")
	cfg, warnings, err := Load(path)
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	if cfg.Version != 1 || cfg.Project.TestCommand != "pytest" {
		t.Fatalf("defaults not applied: %+v", cfg.Project)
	}
	if len(warnings) != 1 {
		t.Fatalf("warnings = %v", warnings)
	}
}

func TestLoadMissingFileIsConfigurationError(t *testing.T) {
	_, _, err := Load(filepath.Join(t.TempDir(), "nope", "config.yaml"))
	if err == nil || !strings.Contains(err.Error(), "no Workflo config") {
		t.Fatalf("err = %v", err)
	}
}

func TestValidateRejectsBadValues(t *testing.T) {
	cases := map[string]func(*Config){
		"empty test command": func(c *Config) { c.Project.TestCommand = "  " },
		"port range":         func(c *Config) { c.Project.StartPort = 70000 },
		"zero timeout":       func(c *Config) { c.Execution.TimeoutSeconds = 0 },
		"negative memory":    func(c *Config) { c.Resources.MemoryMB = -1 },
		"bad security mode":  func(c *Config) { c.Security.Mode = "strict-ish" },
		"bad inference mode": func(c *Config) { c.Inference.Mode = "hosted" },
		"zero max steps":     func(c *Config) { c.Agent.MaxSteps = 0 },
		"newline in command": func(c *Config) { c.Project.TestCommand = "pytest\nrm -rf /" },
	}
	for name, mutate := range cases {
		cfg := Default()
		mutate(cfg)
		if err := cfg.Validate(); err == nil {
			t.Errorf("%s: expected validation error", name)
		}
	}
}

func TestMarshalOrderMatchesPythonSerializer(t *testing.T) {
	data, err := Marshal(Default())
	if err != nil {
		t.Fatal(err)
	}
	order := []string{"version:", "project:", "execution:", "resources:", "security:",
		"agent:", "inference:", "network:", "outputs:"}
	last := -1
	for _, key := range order {
		idx := bytes.Index(data, []byte(key))
		if idx < 0 {
			t.Fatalf("missing %q in:\n%s", key, data)
		}
		if idx < last {
			t.Fatalf("%q out of order in:\n%s", key, data)
		}
		last = idx
	}
	if !bytes.Contains(data, []byte("allowlist: []")) {
		t.Fatalf("empty allowlist must serialize as []:\n%s", data)
	}
	// Python's yaml.safe_dump indents nested keys with two spaces; matching it
	// keeps the shared config file stable across both CLIs.
	if !bytes.Contains(data, []byte("\n  test_command: pytest")) {
		t.Fatalf("nested keys must use two-space indentation:\n%s", data)
	}
	if !bytes.Contains(data, []byte("\n  cpu_cores: 2.0")) {
		t.Fatalf("cpu_cores must render as 2.0 to match Python's float repr:\n%s", data)
	}
}

func TestSaveLoadRoundTrip(t *testing.T) {
	dir := t.TempDir()
	path := Path(dir)
	cfg := Default()
	cfg.Project.Name = "demo"
	cfg.Security.Mode = "hardened"
	cfg.Inference.Model = ptr("gpt-x")

	if err := Save(path, cfg); err != nil {
		t.Fatalf("Save: %v", err)
	}
	first, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}

	loaded, warnings, err := Load(path)
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	if len(warnings) != 0 {
		t.Fatalf("warnings = %v", warnings)
	}
	if loaded.Security.Mode != "hardened" {
		t.Fatalf("security.mode = %q", loaded.Security.Mode)
	}
	if loaded.Inference.Model == nil || *loaded.Inference.Model != "gpt-x" {
		t.Fatalf("inference.model = %v", loaded.Inference.Model)
	}

	if err := Save(path, loaded); err != nil {
		t.Fatal(err)
	}
	second, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(first, second) {
		t.Fatalf("round trip changed the file:\nfirst:\n%s\nsecond:\n%s", first, second)
	}
}

func TestPathUsesExistingPythonLocation(t *testing.T) {
	if got := Path("/repo"); filepath.ToSlash(got) != "/repo/.workflo/config.yaml" {
		t.Fatalf("Path = %q", got)
	}
	if File != ".workflo/config.yaml" {
		t.Fatalf("File = %q; must match the Python PROJECT_CONFIG_FILE", File)
	}
}

func TestCPUCoresDecodesFromIntAndFloat(t *testing.T) {
	for _, rendered := range []string{"2", "2.0", "1.5"} {
		dir := t.TempDir()
		path := writeFile(t, dir, "config.yaml", "version: 1\nresources:\n  cpu_cores: "+rendered+"\n")
		cfg, _, err := Load(path)
		if err != nil {
			t.Fatalf("cpu_cores %s: %v", rendered, err)
		}
		if float64(cfg.Resources.CPUCores) <= 0 {
			t.Fatalf("cpu_cores %s decoded as %v", rendered, cfg.Resources.CPUCores)
		}
	}
}

func TestForDetectionSetsProjectName(t *testing.T) {
	cfg := ForDetection("/tmp/my-project", Detection{Language: "go", TestCommand: "go test ./..."})
	if cfg.Project.Name != "my-project" {
		t.Fatalf("name = %q", cfg.Project.Name)
	}
	if cfg.Project.TestCommand != "go test ./..." {
		t.Fatalf("test command = %q", cfg.Project.TestCommand)
	}
	if cfg.Security.Mode != "compatible" {
		t.Fatalf("detection must not change the security default: %q", cfg.Security.Mode)
	}
}

func ptr(s string) *string { return &s }
