package config

import (
	"os"
	"path/filepath"
	"strings"
)

// Detection is the result of inspecting a project directory. Detection is
// metadata-only: it stats well-known manifest paths and never runs repository
// code, package managers or test commands.
type Detection struct {
	Root           string   `json:"root"`
	Language       string   `json:"language"`
	PackageManager string   `json:"package_manager,omitempty"`
	TestCommand    string   `json:"test_command,omitempty"`
	StartCommand   string   `json:"start_command,omitempty"`
	Port           int      `json:"port,omitempty"`
	Manifests      []string `json:"manifests"`
	Notes          []string `json:"notes,omitempty"`
}

// manifest is a recognizable project file and what it implies.
type manifest struct {
	path     string
	language string
	manager  string
	test     string
}

// Detection order is also the precedence order when several ecosystems are
// present in one directory (monorepo roots).
var manifests = []manifest{
	{path: "pyproject.toml", language: "python", manager: "pip", test: "pytest"},
	{path: "requirements.txt", language: "python", manager: "pip", test: "pytest"},
	{path: "setup.py", language: "python", manager: "pip", test: "pytest"},
	{path: "package.json", language: "node", manager: "npm", test: "npm test"},
	{path: "go.mod", language: "go", manager: "go", test: "go test ./..."},
	{path: "pom.xml", language: "java", manager: "maven", test: "mvn test"},
	{path: "build.gradle.kts", language: "java", manager: "gradle", test: "./gradlew test"},
	{path: "build.gradle", language: "java", manager: "gradle", test: "./gradlew test"},
}

var lockfileManagers = map[string]string{
	"poetry.lock":    "poetry",
	"uv.lock":        "uv",
	"pnpm-lock.yaml": "pnpm",
	"bun.lockb":      "bun",
	"bun.lock":       "bun",
	"yarn.lock":      "yarn",
}

// Detect inspects root for supported manifests. A missing manifest is not an
// error: the result reports it in Notes and the caller decides.
func Detect(root string) Detection {
	det := Detection{Root: root, Manifests: []string{}}
	seenLanguages := map[string]bool{}

	for _, m := range manifests {
		info, err := os.Stat(filepath.Join(root, m.path))
		if err != nil || info.IsDir() {
			continue
		}
		det.Manifests = append(det.Manifests, m.path)
		if det.Language == "" {
			det.Language = m.language
			det.PackageManager = m.manager
			det.TestCommand = m.test
		}
		seenLanguages[m.language] = true
	}

	if len(seenLanguages) > 1 {
		det.Notes = append(det.Notes,
			"multiple language ecosystems detected; config describes the first one (set project.test_command to override)")
	}
	if det.Language == "" {
		det.Notes = append(det.Notes, "no supported project manifest found")
		return det
	}

	if override, ok := lockfileManager(root, det.PackageManager); ok {
		det.PackageManager = override
		switch det.Language {
		case "node":
			det.TestCommand = override + " test"
		case "python":
			// poetry/uv still run pytest through their own environment; the
			// project test command stays pytest so policy can pin it.
			det.TestCommand = "pytest"
		}
	}
	if hasFile(root, "Dockerfile") {
		det.Notes = append(det.Notes, "Dockerfile present; container builds are not a strict execution profile")
	}
	return det
}

func lockfileManager(root, fallback string) (string, bool) {
	for lock, manager := range lockfileManagers {
		if hasFile(root, lock) {
			// Only accept a lockfile that belongs to the detected ecosystem.
			switch {
			case fallback == "npm" && (manager == "pnpm" || manager == "bun" || manager == "yarn"):
				return manager, true
			case fallback == "pip" && (manager == "poetry" || manager == "uv"):
				return manager, true
			}
		}
	}
	return fallback, false
}

func hasFile(root, name string) bool {
	info, err := os.Stat(filepath.Join(root, name))
	return err == nil && !info.IsDir()
}

// ForDetection translates a detection into a schema-v1 config without
// silently widening any security default.
func ForDetection(root string, det Detection) *Config {
	cfg := Default()
	cfg.Project.Name = strings.TrimSpace(filepath.Base(root))
	if det.Language == "python" && det.TestCommand == "" {
		cfg.Project.TestCommand = "pytest"
	}
	if det.TestCommand != "" {
		cfg.Project.TestCommand = det.TestCommand
	}
	cfg.Project.StartPort = det.Port
	return cfg
}
