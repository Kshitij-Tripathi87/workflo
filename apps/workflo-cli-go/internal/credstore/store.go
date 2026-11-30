// Package credstore holds CLI credentials outside the project.
//
// The CLI spec requires an OS credential store where available and a
// restricted-file fallback only where a platform vault is unavailable, with
// the fallback explicitly disclosed. This build implements the file fallback
// only; Describe reports exactly that so no command can imply vault-grade
// custody. Values are never logged, printed or included in errors.
package credstore

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"sync"
)

// ErrNotFound is returned when a key is absent.
var ErrNotFound = errors.New("credential not found")

// Description states which backend is in use and whether values are protected
// beyond filesystem permissions.
type Description struct {
	Backend    string `json:"backend"`
	Path       string `json:"path,omitempty"`
	Encrypted  bool   `json:"encrypted"`
	Disclosure string `json:"disclosure"`
}

// Store is the credential interface the CLI depends on. A future OS-vault
// backend implements the same interface without touching command code.
type Store interface {
	Get(ctx context.Context, key string) (string, error)
	Set(ctx context.Context, key, value string) error
	// SetAll writes several keys in one replace. Token rotation depends on
	// it: an access token and its new refresh token must never be stored
	// separately, or a crash between writes would leave an unusable pair.
	SetAll(ctx context.Context, values map[string]string) error
	Delete(ctx context.Context, key string) error
	Keys(ctx context.Context) ([]string, error)
	Describe() Description
}

// DefaultPath resolves the credential file location. WORKFLO_HOME overrides
// the OS config directory, which keeps tests and self-hosted setups isolated.
func DefaultPath(getenv func(string) string) (string, error) {
	if getenv != nil {
		if home := getenv("WORKFLO_HOME"); home != "" {
			return filepath.Join(home, "credentials.json"), nil
		}
	}
	base, err := os.UserConfigDir()
	if err != nil {
		return "", fmt.Errorf("cannot determine user config directory: %w", err)
	}
	return filepath.Join(base, "workflo", "credentials.json"), nil
}

type fileFormat struct {
	Version     int               `json:"version"`
	Credentials map[string]string `json:"credentials"`
}

// FileStore stores credentials in a 0600 JSON file.
//
// It is NOT encrypted at rest. On platforms with an OS vault this backend
// should not be selected; the current CLI reports the fallback honestly via
// Describe.
type FileStore struct {
	path string
	mu   sync.Mutex
}

// OpenFile prepares a file-backed store. The file is created on first write.
func OpenFile(path string) (*FileStore, error) {
	if path == "" {
		return nil, errors.New("credential store path is empty")
	}
	dir := filepath.Dir(path)
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return nil, fmt.Errorf("cannot create credential directory: %w", err)
	}
	// MkdirAll's mode applies only when it creates a directory; it does not
	// tighten an existing WORKFLO_HOME or config/workflo directory. Enforce
	// private permissions on the managed credential directory every time.
	if err := os.Chmod(dir, 0o700); err != nil {
		return nil, fmt.Errorf("cannot restrict credential directory permissions: %w", err)
	}
	return &FileStore{path: path}, nil
}

// Path reports the backing file.
func (s *FileStore) Path() string { return s.path }

// Describe reports the fallback backend and discloses the missing encryption.
func (s *FileStore) Describe() Description {
	return Description{
		Backend:   "file",
		Path:      s.path,
		Encrypted: false,
		Disclosure: "credentials are stored in a 0600 file; this platform build has no OS vault backend, " +
			"so values are protected by filesystem permissions only",
	}
}

func (s *FileStore) read() (fileFormat, error) {
	var doc fileFormat
	data, err := os.ReadFile(s.path)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return fileFormat{Version: 1, Credentials: map[string]string{}}, nil
		}
		return doc, fmt.Errorf("cannot read credential store: %w", err)
	}
	if len(data) == 0 {
		return fileFormat{Version: 1, Credentials: map[string]string{}}, nil
	}
	if err := json.Unmarshal(data, &doc); err != nil {
		return doc, fmt.Errorf("credential store is corrupt: %w", err)
	}
	if doc.Credentials == nil {
		doc.Credentials = map[string]string{}
	}
	return doc, nil
}

func (s *FileStore) write(doc fileFormat) error {
	data, err := json.MarshalIndent(doc, "", "  ")
	if err != nil {
		return err
	}
	tmp, err := os.CreateTemp(filepath.Dir(s.path), ".credentials-*.json")
	if err != nil {
		return fmt.Errorf("cannot write credential store: %w", err)
	}
	name := tmp.Name()
	defer os.Remove(name)
	if err := tmp.Chmod(0o600); err != nil {
		tmp.Close()
		return fmt.Errorf("cannot restrict credential store permissions: %w", err)
	}
	if _, err := tmp.Write(append(data, '\n')); err != nil {
		tmp.Close()
		return fmt.Errorf("cannot write credential store: %w", err)
	}
	if err := tmp.Close(); err != nil {
		return fmt.Errorf("cannot write credential store: %w", err)
	}
	return os.Rename(name, s.path)
}

// Get returns a stored value or ErrNotFound.
func (s *FileStore) Get(_ context.Context, key string) (string, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	doc, err := s.read()
	if err != nil {
		return "", err
	}
	value, ok := doc.Credentials[key]
	if !ok {
		return "", ErrNotFound
	}
	return value, nil
}

// Set stores a value, replacing any previous one.
func (s *FileStore) Set(ctx context.Context, key, value string) error {
	return s.SetAll(ctx, map[string]string{key: value})
}

// SetAll stores several values with a single atomic file replace.
func (s *FileStore) SetAll(_ context.Context, values map[string]string) error {
	if len(values) == 0 {
		return nil
	}
	for key := range values {
		if key == "" {
			return errors.New("credential key is empty")
		}
	}
	s.mu.Lock()
	defer s.mu.Unlock()
	doc, err := s.read()
	if err != nil {
		return err
	}
	doc.Version = 1
	for key, value := range values {
		doc.Credentials[key] = value
	}
	return s.write(doc)
}

// Delete removes a key. Deleting an absent key is not an error (idempotent).
func (s *FileStore) Delete(_ context.Context, key string) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	doc, err := s.read()
	if err != nil {
		return err
	}
	if _, ok := doc.Credentials[key]; !ok {
		return nil
	}
	delete(doc.Credentials, key)
	return s.write(doc)
}

// Keys lists stored key names only. Values are never exposed in bulk.
func (s *FileStore) Keys(_ context.Context) ([]string, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	doc, err := s.read()
	if err != nil {
		return nil, err
	}
	keys := make([]string, 0, len(doc.Credentials))
	for k := range doc.Credentials {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	return keys, nil
}

// Credential key names used by the CLI. Keeping them in one place prevents
// commands from inventing overlapping names.
const (
	KeyAccessToken  = "access_token"
	KeyRefreshToken = "refresh_token"
	KeySubject      = "subject"
	KeyScopes       = "scopes"
	KeyExpiresAt    = "expires_at"
	KeyAPIBaseURL   = "api_base_url"
)
