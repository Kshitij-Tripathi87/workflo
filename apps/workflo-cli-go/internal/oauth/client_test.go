package oauth

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"testing"
	"time"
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

func newTestClient(t *testing.T, url string, clock *fakeClock) *Client {
	t.Helper()
	c, err := New(Config{BaseURL: url, Now: clock.Now, Sleep: clock.Sleep})
	if err != nil {
		t.Fatalf("New: %v", err)
	}
	return c
}

func mustForm(t *testing.T, r *http.Request, key string) string {
	t.Helper()
	if err := r.ParseForm(); err != nil {
		t.Fatalf("ParseForm: %v", err)
	}
	return r.PostForm.Get(key)
}

func TestRequestDeviceCodeUsesFrozenFormContract(t *testing.T) {
	var gotPath, gotClientID, gotScope, gotContentType string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotPath = r.URL.Path
		gotContentType = r.Header.Get("Content-Type")
		gotClientID = mustForm(t, r, "client_id")
		gotScope = mustForm(t, r, "scope")
		_ = json.NewEncoder(w).Encode(DeviceCode{
			DeviceCode:              "dc_1",
			UserCode:                "ABCD-EFGH",
			VerificationURI:         "http://cp/device",
			VerificationURIComplete: "http://cp/device?user_code=ABCD-EFGH",
			ExpiresIn:               1800,
			Interval:                5,
		})
	}))
	defer srv.Close()

	dc, err := newTestClient(t, srv.URL, newFakeClock()).RequestDeviceCode(context.Background())
	if err != nil {
		t.Fatalf("RequestDeviceCode: %v", err)
	}
	if gotPath != "/v1/auth/device/code" {
		t.Fatalf("path = %q", gotPath)
	}
	if !strings.HasPrefix(gotContentType, "application/x-www-form-urlencoded") {
		t.Fatalf("content type = %q", gotContentType)
	}
	if gotClientID != WorkfloClientID {
		t.Fatalf("client_id = %q", gotClientID)
	}
	if gotScope != "" {
		t.Fatalf("CLI must not request scopes the server did not grant: %q", gotScope)
	}
	if dc.UserCode != "ABCD-EFGH" || dc.Interval != 5 || dc.ExpiresIn != 1800 {
		t.Fatalf("device code = %+v", dc)
	}
}

func TestPollHonorsPendingSlowDownAndSuccess(t *testing.T) {
	var mu sync.Mutex
	var sleeps []time.Duration
	var polls int
	clock := newFakeClock()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/v1/auth/device/token" {
			t.Errorf("unexpected path %q", r.URL.Path)
		}
		if got := mustForm(t, r, "grant_type"); got != DeviceGrantType {
			t.Errorf("grant_type = %q", got)
		}
		if got := mustForm(t, r, "device_code"); got != "dc_1" {
			t.Errorf("device_code = %q", got)
		}
		if got := mustForm(t, r, "client_id"); got != WorkfloClientID {
			t.Errorf("client_id = %q", got)
		}
		mu.Lock()
		polls++
		n := polls
		mu.Unlock()
		switch n {
		case 1:
			w.WriteHeader(http.StatusBadRequest)
			_, _ = w.Write([]byte(`{"detail":{"error":"authorization_pending","error_description":"waiting"}}`))
		case 2:
			w.WriteHeader(http.StatusBadRequest)
			_, _ = w.Write([]byte(`{"detail":{"error":"slow_down","error_description":"too fast"}}`))
		default:
			_ = json.NewEncoder(w).Encode(Token{
				AccessToken:  "access_1",
				TokenType:    "Bearer",
				ExpiresIn:    900,
				RefreshToken: "refresh_1",
				Scope:        "openid",
			})
		}
	}))
	defer srv.Close()

	client := newTestClient(t, srv.URL, clock)
	client.sleep = func(_ context.Context, d time.Duration) error {
		mu.Lock()
		sleeps = append(sleeps, d)
		mu.Unlock()
		return clock.Sleep(context.Background(), d)
	}

	tok, err := client.PollForToken(context.Background(), DeviceCode{
		DeviceCode: "dc_1", ExpiresIn: 60, Interval: 1,
	})
	if err != nil {
		t.Fatalf("PollForToken: %v", err)
	}
	if tok.AccessToken != "access_1" || tok.RefreshToken != "refresh_1" {
		t.Fatalf("token = %+v", tok)
	}
	if len(sleeps) != 3 {
		t.Fatalf("sleeps = %v", sleeps)
	}
	// RFC 8628 §3.5: slow_down raises the interval by five seconds for the
	// *following* poll, so the third wait is six seconds, not eleven.
	if sleeps[0] != time.Second || sleeps[1] != time.Second || sleeps[2] != 6*time.Second {
		t.Fatalf("slow_down must raise the next interval by five seconds: %v", sleeps)
	}
}

func TestPollStopsAtDeviceCodeDeadline(t *testing.T) {
	var polls int
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		polls++
		w.WriteHeader(http.StatusBadRequest)
		_, _ = w.Write([]byte(`{"detail":{"error":"authorization_pending","error_description":"waiting"}}`))
	}))
	defer srv.Close()

	_, err := newTestClient(t, srv.URL, newFakeClock()).PollForToken(context.Background(), DeviceCode{
		DeviceCode: "dc_1", ExpiresIn: 1, Interval: 10,
	})
	if !IsCode(err, "expired_token") {
		t.Fatalf("err = %v, want expired_token", err)
	}
	if polls > 1 {
		t.Fatalf("polled %d times past the deadline", polls)
	}
}

func TestPollDoesNotRetryAccessDenied(t *testing.T) {
	var polls int
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		polls++
		w.WriteHeader(http.StatusBadRequest)
		_, _ = w.Write([]byte(`{"detail":{"error":"access_denied","error_description":"user denied"}}`))
	}))
	defer srv.Close()

	_, err := newTestClient(t, srv.URL, newFakeClock()).PollForToken(context.Background(), DeviceCode{
		DeviceCode: "dc_1", ExpiresIn: 600, Interval: 1,
	})
	if !IsCode(err, "access_denied") {
		t.Fatalf("err = %v", err)
	}
	if polls != 1 {
		t.Fatalf("access_denied must be terminal, polled %d times", polls)
	}
}

func TestPollHonorsCallerCancellation(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusBadRequest)
		_, _ = w.Write([]byte(`{"detail":{"error":"authorization_pending"}}`))
	}))
	defer srv.Close()

	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	_, err := newTestClient(t, srv.URL, newFakeClock()).PollForToken(ctx, DeviceCode{
		DeviceCode: "dc_1", ExpiresIn: 600, Interval: 1,
	})
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("err = %v, want context.Canceled", err)
	}
}

func TestRefreshAndRevokeWireContract(t *testing.T) {
	var refreshForm map[string]string
	var revokeForm map[string]string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if err := r.ParseForm(); err != nil {
			t.Fatalf("ParseForm: %v", err)
		}
		switch r.URL.Path {
		case "/v1/auth/token/refresh":
			refreshForm = map[string]string{
				"grant_type":    r.PostForm.Get("grant_type"),
				"refresh_token": r.PostForm.Get("refresh_token"),
				"client_id":     r.PostForm.Get("client_id"),
			}
			_ = json.NewEncoder(w).Encode(Token{
				AccessToken: "access_2", RefreshToken: "refresh_2", ExpiresIn: 900, Scope: "openid",
			})
		case "/v1/auth/token/revoke":
			revokeForm = map[string]string{
				"token":           r.PostForm.Get("token"),
				"token_type_hint": r.PostForm.Get("token_type_hint"),
				"client_id":       r.PostForm.Get("client_id"),
			}
			_ = json.NewEncoder(w).Encode(map[string]bool{"revoked": true})
		default:
			t.Errorf("unexpected path %q", r.URL.Path)
		}
	}))
	defer srv.Close()

	client := newTestClient(t, srv.URL, newFakeClock())
	tok, err := client.Refresh(context.Background(), "refresh_1")
	if err != nil {
		t.Fatalf("Refresh: %v", err)
	}
	if tok.AccessToken != "access_2" || tok.RefreshToken != "refresh_2" {
		t.Fatalf("rotation = %+v", tok)
	}
	if refreshForm["grant_type"] != RefreshGrantType || refreshForm["refresh_token"] != "refresh_1" ||
		refreshForm["client_id"] != WorkfloClientID {
		t.Fatalf("refresh form = %v", refreshForm)
	}

	revoked, err := client.Revoke(context.Background(), "refresh_2", TokenHintRefresh)
	if err != nil {
		t.Fatalf("Revoke: %v", err)
	}
	if !revoked {
		t.Fatal("revoked = false")
	}
	if revokeForm["token"] != "refresh_2" || revokeForm["token_type_hint"] != "refresh_token" ||
		revokeForm["client_id"] != WorkfloClientID {
		t.Fatalf("revoke form = %v", revokeForm)
	}
}

func TestErrorDecodingUsesBothRealShapes(t *testing.T) {
	cases := []struct {
		name   string
		body   string
		status int
		code   string
	}{
		{"fastapi detail object", `{"detail":{"error":"invalid_grant","error_description":"bad"}}`, 400, "invalid_grant"},
		{"standard oauth body", `{"error":"expired_token","error_description":"expired"}`, 400, "expired_token"},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				w.WriteHeader(tc.status)
				_, _ = w.Write([]byte(tc.body))
			}))
			defer srv.Close()
			_, err := newTestClient(t, srv.URL, newFakeClock()).Refresh(context.Background(), "rt")
			var oe *Error
			if !errors.As(err, &oe) || oe.Code != tc.code {
				t.Fatalf("err = %v", err)
			}
		})
	}
}

func TestUnexpectedErrorBodyIsNeverEchoed(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusInternalServerError)
		_, _ = w.Write([]byte("<html>secret-body-and-internals</html>"))
	}))
	defer srv.Close()

	_, err := newTestClient(t, srv.URL, newFakeClock()).RequestDeviceCode(context.Background())
	if err == nil {
		t.Fatal("expected an error")
	}
	if strings.Contains(err.Error(), "secret-body-and-internals") {
		t.Fatalf("raw body leaked into the error: %v", err)
	}
	if !IsCode(err, "server_error") {
		t.Fatalf("code classification = %v", err)
	}
}

func TestMalformedSuccessBodyIsRejected(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write([]byte("not json"))
	}))
	defer srv.Close()

	_, err := newTestClient(t, srv.URL, newFakeClock()).RequestDeviceCode(context.Background())
	if !IsCode(err, "invalid_response") {
		t.Fatalf("err = %v", err)
	}
}

func TestClientRejectsCredentialedBaseURL(t *testing.T) {
	if _, err := New(Config{BaseURL: "http://user:pass@control-plane"}); err == nil {
		t.Fatal("a URL with userinfo must be rejected")
	}
}

func TestParseClaimsReadsIdentityForDisplay(t *testing.T) {
	payload := base64.RawURLEncoding.EncodeToString([]byte(`{"sub":"user-1","email":"dev@example.com","exp":1764556800}`))
	token := "header." + payload + ".signature"
	claims, ok := ParseClaims(token)
	if !ok {
		t.Fatal("claims not parsed")
	}
	if claims.Subject != "user-1" || claims.Email != "dev@example.com" {
		t.Fatalf("claims = %+v", claims)
	}
	if claims.ExpiresAt.IsZero() {
		t.Fatal("expiry not parsed")
	}
	if _, ok := ParseClaims("opaque-token"); ok {
		t.Fatal("opaque tokens have no claims")
	}
}
