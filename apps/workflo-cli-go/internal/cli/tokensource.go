package cli

import (
	"context"
	"errors"
	"sync"
	"time"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/apperr"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/credstore"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/oauth"
)

// refreshSkew refreshes slightly before expiry so a request cannot start with
// a token that expires in flight.
const refreshSkew = 60 * time.Second

// tokenSource supplies the access token for API requests and owns refresh.
//
// Refresh is serialized: the control plane rotates and revokes the refresh
// token on use, so two concurrent refreshes would race and one caller would
// destroy the other's session. The mutex makes the second caller reuse the
// first caller's new token instead of presenting the revoked one.
type tokenSource struct {
	store  credstore.Store
	client *oauth.Client
	now    func() time.Time
	mu     sync.Mutex
}

func newTokenSource(store credstore.Store, client *oauth.Client, now func() time.Time) *tokenSource {
	if now == nil {
		now = time.Now
	}
	return &tokenSource{store: store, client: client, now: now}
}

// Token returns a usable access token, refreshing once when the stored token
// is missing its expiry (the server decides) is expired, or is about to expire.
func (s *tokenSource) Token(ctx context.Context) (string, error) {
	s.mu.Lock()
	defer s.mu.Unlock()

	access, err := optionalValue(ctx, s.store, credstore.KeyAccessToken)
	if err != nil {
		return "", apperr.Configf("cannot read credential store: %v", err)
	}
	if access == "" {
		return "", apperr.Authn("not logged in").WithHint("run `workflo auth login`")
	}

	raw, err := optionalValue(ctx, s.store, credstore.KeyExpiresAt)
	if err != nil {
		return "", apperr.Configf("cannot read credential store: %v", err)
	}
	if raw == "" {
		// No recorded expiry (older store): use the token and let the server's
		// 401 drive the next step. Never invent an expiry.
		return access, nil
	}
	expiry, err := time.Parse(time.RFC3339, raw)
	if err != nil {
		// Unreadable expiry is treated as expired rather than trusted.
		expiry = time.Time{}
	}
	if s.now().Add(refreshSkew).Before(expiry) {
		return access, nil
	}

	tok, err := s.refreshLocked(ctx)
	if err != nil {
		return "", err
	}
	return tok.AccessToken, nil
}

// ForceRefresh rotates the stored pair regardless of the recorded expiry.
func (s *tokenSource) ForceRefresh(ctx context.Context) (oauth.Token, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.refreshLocked(ctx)
}

func (s *tokenSource) refreshLocked(ctx context.Context) (oauth.Token, error) {
	refresh, err := optionalValue(ctx, s.store, credstore.KeyRefreshToken)
	if err != nil {
		return oauth.Token{}, apperr.Configf("cannot read credential store: %v", err)
	}
	if refresh == "" {
		s.clearLocked(ctx)
		return oauth.Token{}, apperr.Authn("no refresh token is stored").
			WithHint("run `workflo auth login`")
	}

	tok, err := s.client.Refresh(ctx, refresh)
	if err != nil {
		var oe *oauth.Error
		if errors.As(err, &oe) && (oe.Code == "invalid_grant" || oe.Code == "expired_token") {
			s.clearLocked(ctx)
			return oauth.Token{}, apperr.Authn("the stored session is no longer valid (%s)", oe.Code).
				WithHint("run `workflo auth login`")
		}
		return oauth.Token{}, apperr.Infraf("token refresh failed: %v", err)
	}
	if err := s.persist(ctx, tok); err != nil {
		// The server already revoked the previous pair, so a failed write
		// means this session cannot be resumed. Say so instead of continuing
		// with credentials that exist only in memory.
		return oauth.Token{}, apperr.Configf("refreshed credentials could not be saved: %v", err).
			WithHint("run `workflo auth login` again")
	}
	return tok, nil
}

func (s *tokenSource) persist(ctx context.Context, tok oauth.Token) error {
	values := map[string]string{
		credstore.KeyAccessToken:  tok.AccessToken,
		credstore.KeyRefreshToken: tok.RefreshToken,
		credstore.KeyScopes:       tok.Scope,
	}
	if expiry := tok.ExpiresAt(s.now()); !expiry.IsZero() {
		values[credstore.KeyExpiresAt] = expiry.UTC().Format(time.RFC3339)
	}
	if claims, ok := oauth.ParseClaims(tok.AccessToken); ok {
		if claims.Email != "" {
			values[credstore.KeySubject] = claims.Email
		} else if claims.Subject != "" {
			values[credstore.KeySubject] = claims.Subject
		}
	}
	return s.store.SetAll(ctx, values)
}

// optionalValue reads a credential key, treating absence as an empty value.
func optionalValue(ctx context.Context, store credstore.Store, key string) (string, error) {
	value, err := store.Get(ctx, key)
	if errors.Is(err, credstore.ErrNotFound) {
		return "", nil
	}
	return value, err
}

func (s *tokenSource) clearLocked(ctx context.Context) {
	for _, key := range []string{
		credstore.KeyAccessToken,
		credstore.KeyRefreshToken,
		credstore.KeySubject,
		credstore.KeyScopes,
		credstore.KeyExpiresAt,
	} {
		_ = s.store.Delete(ctx, key)
	}
}
