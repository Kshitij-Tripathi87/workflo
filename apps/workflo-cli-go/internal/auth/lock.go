package auth

import (
	"context"
	"os"
	"path/filepath"
	"time"
)

// LockVault serializes refresh rotation and session replacement across CLI processes.
// The file contains no credentials and its OS lock is released on process exit.
func LockVault(ctx context.Context) (func(), error) {
	dir, err := os.UserConfigDir()
	if err != nil {
		return nil, ErrCredentialStore
	}
	dir = filepath.Join(dir, "workflo")
	if err := os.MkdirAll(dir, 0700); err != nil {
		return nil, ErrCredentialStore
	}
	file, err := os.OpenFile(filepath.Join(dir, "vault.lock"), os.O_CREATE|os.O_RDWR, 0600)
	if err != nil {
		return nil, ErrCredentialStore
	}
	for ctx.Err() == nil {
		locked, err := tryVaultLock(file)
		if err != nil {
			_ = file.Close()
			return nil, ErrCredentialStore
		}
		if locked {
			return func() { _ = file.Close() }, nil
		}
		_ = waitContext(ctx, 50*time.Millisecond)
	}
	_ = file.Close()
	return nil, ctx.Err()
}
