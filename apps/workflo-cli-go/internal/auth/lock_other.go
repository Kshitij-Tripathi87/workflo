//go:build !linux && !darwin && !windows

package auth

import "os"

func tryVaultLock(*os.File) (bool, error) { return false, ErrCredentialStore }
