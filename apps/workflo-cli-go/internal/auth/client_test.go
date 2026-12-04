package auth

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

var testScopes = []string{"openid", "workflo:runs:create"}

func newTestClient(t *testing.T, server *httptest.Server) *Client {
	t.Helper()
	client, err := NewClient(server.URL, true)
	if err != nil {
		t.Fatal(err)
	}
	client.wait = func(context.Context, time.Duration) error { return nil }
	t.Cleanup(client.Close)
	return client
}

func TestParseOriginFailsClosed(t *testing.T) {
	tests := []struct {
		name      string
		raw       string
		allowHTTP bool
		ok        bool
	}{
		{"https origin", "https://control.example", false, true},
		{"explicit loopback HTTP", "http://127.0.0.1:3001", true, true},
		{"HTTP without opt-in", "http://127.0.0.1:3001", false, false},
		{"localhost is not numeric loopback", "http://localhost:3001", true, false},
		{"remote HTTP", "http://control.example", true, false},
		{"userinfo", "https://user:pass@control.example", false, false},
		{"query", "https://control.example?token=x", false, false},
		{"fragment", "https://control.example/#secret", false, false},
		{"path", "https://control.example/prefix", false, false},
		{"invalid scheme", "file:///tmp", false, false},
		{"invalid port", "https://control.example:invalid", false, false},
		{"empty host", "https://", false, false},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			_, err := parseOrigin(tc.raw, tc.allowHTTP)
			if (err == nil) != tc.ok {
				t.Fatalf("parseOrigin(%q) error=%v, want ok=%v", tc.raw, err, tc.ok)
			}
		})
	}
}

func TestDeviceFlowHandlesPendingAndSlowDown(t *testing.T) {
	var tokenCalls atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "" || r.Header.Get("Cookie") != "" {
			t.Error("OAuth request unexpectedly carried ambient credentials")
		}
		switch r.URL.Path {
		case "/oauth/device/authorize":
			if r.Method != http.MethodPost || r.Header.Get("Content-Type") != "application/x-www-form-urlencoded" {
				t.Errorf("unexpected device request: %s %s", r.Method, r.URL.Path)
			}
			if err := r.ParseForm(); err != nil {
				t.Fatal(err)
			}
			if r.Form.Get("client_id") != "workflo_cli" || r.Form.Get("scope") != strings.Join(testScopes, " ") {
				t.Errorf("unexpected authorization form: %v", r.Form)
			}
			w.Header().Set("Content-Type", "application/json")
			fmt.Fprintf(w, `{"device_code":"device-code-secret","user_code":"ABCD-1234","verification_uri":%q,"verification_uri_complete":%q,"expires_in":600,"interval":1}`,
				serverURL(r)+"/device", serverURL(r)+"/device?user_code=ABCD-1234")
		case "/oauth/token":
			call := tokenCalls.Add(1)
			if err := r.ParseForm(); err != nil {
				t.Fatal(err)
			}
			if r.Form.Get("grant_type") != DeviceGrantType ||
				r.Form.Get("device_code") != "device-code-secret" ||
				r.Form.Get("client_id") != "workflo_cli" {
				t.Errorf("unexpected token poll form: %v", r.Form)
			}
			w.Header().Set("Content-Type", "application/json")
			switch call {
			case 1:
				w.WriteHeader(http.StatusBadRequest)
				fmt.Fprint(w, `{"error":"authorization_pending","error_description":"still waiting"}`)
			case 2:
				w.WriteHeader(http.StatusTooManyRequests)
				fmt.Fprint(w, `{"error":"slow_down","error_description":"wait longer"}`)
			default:
				fmt.Fprintf(w, `{"access_token":"access-token-secret","refresh_token":"refresh-token-secret","token_type":"Bearer","expires_in":900,"scope":%q}`, strings.Join(testScopes, " "))
			}
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()

	client := newTestClient(t, server)
	device, err := client.RequestDeviceCode(context.Background(), "workflo_cli", testScopes)
	if err != nil {
		t.Fatal(err)
	}
	token, err := client.PollForToken(context.Background(), device, "workflo_cli", testScopes)
	if err != nil {
		t.Fatal(err)
	}
	if token.AccessToken != "access-token-secret" || token.RefreshToken != "refresh-token-secret" {
		t.Fatal("successful token response was not parsed")
	}
	if got := tokenCalls.Load(); got != 3 {
		t.Fatalf("got %d polls, want 3", got)
	}
}

func serverURL(r *http.Request) string {
	scheme := "http"
	if r.TLS != nil {
		scheme = "https"
	}
	return scheme + "://" + r.Host
}

func TestDeviceCodeRejectsCrossOriginVerificationURL(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprint(w, `{"device_code":"secret","user_code":"ABCD-1234","verification_uri":"https://attacker.example/device","verification_uri_complete":"https://attacker.example/device?user_code=ABCD-1234","expires_in":600,"interval":1}`)
	}))
	defer server.Close()
	client := newTestClient(t, server)
	_, err := client.RequestDeviceCode(context.Background(), "workflo_cli", testScopes)
	if !errors.Is(err, ErrInvalidResponse) {
		t.Fatalf("expected invalid response, got %v", err)
	}
}

func TestMalformedVerificationQueryRejected(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprintf(w, `{"device_code":"secret","user_code":"ABCD-1234","verification_uri":%q,"verification_uri_complete":%q,"expires_in":600,"interval":1}`,
			serverURL(r)+"/device", serverURL(r)+"/device?user_code=ABCD-1234&other=%zz")
	}))
	defer server.Close()
	client := newTestClient(t, server)
	_, err := client.RequestDeviceCode(context.Background(), "workflo_cli", testScopes)
	if !errors.Is(err, ErrInvalidResponse) {
		t.Fatalf("expected invalid response, got %v", err)
	}
}

func TestDeviceTTLIsBoundedBeforeDurationConversion(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprintf(w, `{"device_code":"secret","user_code":"ABCD-1234","verification_uri":%q,"verification_uri_complete":%q,"expires_in":9223372036,"interval":1}`,
			serverURL(r)+"/device", serverURL(r)+"/device?user_code=ABCD-1234")
	}))
	defer server.Close()
	client := newTestClient(t, server)
	_, err := client.RequestDeviceCode(context.Background(), "workflo_cli", testScopes)
	if !errors.Is(err, ErrInvalidResponse) {
		t.Fatalf("expected oversized TTL rejection, got %v", err)
	}
}

func TestOAuthErrorDescriptionIsNotSurfaced(t *testing.T) {
	const canary = "do-not-print-this-secret"
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusBadRequest)
		fmt.Fprintf(w, `{"error":"access_denied","error_description":%q}`, canary)
	}))
	defer server.Close()
	client := newTestClient(t, server)
	_, err := client.RequestDeviceCode(context.Background(), "workflo_cli", testScopes)
	if err == nil || strings.Contains(err.Error(), canary) {
		t.Fatalf("unexpected error or leaked server description: %v", err)
	}
}

func TestTokenRefreshAndRevocationUseExpectedForms(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "" {
			t.Error("OAuth endpoint received an unexpected Authorization header")
		}
		if err := r.ParseForm(); err != nil {
			t.Fatal(err)
		}
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/oauth/token":
			if r.Form.Get("grant_type") != RefreshGrantType ||
				r.Form.Get("refresh_token") != "old-refresh" ||
				r.Form.Get("client_id") != "workflo_cli" {
				t.Errorf("unexpected refresh form: %v", r.Form)
			}
			fmt.Fprintf(w, `{"access_token":"new-access","refresh_token":"new-refresh","token_type":"Bearer","expires_in":900,"scope":%q}`, strings.Join(testScopes, " "))
		case "/oauth/revoke":
			if r.Form.Get("token") != "new-refresh" ||
				r.Form.Get("token_type_hint") != "refresh_token" ||
				r.Form.Get("client_id") != "workflo_cli" {
				t.Errorf("unexpected revoke form: %v", r.Form)
			}
			_, _ = w.Write([]byte(`{"revoked":true}`))
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()
	client := newTestClient(t, server)
	token, err := client.RefreshToken(context.Background(), "old-refresh", "workflo_cli", testScopes)
	if err != nil {
		t.Fatal(err)
	}
	if token.RefreshToken != "new-refresh" {
		t.Fatal("rotated refresh token was not returned")
	}
	if err := client.RevokeToken(context.Background(), token.RefreshToken, "workflo_cli"); err != nil {
		t.Fatal(err)
	}
}

func TestRedirectIsNotFollowed(t *testing.T) {
	var targetCalls atomic.Int32
	target := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		targetCalls.Add(1)
	}))
	defer target.Close()
	redirect := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, target.URL, http.StatusFound)
	}))
	defer redirect.Close()
	client := newTestClient(t, redirect)
	_, err := client.RequestDeviceCode(context.Background(), "workflo_cli", testScopes)
	if err == nil {
		t.Fatal("redirect response unexpectedly succeeded")
	}
	if targetCalls.Load() != 0 {
		t.Fatal("OAuth client followed a redirect")
	}
}

func TestOversizedOAuthResponseRejected(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(strings.Repeat("x", maxResponseBytes+10)))
	}))
	defer server.Close()
	client := newTestClient(t, server)
	_, err := client.RequestDeviceCode(context.Background(), "workflo_cli", testScopes)
	if !errors.Is(err, ErrInvalidResponse) {
		t.Fatalf("expected response size failure, got %v", err)
	}
}

func TestCancelledPollStopsBeforeNetworkRequest(t *testing.T) {
	var calls atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
	}))
	defer server.Close()
	client := newTestClient(t, server)
	client.wait = waitContext
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	_, err := client.PollForToken(ctx, DeviceCode{
		DeviceCode: "device",
		UserCode:   "ABCD-1234",
		ExpiresAt:  time.Now().Add(time.Minute),
		Interval:   time.Second,
	}, "workflo_cli", testScopes)
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("expected context cancellation, got %v", err)
	}
	if calls.Load() != 0 {
		t.Fatal("cancelled poll made a network request")
	}
}

func TestTokenResponseRequiresAllRequestedScopesAndBoundedExpiry(t *testing.T) {
	body, _ := json.Marshal(map[string]any{
		"access_token":  "access",
		"refresh_token": "refresh",
		"token_type":    "Bearer",
		"expires_in":    900,
		"scope":         "openid",
	})
	if _, err := parseTokenResponse(body, testScopes); !errors.Is(err, ErrInvalidResponse) {
		t.Fatalf("expected missing scope rejection, got %v", err)
	}
	body, _ = json.Marshal(map[string]any{
		"access_token":  "access",
		"refresh_token": "refresh",
		"token_type":    "Bearer",
		"expires_in":    900,
		"scope":         "openid workflo:runs:create admin",
	})
	if _, err := parseTokenResponse(body, testScopes); !errors.Is(err, ErrInvalidResponse) {
		t.Fatalf("expected unrequested scope rejection, got %v", err)
	}
	body, _ = json.Marshal(map[string]any{
		"access_token":  "access",
		"refresh_token": "refresh",
		"token_type":    "Bearer",
		"expires_in":    900,
		"scope":         "openid openid workflo:runs:create",
	})
	if _, err := parseTokenResponse(body, testScopes); !errors.Is(err, ErrInvalidResponse) {
		t.Fatalf("expected duplicate scope rejection, got %v", err)
	}
	body, _ = json.Marshal(map[string]any{
		"access_token":  "access",
		"refresh_token": "refresh",
		"token_type":    "Bearer",
		"expires_in":    9223372036,
		"scope":         strings.Join(testScopes, " "),
	})
	if _, err := parseTokenResponse(body, testScopes); !errors.Is(err, ErrInvalidResponse) {
		t.Fatalf("expected oversized expiry rejection, got %v", err)
	}
}
