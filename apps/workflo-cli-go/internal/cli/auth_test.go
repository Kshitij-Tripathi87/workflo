package cli

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/credstore"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/exitcode"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/oauth"
)

type fakeClock struct {
	mu sync.Mutex
	t  time.Time
}

func newFakeClock() *fakeClock {
	return &fakeClock{t: time.Date(2026, 11, 29, 12, 0, 0, 0, time.UTC)}
}

func (c *fakeClock) Now() time.Time {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.t
}

func (c *fakeClock) Sleep(ctx context.Context, d time.Duration) error {
	c.mu.Lock()
	c.t = c.t.Add(d)
	c.mu.Unlock()
	return ctx.Err()
}

func (c *fakeClock) Advance(d time.Duration) {
	c.mu.Lock()
	c.t = c.t.Add(d)
	c.mu.Unlock()
}

// unsignedJWT builds the shape the control plane issues (claims only; the
// signature is never verified locally, which is the point of ParseClaims).
func unsignedJWT(email, subject string, exp time.Time) string {
	header := base64.RawURLEncoding.EncodeToString([]byte(`{"alg":"HS256","typ":"JWT"}`))
	payload := base64.RawURLEncoding.EncodeToString([]byte(fmt.Sprintf(
		`{"sub":%q,"email":%q,"exp":%d}`, subject, email, exp.Unix())))
	return header + "." + payload + ".signature"
}

func writePending(w http.ResponseWriter) {
	w.WriteHeader(http.StatusBadRequest)
	_, _ = w.Write([]byte(`{"detail":{"error":"authorization_pending","error_description":"waiting"}}`))
}

func writeToken(t *testing.T, w http.ResponseWriter, access, refresh string, expiresIn int, scope string) {
	t.Helper()
	w.Header().Set("Content-Type", "application/json")
	_ = json.NewEncoder(w).Encode(oauth.Token{
		AccessToken: access, TokenType: "Bearer", ExpiresIn: expiresIn,
		RefreshToken: refresh, Scope: scope,
	})
}

// deviceServer emulates the real /v1/auth contract for one login.
func deviceServer(t *testing.T, clock *fakeClock, opts struct {
	email     string
	pending   int
	expiresIn int
	interval  int
	deny      bool
}) *httptest.Server {
	t.Helper()
	var mu sync.Mutex
	polls := 0
	return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if err := r.ParseForm(); err != nil {
			t.Errorf("ParseForm: %v", err)
		}
		switch r.URL.Path {
		case "/v1/auth/device/code":
			if got := r.PostForm.Get("client_id"); got != oauth.WorkfloClientID {
				t.Errorf("client_id = %q", got)
			}
			expires := opts.expiresIn
			if expires == 0 {
				expires = 1800
			}
			interval := opts.interval
			if interval == 0 {
				interval = 5
			}
			_ = json.NewEncoder(w).Encode(oauth.DeviceCode{
				DeviceCode:              "dc_test",
				UserCode:                "ABCD-EFGH",
				VerificationURI:         "http://control-plane.test/device",
				VerificationURIComplete: "http://control-plane.test/device?user_code=ABCD-EFGH",
				ExpiresIn:               expires,
				Interval:                interval,
			})
		case "/v1/auth/device/token":
			if got := r.PostForm.Get("device_code"); got != "dc_test" {
				t.Errorf("device_code = %q", got)
			}
			mu.Lock()
			polls++
			n := polls
			mu.Unlock()
			if opts.deny {
				w.WriteHeader(http.StatusBadRequest)
				_, _ = w.Write([]byte(`{"detail":{"error":"access_denied","error_description":"denied"}}`))
				return
			}
			if n <= opts.pending {
				writePending(w)
				return
			}
			expiresIn := opts.expiresIn
			if expiresIn == 0 {
				expiresIn = 900
			}
			writeToken(t, w, unsignedJWT(opts.email, "user-1", clock.Now().Add(time.Hour)),
				"rt_SECRET_REFRESH", expiresIn, "openid workflo:runs:create")
		default:
			t.Errorf("unexpected path %q", r.URL.Path)
			w.WriteHeader(http.StatusNotFound)
		}
	}))
}

func TestAuthLoginStoresSessionAndNeverPrintsTokens(t *testing.T) {
	h := newHarness(t)
	srv := deviceServer(t, h.clock, struct {
		email     string
		pending   int
		expiresIn int
		interval  int
		deny      bool
	}{email: "dev@example.com", pending: 1})
	defer srv.Close()

	if code := h.run("auth", "login", "--api-url", srv.URL, "--json"); code != 0 {
		t.Fatalf("exit = %d, stderr=%s", code, h.stderr.String())
	}

	var status authStatus
	if err := json.Unmarshal(h.stdout.Bytes(), &status); err != nil {
		t.Fatalf("invalid JSON: %v\n%s", err, h.stdout.String())
	}
	if !status.Authenticated || status.Subject != "dev@example.com" {
		t.Fatalf("status = %+v", status)
	}
	if !status.HasRefreshToken || status.ExpiresAt == "" {
		t.Fatalf("status = %+v", status)
	}
	if status.APIBaseURL != srv.URL {
		t.Fatalf("api_base_url = %q", status.APIBaseURL)
	}

	access := h.credential(credstore.KeyAccessToken)
	if access == "" {
		t.Fatal("access token not stored")
	}
	if h.credential(credstore.KeyRefreshToken) != "rt_SECRET_REFRESH" {
		t.Fatal("refresh token not stored")
	}
	if h.credential(credstore.KeyAPIBaseURL) != srv.URL {
		t.Fatal("control-plane origin not recorded")
	}
	if out := h.output(); strings.Contains(out, "rt_SECRET_REFRESH") || strings.Contains(out, access) {
		t.Fatalf("token leaked into CLI output: %q", out)
	}
	if len(h.opened) != 1 || !strings.Contains(h.opened[0], "user_code=ABCD-EFGH") {
		t.Fatalf("browser URLs = %v", h.opened)
	}
	if !strings.Contains(h.stderr.String(), "ABCD-EFGH") {
		t.Fatalf("login must always show the user code: %q", h.stderr.String())
	}
}

func TestAuthLoginNoBrowserStillPrintsVerificationURL(t *testing.T) {
	h := newHarness(t)
	srv := deviceServer(t, h.clock, struct {
		email     string
		pending   int
		expiresIn int
		interval  int
		deny      bool
	}{email: "dev@example.com"})
	defer srv.Close()

	if code := h.run("auth", "login", "--api-url", srv.URL, "--no-browser"); code != 0 {
		t.Fatalf("exit = %d, stderr=%s", code, h.stderr.String())
	}
	if len(h.opened) != 0 {
		t.Fatalf("--no-browser launched %v", h.opened)
	}
	if !strings.Contains(h.stderr.String(), "http://control-plane.test/device?user_code=ABCD-EFGH") {
		t.Fatalf("verification URL missing: %q", h.stderr.String())
	}
}

func TestAuthLoginDeniedIsConfigurationErrorAndStoresNothing(t *testing.T) {
	h := newHarness(t)
	srv := deviceServer(t, h.clock, struct {
		email     string
		pending   int
		expiresIn int
		interval  int
		deny      bool
	}{email: "dev@example.com", deny: true})
	defer srv.Close()

	if code := h.run("auth", "login", "--api-url", srv.URL); code != int(exitcode.ConfigurationError) {
		t.Fatalf("exit = %d, stderr=%s", code, h.stderr.String())
	}
	if _, err := h.store().Get(context.Background(), credstore.KeyAccessToken); err != credstore.ErrNotFound {
		t.Fatalf("denied login stored credentials: %v", err)
	}
	if !strings.Contains(h.stderr.String(), "denied") {
		t.Fatalf("stderr = %q", h.stderr.String())
	}
}

func TestAuthLoginExpiredDeviceCodeExits5(t *testing.T) {
	h := newHarness(t)
	srv := deviceServer(t, h.clock, struct {
		email     string
		pending   int
		expiresIn int
		interval  int
		deny      bool
	}{email: "dev@example.com", pending: 100, expiresIn: 1, interval: 10})
	defer srv.Close()

	if code := h.run("auth", "login", "--api-url", srv.URL); code != int(exitcode.ConfigurationError) {
		t.Fatalf("exit = %d, stderr=%s", code, h.stderr.String())
	}
	if !strings.Contains(h.stderr.String(), "expired") {
		t.Fatalf("stderr = %q", h.stderr.String())
	}
}

func TestAuthLoginWithoutControlPlaneURLIsConfigurationError(t *testing.T) {
	h := newHarness(t)
	if code := h.run("auth", "login"); code != int(exitcode.ConfigurationError) {
		t.Fatalf("exit = %d", code)
	}
	if !strings.Contains(h.stderr.String(), "no control-plane URL") {
		t.Fatalf("stderr = %q", h.stderr.String())
	}
}

func TestAuthRefreshRotatesAndPersistsPair(t *testing.T) {
	h := newHarness(t)
	newAccess := unsignedJWT("dev@example.com", "user-1", h.clock.Now().Add(time.Hour))
	var gotRefreshToken string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/v1/auth/token/refresh" {
			t.Errorf("unexpected path %q", r.URL.Path)
		}
		if err := r.ParseForm(); err != nil {
			t.Fatalf("ParseForm: %v", err)
		}
		if got := r.PostForm.Get("grant_type"); got != oauth.RefreshGrantType {
			t.Errorf("grant_type = %q", got)
		}
		gotRefreshToken = r.PostForm.Get("refresh_token")
		writeToken(t, w, newAccess, "rt_rotated", 900, "openid")
	}))
	defer srv.Close()

	h.seed(map[string]string{
		credstore.KeyAccessToken:  "old-access",
		credstore.KeyRefreshToken: "rt_old",
		credstore.KeyExpiresAt:    h.clock.Now().Add(-time.Hour).Format(time.RFC3339),
		credstore.KeyAPIBaseURL:   srv.URL,
		credstore.KeySubject:      "dev@example.com",
		credstore.KeyScopes:       "openid",
	})

	if code := h.run("auth", "refresh", "--json"); code != 0 {
		t.Fatalf("exit = %d, stderr=%s", code, h.stderr.String())
	}
	if gotRefreshToken != "rt_old" {
		t.Fatalf("refresh token sent = %q", gotRefreshToken)
	}
	if got := h.credential(credstore.KeyAccessToken); got != newAccess {
		t.Fatalf("stored access = %q", got)
	}
	if got := h.credential(credstore.KeyRefreshToken); got != "rt_rotated" {
		t.Fatalf("stored refresh = %q", got)
	}
	if out := h.output(); strings.Contains(out, "rt_rotated") || strings.Contains(out, newAccess) {
		t.Fatalf("rotation leaked a token: %q", out)
	}
}

func TestAuthRefreshRejectsRevokedSessionAndClearsIt(t *testing.T) {
	h := newHarness(t)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusBadRequest)
		_, _ = w.Write([]byte(`{"detail":{"error":"invalid_grant","error_description":"Token has been revoked"}}`))
	}))
	defer srv.Close()

	h.seed(map[string]string{
		credstore.KeyAccessToken:  "old-access",
		credstore.KeyRefreshToken: "rt_revoked",
		credstore.KeyAPIBaseURL:   srv.URL,
	})

	if code := h.run("auth", "refresh", "--api-url", srv.URL); code != int(exitcode.ConfigurationError) {
		t.Fatalf("exit = %d, stderr=%s", code, h.stderr.String())
	}
	if _, err := h.store().Get(context.Background(), credstore.KeyRefreshToken); err != credstore.ErrNotFound {
		t.Fatalf("dead session must be cleared, got %v", err)
	}
	if !strings.Contains(h.stderr.String(), "workflo auth login") {
		t.Fatalf("stderr = %q", h.stderr.String())
	}
}

func TestTokenSourceIsSingleFlightAndRefreshesNearExpiry(t *testing.T) {
	h := newHarness(t)
	access := unsignedJWT("dev@example.com", "user-1", h.clock.Now().Add(time.Hour))
	var mu sync.Mutex
	refreshCalls := 0
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mu.Lock()
		refreshCalls++
		mu.Unlock()
		if err := r.ParseForm(); err != nil {
			t.Fatalf("ParseForm: %v", err)
		}
		if got := r.PostForm.Get("refresh_token"); got != "rt_old" {
			t.Errorf("refresh_token = %q", got)
		}
		writeToken(t, w, access, "rt_new", 900, "openid")
	}))
	defer srv.Close()

	// 30 seconds left is inside the 60-second refresh skew.
	h.seed(map[string]string{
		credstore.KeyAccessToken:  "old-access",
		credstore.KeyRefreshToken: "rt_old",
		credstore.KeyExpiresAt:    h.clock.Now().Add(30 * time.Second).Format(time.RFC3339),
		credstore.KeyAPIBaseURL:   srv.URL,
	})

	client, err := h.app.oauthClient(srv.URL)
	if err != nil {
		t.Fatalf("oauthClient: %v", err)
	}
	source := newTokenSource(h.store(), client, h.clock.Now)

	const callers = 8
	var wg sync.WaitGroup
	results := make([]string, callers)
	errs := make([]error, callers)
	for i := 0; i < callers; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			results[i], errs[i] = source.Token(context.Background())
		}(i)
	}
	wg.Wait()

	for i := range errs {
		if errs[i] != nil {
			t.Fatalf("caller %d: %v", i, errs[i])
		}
		if results[i] != access {
			t.Fatalf("caller %d got %q", i, results[i])
		}
	}
	if refreshCalls != 1 {
		t.Fatalf("refresh calls = %d, want 1 (rotation is serialized)", refreshCalls)
	}
	if h.credential(credstore.KeyRefreshToken) != "rt_new" {
		t.Fatal("rotated refresh token was not persisted")
	}
}

func TestTokenSourceReportsNotLoggedIn(t *testing.T) {
	h := newHarness(t)
	client, err := h.app.oauthClient("http://127.0.0.1:1")
	if err != nil {
		t.Fatalf("oauthClient: %v", err)
	}
	source := newTokenSource(h.store(), client, h.clock.Now)
	if _, err := source.Token(context.Background()); err == nil {
		t.Fatal("expected an authentication error")
	} else if !strings.Contains(err.Error(), "not logged in") {
		t.Fatalf("err = %v", err)
	}
}

func TestAuthLogoutRevokesServerSideThenClearsLocalState(t *testing.T) {
	h := newHarness(t)
	var mu sync.Mutex
	var gotToken, gotHint string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/v1/auth/token/revoke" {
			t.Errorf("unexpected path %q", r.URL.Path)
		}
		if err := r.ParseForm(); err != nil {
			t.Fatalf("ParseForm: %v", err)
		}
		mu.Lock()
		gotToken = r.PostForm.Get("token")
		gotHint = r.PostForm.Get("token_type_hint")
		mu.Unlock()
		_ = json.NewEncoder(w).Encode(map[string]bool{"revoked": true})
	}))
	defer srv.Close()

	h.seed(map[string]string{
		credstore.KeyAccessToken:  "access_1",
		credstore.KeyRefreshToken: "rt_1",
		credstore.KeyAPIBaseURL:   srv.URL,
		credstore.KeySubject:      "dev@example.com",
	})

	if code := h.run("auth", "logout", "--json"); code != 0 {
		t.Fatalf("exit = %d, stderr=%s", code, h.stderr.String())
	}
	var result struct {
		LoggedOut bool   `json:"logged_out"`
		Remote    string `json:"remote"`
	}
	if err := json.Unmarshal(h.stdout.Bytes(), &result); err != nil {
		t.Fatalf("invalid JSON: %v", err)
	}
	if !result.LoggedOut || result.Remote != "revoked" {
		t.Fatalf("result = %+v", result)
	}
	if gotToken != "rt_1" || gotHint != oauth.TokenHintRefresh {
		t.Fatalf("revocation request = token %q hint %q", gotToken, gotHint)
	}
	for _, key := range []string{credstore.KeyAccessToken, credstore.KeyRefreshToken, credstore.KeySubject} {
		if _, err := h.store().Get(context.Background(), key); err != credstore.ErrNotFound {
			t.Fatalf("%s still stored after logout: %v", key, err)
		}
	}
}

func TestAuthLogoutClearsLocallyWhenRevocationFails(t *testing.T) {
	h := newHarness(t)
	unreachable := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {}))
	base := unreachable.URL
	unreachable.Close()

	h.seed(map[string]string{
		credstore.KeyAccessToken:  "access_1",
		credstore.KeyRefreshToken: "rt_1",
		credstore.KeyAPIBaseURL:   base,
	})

	if code := h.run("auth", "logout"); code != int(exitcode.InfrastructureError) {
		t.Fatalf("exit = %d, stderr=%s", code, h.stderr.String())
	}
	if _, err := h.store().Get(context.Background(), credstore.KeyRefreshToken); err != credstore.ErrNotFound {
		t.Fatal("local credentials must be removed even when revocation fails")
	}
	if !strings.Contains(h.stderr.String(), "revocation failed") {
		t.Fatalf("stderr = %q", h.stderr.String())
	}
}

func TestAuthStatusReportsExpiryAndRefreshPresence(t *testing.T) {
	h := newHarness(t)
	access := unsignedJWT("dev@example.com", "user-1", h.clock.Now().Add(time.Hour))
	h.seed(map[string]string{
		credstore.KeyAccessToken:  access,
		credstore.KeyRefreshToken: "rt_1",
		credstore.KeyExpiresAt:    h.clock.Now().Add(time.Hour).Format(time.RFC3339),
		credstore.KeySubject:      "dev@example.com",
	})

	if code := h.run("auth", "status", "--json"); code != 0 {
		t.Fatalf("exit = %d, stderr=%s", code, h.stderr.String())
	}
	var status authStatus
	if err := json.Unmarshal(h.stdout.Bytes(), &status); err != nil {
		t.Fatalf("invalid JSON: %v", err)
	}
	if !status.Authenticated || !status.HasRefreshToken || status.Email != "dev@example.com" {
		t.Fatalf("status = %+v", status)
	}
	if strings.Contains(h.output(), access) {
		t.Fatal("status printed the access token")
	}
}

// rotatingAuthServer enforces the server contract the CLI depends on: every
// refresh consumes the presented refresh token and issues a NEW one; replaying
// a consumed token is invalid_grant. It exists so token uniqueness and replay
// rejection are asserted as behavior, not assumed from a static fixture.
type rotatingAuthServer struct {
	t      *testing.T
	mu     sync.Mutex
	active string
	seq    int
	used   map[string]bool
}

func newRotatingAuthServer(t *testing.T) *rotatingAuthServer {
	t.Helper()
	return &rotatingAuthServer{t: t, used: map[string]bool{}}
}

func (s *rotatingAuthServer) issueLocked() (access, refresh string) {
	s.seq++
	access = fmt.Sprintf("access_%d", s.seq)
	refresh = fmt.Sprintf("rt_%d", s.seq)
	s.active = refresh
	return access, refresh
}

func (s *rotatingAuthServer) handler() http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if err := r.ParseForm(); err != nil {
			s.t.Errorf("ParseForm: %v", err)
		}
		switch r.URL.Path {
		case "/v1/auth/device/code":
			_ = json.NewEncoder(w).Encode(oauth.DeviceCode{
				DeviceCode:              "dc_rotation",
				UserCode:                "ROTA-TION",
				VerificationURI:         "http://control-plane.test/device",
				VerificationURIComplete: "http://control-plane.test/device?user_code=ROTA-TION",
				ExpiresIn:               1800,
				Interval:                1,
			})
		case "/v1/auth/device/token":
			s.mu.Lock()
			access, refresh := s.issueLocked()
			s.mu.Unlock()
			writeToken(s.t, w, access, refresh, 900, "openid")
		case "/v1/auth/token/refresh":
			token := r.PostForm.Get("refresh_token")
			s.mu.Lock()
			if token == "" || token != s.active || s.used[token] {
				s.mu.Unlock()
				w.WriteHeader(http.StatusBadRequest)
				_, _ = w.Write([]byte(`{"detail":{"error":"invalid_grant","error_description":"refresh token already used"}}`))
				return
			}
			s.used[token] = true
			access, refresh := s.issueLocked()
			s.mu.Unlock()
			writeToken(s.t, w, access, refresh, 900, "openid")
		default:
			s.t.Errorf("unexpected path %q", r.URL.Path)
			w.WriteHeader(http.StatusNotFound)
		}
	})
}

// TestRefreshRotationTokensAreUniqueAndReplaysRejected covers DS03-F1 without
// changing the auth contract: refresh tokens must rotate into distinct
// credentials, and the consumed token must never be accepted again. Access
// tokens are intentionally not asserted to be unique here — they are valid
// until expiry and the server makes no immediate-invalidation promise.
func TestRefreshRotationTokensAreUniqueAndReplaysRejected(t *testing.T) {
	h := newHarness(t)
	srv := httptest.NewServer(newRotatingAuthServer(t).handler())
	defer srv.Close()

	if code := h.run("auth", "login", "--api-url", srv.URL, "--no-browser"); code != 0 {
		t.Fatalf("login exit = %d, stderr=%s", code, h.stderr.String())
	}
	rt1 := h.credential(credstore.KeyRefreshToken)
	if rt1 == "" {
		t.Fatal("login stored no refresh token")
	}

	h.clock.Advance(2 * time.Second)
	if code := h.run("auth", "refresh", "--json"); code != 0 {
		t.Fatalf("first refresh exit = %d, stderr=%s", code, h.stderr.String())
	}
	rt2 := h.credential(credstore.KeyRefreshToken)
	if rt2 == rt1 {
		t.Fatalf("first rotation reused the refresh token %q", rt1)
	}

	h.clock.Advance(2 * time.Second)
	if code := h.run("auth", "refresh", "--json"); code != 0 {
		t.Fatalf("second refresh exit = %d, stderr=%s", code, h.stderr.String())
	}
	rt3 := h.credential(credstore.KeyRefreshToken)
	if rt3 == rt2 {
		t.Fatalf("second rotation reused the refresh token %q", rt2)
	}

	// Replay the first, already-consumed refresh token. The server must reject
	// it and the CLI must clear the dead session instead of reporting success.
	h.seed(map[string]string{
		credstore.KeyAccessToken:  "access_stale",
		credstore.KeyRefreshToken: rt1,
		credstore.KeyAPIBaseURL:   srv.URL,
	})
	if code := h.run("auth", "refresh"); code != int(exitcode.ConfigurationError) {
		t.Fatalf("replayed refresh exit = %d, stderr=%s", code, h.stderr.String())
	}
	if _, err := h.store().Get(context.Background(), credstore.KeyRefreshToken); err != credstore.ErrNotFound {
		t.Fatalf("replayed session must be cleared, got %v", err)
	}
	if !strings.Contains(h.stderr.String(), "invalid_grant") {
		t.Fatalf("stderr = %q", h.stderr.String())
	}

	// The rejected replay must not have consumed the live token: the current
	// chain still rotates into another distinct refresh token.
	h.seed(map[string]string{
		credstore.KeyAccessToken:  "access_live",
		credstore.KeyRefreshToken: rt3,
		credstore.KeyAPIBaseURL:   srv.URL,
	})
	h.clock.Advance(2 * time.Second)
	if code := h.run("auth", "refresh", "--json"); code != 0 {
		t.Fatalf("live-chain refresh exit = %d, stderr=%s", code, h.stderr.String())
	}
	if rt4 := h.credential(credstore.KeyRefreshToken); rt4 == rt3 || rt4 == rt1 {
		t.Fatalf("live-chain rotation = %q, want a fresh token", rt4)
	}
}
