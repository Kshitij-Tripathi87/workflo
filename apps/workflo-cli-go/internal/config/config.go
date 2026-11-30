// Package config reads and writes the versioned Workflo project config.
//
// The path and schema are inherited from the Python CLI so both
// implementations can read the same file during the migration:
//
//	packages/workflo-utils/src/workflo_utils/project_config.py
//	PROJECT_CONFIG_FILE = ".workflo/config.yaml", schema version 1
//
// CLI-PRODUCT-SPEC §5 forbids introducing a second config path before the
// existing behavior is reconciled, so this package deliberately does not
// invent .workflo/workflo.yaml.
//
// Loading a config never executes anything: decoding is pure YAML, and
// validation only checks types and ranges.
package config

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"

	"gopkg.in/yaml.v3"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/apperr"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/version"
)

// Locations relative to a project root.
const (
	Dir        = ".workflo"
	File       = Dir + "/config.yaml"
	PolicyFile = Dir + "/policies.yaml"
)

// Project describes the repository under test.
type Project struct {
	Name         string `yaml:"name"`
	TestCommand  string `yaml:"test_command"`
	StartCommand string `yaml:"start_command"`
	StartPort    int    `yaml:"start_port"`
	Workspace    string `yaml:"workspace"`
}

// Execution bounds wall-clock time for a run.
type Execution struct {
	TimeoutSeconds int `yaml:"timeout_seconds"`
}

// Resources are the run's resource ceilings. They can narrow, never widen,
// the organization policy maximums.
type Resources struct {
	MemoryMB int      `yaml:"memory_mb"`
	CPUCores CPUCores `yaml:"cpu_cores"`
	PIDs     int      `yaml:"pids"`
}

// CPUCores is a float that always renders with a decimal point.
//
// Python's yaml.safe_dump writes the default as "2.0"; plain float64 would
// render as "2", so alternating writers would churn the shared file. Both
// parsers accept either form; this keeps the bytes identical.
type CPUCores float64

// MarshalYAML implements yaml.Marshaler.
func (c CPUCores) MarshalYAML() (any, error) {
	value := float64(c)
	rendered := strconv.FormatFloat(value, 'f', -1, 64)
	if !strings.ContainsAny(rendered, ".eE") {
		rendered += ".0"
	}
	return &yaml.Node{Kind: yaml.ScalarNode, Tag: "!!float", Value: rendered}, nil
}

// Security selects the isolation profile. "hardened" is the strict profile;
// it is never silently downgraded to "compatible".
type Security struct {
	Mode              string `yaml:"mode"`
	LandlockRequested bool   `yaml:"landlock_requested"`
}

// Agent bounds the in-sandbox agent loop.
type Agent struct {
	Enabled  bool `yaml:"enabled"`
	MaxSteps int  `yaml:"max_steps"`
}

// Inference references an environment variable by name. A raw API key must
// never be stored in this file.
type Inference struct {
	Mode      string  `yaml:"mode"`
	Model     *string `yaml:"model"`
	APIKeyEnv *string `yaml:"api_key_env"`
}

// Network is the preparation-stage egress allowlist.
type Network struct {
	Allowlist []string `yaml:"allowlist"`
}

// Outputs locate run state and receipts.
type Outputs struct {
	ReceiptsDir string `yaml:"receipts_dir"`
	RunsDir     string `yaml:"runs_dir"`
}

// Config is the schema-v1 project configuration. Field order matches the
// Python serializer so a round trip does not churn the file.
type Config struct {
	Version   int       `yaml:"version"`
	Project   Project   `yaml:"project"`
	Execution Execution `yaml:"execution"`
	Resources Resources `yaml:"resources"`
	Security  Security  `yaml:"security"`
	Agent     Agent     `yaml:"agent"`
	Inference Inference `yaml:"inference"`
	Network   Network   `yaml:"network"`
	Outputs   Outputs   `yaml:"outputs"`
}

// Default returns the same defaults as the Python ProjectConfig dataclass.
func Default() *Config {
	return &Config{
		Version: version.ConfigSchema,
		Project: Project{
			TestCommand: "pytest",
			Workspace:   ".",
		},
		Execution: Execution{TimeoutSeconds: 300},
		Resources: Resources{MemoryMB: 4096, CPUCores: 2.0, PIDs: 256},
		Security:  Security{Mode: "compatible", LandlockRequested: true},
		Agent:     Agent{Enabled: true, MaxSteps: 50},
		Inference: Inference{Mode: "gateway"},
		Network:   Network{Allowlist: []string{}},
		Outputs:   Outputs{ReceiptsDir: Dir + "/receipts", RunsDir: Dir + "/runs"},
	}
}

// Path resolves the config file for a project root.
func Path(projectRoot string) string {
	return filepath.Join(projectRoot, filepath.FromSlash(File))
}

// Load decodes and validates a project config. The returned warnings describe
// non-fatal migration steps; they must be shown to the user.
func Load(path string) (*Config, []string, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return nil, nil, apperr.Configf("no Workflo config at %s", path).
				WithHint("run `workflo init` to create one")
		}
		return nil, nil, apperr.Configf("cannot read %s: %v", path, err)
	}

	// Presence of the version key has to be detected separately: the config is
	// decoded into schema defaults, so a missing key would otherwise be
	// indistinguishable from an explicit "version: 1".
	var presence struct {
		Version *int `yaml:"version"`
	}
	_ = yaml.Unmarshal(data, &presence)

	cfg := Default()
	var warnings []string
	empty := len(bytes.TrimSpace(data)) == 0
	dec := yaml.NewDecoder(bytes.NewReader(data))
	// Reject unknown fields: an ignored typo in "security.mode" would
	// otherwise silently change the isolation profile.
	dec.KnownFields(true)
	if err := dec.Decode(cfg); err != nil {
		if errors.Is(err, io.EOF) {
			empty = true
		} else {
			return nil, nil, apperr.Configf("invalid config %s: %v", path, err)
		}
	}

	if empty {
		warnings = append(warnings, fmt.Sprintf("%s is empty; using schema-v1 defaults", path))
	}
	switch {
	case presence.Version == nil:
		cfg.Version = version.ConfigSchema
		if !empty {
			warnings = append(warnings, fmt.Sprintf("%s has no schema version; assuming %d", path, cfg.Version))
		}
	case *presence.Version != version.ConfigSchema:
		return nil, warnings, apperr.Configf(
			"unsupported config schema version %d in %s (this CLI supports %d)",
			*presence.Version, path, version.ConfigSchema)
	}
	if err := cfg.Validate(); err != nil {
		return nil, warnings, err
	}
	return cfg, warnings, nil
}

// Validate checks ranges and enumerations. It does not consult org policy.
func (c *Config) Validate() error {
	if c.Version != version.ConfigSchema {
		return apperr.Configf("unsupported config schema version %d", c.Version)
	}
	if strings.TrimSpace(c.Project.TestCommand) == "" {
		return apperr.Configf("project.test_command must not be empty")
	}
	if err := singleLine("project.name", c.Project.Name); err != nil {
		return err
	}
	if err := singleLine("project.test_command", c.Project.TestCommand); err != nil {
		return err
	}
	if err := singleLine("project.start_command", c.Project.StartCommand); err != nil {
		return err
	}
	if strings.TrimSpace(c.Project.Workspace) == "" {
		return apperr.Configf("project.workspace must not be empty")
	}
	if c.Project.StartPort < 0 || c.Project.StartPort > 65535 {
		return apperr.Configf("project.start_port %d is outside 0-65535", c.Project.StartPort)
	}
	if c.Execution.TimeoutSeconds <= 0 {
		return apperr.Configf("execution.timeout_seconds must be positive")
	}
	if c.Resources.MemoryMB <= 0 {
		return apperr.Configf("resources.memory_mb must be positive")
	}
	if c.Resources.CPUCores <= 0 {
		return apperr.Configf("resources.cpu_cores must be positive")
	}
	if c.Resources.PIDs <= 0 {
		return apperr.Configf("resources.pids must be positive")
	}
	switch c.Security.Mode {
	case "compatible", "hardened":
	default:
		return apperr.Configf("security.mode %q is not one of compatible|hardened", c.Security.Mode)
	}
	switch c.Inference.Mode {
	case "gateway", "direct":
	default:
		return apperr.Configf("inference.mode %q is not one of gateway|direct", c.Inference.Mode)
	}
	if c.Agent.Enabled && c.Agent.MaxSteps <= 0 {
		return apperr.Configf("agent.max_steps must be positive when the agent is enabled")
	}
	return nil
}

func singleLine(field, value string) error {
	if strings.ContainsAny(value, "\r\n\x00") {
		return apperr.Configf("%s must be a single line without NUL bytes", field)
	}
	return nil
}

// Marshal renders the config in the canonical schema-v1 order.
//
// Indentation is two spaces to match Python's yaml.safe_dump default, so the
// Go and Python CLIs do not rewrite each other's files with whitespace churn.
func Marshal(c *Config) ([]byte, error) {
	if err := c.Validate(); err != nil {
		return nil, err
	}
	var buf bytes.Buffer
	enc := yaml.NewEncoder(&buf)
	enc.SetIndent(2)
	if err := enc.Encode(c); err != nil {
		return nil, err
	}
	if err := enc.Close(); err != nil {
		return nil, err
	}
	return buf.Bytes(), nil
}

// Save writes the config atomically, creating .workflo if needed.
func Save(path string, c *Config) error {
	data, err := Marshal(c)
	if err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return apperr.Infraf("cannot create %s: %v", filepath.Dir(path), err)
	}
	tmp, err := os.CreateTemp(filepath.Dir(path), ".config-*.yaml")
	if err != nil {
		return apperr.Infraf("cannot write %s: %v", path, err)
	}
	tmpName := tmp.Name()
	defer os.Remove(tmpName)
	if _, err := tmp.Write(data); err != nil {
		tmp.Close()
		return apperr.Infraf("cannot write %s: %v", path, err)
	}
	if err := tmp.Close(); err != nil {
		return apperr.Infraf("cannot write %s: %v", path, err)
	}
	if err := os.Chmod(tmpName, 0o644); err != nil {
		return apperr.Infraf("cannot set permissions on %s: %v", path, err)
	}
	if err := os.Rename(tmpName, path); err != nil {
		return apperr.Infraf("cannot replace %s: %v", path, err)
	}
	return nil
}
