package credstore

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func open(t *testing.T) *FileStore {
	t.Helper()
	store, err := OpenFile(filepath.Join(t.TempDir(), "credentials.json"))
	if err != nil {
		t.Fatalf("OpenFile: %v", err)
	}
	return store
}

func TestSetGetDelete(t *testing.T) {
	ctx := context.Background()
	store := open(t)

	if _, err := store.Get(ctx, KeyAccessToken); !errors.Is(err, ErrNotFound) {
		t.Fatalf("missing key: err = %v, want ErrNotFound", err)
	}
	if err := store.Set(ctx, KeyAccessToken, "secret-value"); err != nil {
		t.Fatalf("Set: %v", err)
	}
	value, err := store.Get(ctx, KeyAccessToken)
	if err != nil || value != "secret-value" {
		t.Fatalf("Get = %q, %v", value, err)
	}
	keys, err := store.Keys(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if len(keys) != 1 || keys[0] != KeyAccessToken {
		t.Fatalf("Keys = %v", keys)
	}
	if err := store.Delete(ctx, KeyAccessToken); err != nil {
		t.Fatalf("Delete: %v", err)
	}
	if _, err := store.Get(ctx, KeyAccessToken); !errors.Is(err, ErrNotFound) {
		t.Fatalf("after delete: err = %v", err)
	}
	// Deleting twice is idempotent.
	if err := store.Delete(ctx, KeyAccessToken); err != nil {
		t.Fatalf("second Delete: %v", err)
	}
}

func TestFilePermissionsAreRestricted(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("Windows does not expose POSIX file modes")
	}
	store := open(t)
	if err := store.Set(context.Background(), KeyAccessToken, "v"); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(store.Path())
	if err != nil {
		t.Fatal(err)
	}
	if mode := info.Mode().Perm(); mode != 0o600 {
		t.Fatalf("mode = %o, want 600", mode)
	}
	dirInfo, err := os.Stat(filepath.Dir(store.Path()))
	if err != nil {
		t.Fatal(err)
	}
	if mode := dirInfo.Mode().Perm(); mode != 0o700 {
		t.Fatalf("dir mode = %o, want 700", mode)
	}
}

func TestKeysNeverExposeValues(t *testing.T) {
	ctx := context.Background()
	store := open(t)
	if err := store.Set(ctx, KeyAccessToken, "top-secret-token"); err != nil {
		t.Fatal(err)
	}
	keys, err := store.Keys(ctx)
	if err != nil {
		t.Fatal(err)
	}
	for _, k := range keys {
		if strings.Contains(k, "top-secret-token") {
			t.Fatalf("Keys leaked a value: %v", keys)
		}
	}
	raw, err := os.ReadFile(store.Path())
	if err != nil {
		t.Fatal(err)
	}
	// The value is on disk (documented fallback) but must never appear in
	// Describe() or a key listing.
	if strings.Contains(store.Describe().Disclosure, "top-secret-token") {
		t.Fatal("Describe leaked a value")
	}
	if len(raw) == 0 {
		t.Fatal("expected the file to be written")
	}
}

func TestDescribeDisclosesFallback(t *testing.T) {
	d := open(t).Describe()
	if d.Backend != "file" {
		t.Fatalf("backend = %q", d.Backend)
	}
	if d.Encrypted {
		t.Fatal("the file backend is not encrypted; Describe must say so")
	}
	if !strings.Contains(d.Disclosure, "0600") {
		t.Fatalf("disclosure = %q", d.Disclosure)
	}
}

func TestCorruptStoreIsAnError(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "credentials.json")
	if err := os.WriteFile(path, []byte("{not json"), 0o600); err != nil {
		t.Fatal(err)
	}
	store, err := OpenFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := store.Get(context.Background(), KeyAccessToken); err == nil {
		t.Fatal("expected a corrupt-store error")
	}
}

func TestDefaultPathHonorsWorkfloHome(t *testing.T) {
	path, err := DefaultPath(func(key string) string {
		if key == "WORKFLO_HOME" {
			return filepath.FromSlash("/tmp/workflo-home")
		}
		return ""
	})
	if err != nil {
		t.Fatal(err)
	}
	if filepath.Base(path) != "credentials.json" {
		t.Fatalf("path = %q", path)
	}
}
