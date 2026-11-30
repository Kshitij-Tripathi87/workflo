package config

import (
	"os"
	"path/filepath"
	"testing"
)

func touch(t *testing.T, dir, name string) {
	t.Helper()
	writeFile(t, dir, name, "")
}

func TestDetectPythonPoetry(t *testing.T) {
	dir := t.TempDir()
	touch(t, dir, "pyproject.toml")
	touch(t, dir, "poetry.lock")

	det := Detect(dir)
	if det.Language != "python" {
		t.Fatalf("language = %q", det.Language)
	}
	if det.PackageManager != "poetry" {
		t.Fatalf("package manager = %q", det.PackageManager)
	}
	if det.TestCommand != "pytest" {
		t.Fatalf("test command = %q", det.TestCommand)
	}
	if len(det.Manifests) == 0 {
		t.Fatal("manifests not recorded")
	}
}

func TestDetectNodePnpm(t *testing.T) {
	dir := t.TempDir()
	touch(t, dir, "package.json")
	touch(t, dir, "pnpm-lock.yaml")

	det := Detect(dir)
	if det.Language != "node" || det.PackageManager != "pnpm" {
		t.Fatalf("detection = %+v", det)
	}
	if det.TestCommand != "pnpm test" {
		t.Fatalf("test command = %q", det.TestCommand)
	}
}

func TestDetectGo(t *testing.T) {
	dir := t.TempDir()
	touch(t, dir, "go.mod")

	det := Detect(dir)
	if det.Language != "go" || det.TestCommand != "go test ./..." {
		t.Fatalf("detection = %+v", det)
	}
}

func TestDetectJavaGradle(t *testing.T) {
	dir := t.TempDir()
	touch(t, dir, "build.gradle.kts")

	det := Detect(dir)
	if det.Language != "java" || det.TestCommand != "./gradlew test" {
		t.Fatalf("detection = %+v", det)
	}
}

func TestDetectEmptyDirectoryIsNotAnError(t *testing.T) {
	det := Detect(t.TempDir())
	if det.Language != "" {
		t.Fatalf("language = %q", det.Language)
	}
	if len(det.Notes) == 0 {
		t.Fatal("expected a note about the missing manifest")
	}
}

func TestDetectNotesMultipleEcosystems(t *testing.T) {
	dir := t.TempDir()
	touch(t, dir, "pyproject.toml")
	touch(t, dir, "package.json")

	det := Detect(dir)
	if det.Language != "python" {
		t.Fatalf("first ecosystem should win, got %q", det.Language)
	}
	if len(det.Notes) == 0 {
		t.Fatal("expected an ambiguity note")
	}
}

func TestDetectIgnoresDirectoriesNamedLikeManifests(t *testing.T) {
	dir := t.TempDir()
	if err := makeDir(t, filepath.Join(dir, "go.mod")); err != nil {
		t.Fatal(err)
	}
	det := Detect(dir)
	if det.Language != "" {
		t.Fatalf("a directory named go.mod must not be detected, got %q", det.Language)
	}
}

func makeDir(t *testing.T, path string) error {
	t.Helper()
	return os.MkdirAll(path, 0o755)
}
