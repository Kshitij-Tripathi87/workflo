package auth

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"errors"
	"fmt"
	"strings"
	"time"

	"github.com/zalando/go-keyring"
)

const (
	keyringService         = "com.cortexstudio.workflo-cli"
	activeSessionKey       = "active-session"
	sessionIDPatternLength = 32
)

var (
	ErrNoSession       = errors.New("no local Workflo authentication session")
	ErrInvalidSession  = errors.New("stored authentication session is incomplete or invalid")
	ErrCredentialStore = errors.New("OS credential store operation failed")
)

type Session struct {
	BaseURL       string
	RefreshToken  string
	AllowInsecure bool
}

// Store keeps refresh credentials outside ordinary configuration files.
type Store interface {
	Load() (Session, bool, error)
	Save(Session) error
	Clear() error
}

// KeyringStore persists refresh credentials in the native OS vault. It has no
// plaintext-file fallback: a missing/unavailable vault is a hard error.
type KeyringStore struct{}

func NewKeyringStore() *KeyringStore { return &KeyringStore{} }

func (s *KeyringStore) Save(session Session) error {
	if session.RefreshToken == "" || len(session.RefreshToken) > 2400 {
		return ErrInvalidSession
	}
	if _, err := parseOrigin(session.BaseURL, session.AllowInsecure); err != nil {
		return ErrInvalidSession
	}

	oldID, oldErr := keyring.Get(keyringService, activeSessionKey)
	if oldErr != nil && !errors.Is(oldErr, keyring.ErrNotFound) {
		return ErrCredentialStore
	}
	id, err := newSessionID()
	if err != nil {
		return ErrCredentialStore
	}
	prefix := "session:" + id + ":"
	values := map[string]string{
		prefix + "base_url":       session.BaseURL,
		prefix + "refresh_token":  session.RefreshToken,
		prefix + "allow_insecure": fmt.Sprintf("%t", session.AllowInsecure),
	}
	for key, value := range values {
		if err := keyring.Set(keyringService, key, value); err != nil {
			for cleanupKey := range values {
				_ = keyring.Delete(keyringService, cleanupKey)
			}
			return ErrCredentialStore
		}
	}
	// The active pointer is written last: readers see either the old complete
	// session or the new complete session, never a partially-written one.
	if err := keyring.Set(keyringService, activeSessionKey, id); err != nil {
		for key := range values {
			_ = keyring.Delete(keyringService, key)
		}
		return ErrCredentialStore
	}
	if oldErr == nil && validSessionID(oldID) && oldID != id {
		oldPrefix := "session:" + oldID + ":"
		for _, suffix := range []string{"base_url", "refresh_token", "allow_insecure"} {
			_ = keyring.Delete(keyringService, oldPrefix+suffix)
		}
	}
	return nil
}

func (s *KeyringStore) Load() (Session, bool, error) {
	id, err := keyring.Get(keyringService, activeSessionKey)
	if errors.Is(err, keyring.ErrNotFound) {
		return Session{}, false, nil
	}
	if err != nil {
		return Session{}, false, ErrCredentialStore
	}
	if !validSessionID(id) {
		return Session{}, false, ErrInvalidSession
	}
	prefix := "session:" + id + ":"
	baseURL, baseErr := keyring.Get(keyringService, prefix+"base_url")
	refresh, refreshErr := keyring.Get(keyringService, prefix+"refresh_token")
	allow, allowErr := keyring.Get(keyringService, prefix+"allow_insecure")
	if baseErr != nil || refreshErr != nil || allowErr != nil ||
		refresh == "" || len(refresh) > 2400 {
		return Session{}, false, ErrInvalidSession
	}
	if allow != "true" && allow != "false" {
		return Session{}, false, ErrInvalidSession
	}
	session := Session{
		BaseURL: baseURL, RefreshToken: refresh, AllowInsecure: allow == "true",
	}
	if _, err := parseOrigin(session.BaseURL, session.AllowInsecure); err != nil {
		return Session{}, false, ErrInvalidSession
	}
	return session, true, nil
}

func (s *KeyringStore) Clear() error {
	err := keyring.DeleteAll(keyringService)
	if err != nil && !errors.Is(err, keyring.ErrNotFound) {
		return ErrCredentialStore
	}
	return nil
}

// RenewAccessToken rotates the refresh token before returning the short-lived
// access token to a caller. The access token remains in memory only.
func RenewAccessToken(ctx context.Context, store Store, clientID string, scopes []string) (TokenResponse, error) {
	session, found, err := store.Load()
	if err != nil {
		return TokenResponse{}, err
	}
	if !found {
		return TokenResponse{}, ErrNoSession
	}
	client, err := NewClient(session.BaseURL, session.AllowInsecure)
	if err != nil {
		return TokenResponse{}, ErrInvalidSession
	}
	defer client.Close()
	return client.RotateSession(ctx, store, session, clientID, scopes)
}

// RotateSession is called under the vault lock when using the OS credential vault.
func (c *Client) RotateSession(ctx context.Context, store Store, session Session, clientID string, scopes []string) (TokenResponse, error) {
	token, err := c.RefreshToken(ctx, session.RefreshToken, clientID, scopes)
	if err != nil {
		return TokenResponse{}, err
	}
	session.RefreshToken = token.RefreshToken
	if err := store.Save(session); err != nil {
		// The server may already have invalidated the previous refresh token.
		// Do not return an access token without first persisting its successor.
		revokeCtx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		_ = c.RevokeToken(revokeCtx, token.RefreshToken, clientID)
		_ = store.Clear()
		return TokenResponse{}, ErrCredentialStore
	}
	return token, nil
}

func newSessionID() (string, error) {
	raw := make([]byte, sessionIDPatternLength/2)
	if _, err := rand.Read(raw); err != nil {
		return "", err
	}
	return hex.EncodeToString(raw), nil
}

func validSessionID(id string) bool {
	if len(id) != sessionIDPatternLength || strings.ToLower(id) != id {
		return false
	}
	_, err := hex.DecodeString(id)
	return err == nil
}
