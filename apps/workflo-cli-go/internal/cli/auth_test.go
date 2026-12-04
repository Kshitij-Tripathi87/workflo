package cli

import (
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/zalando/go-keyring"
)

func TestNativeAuthDeviceLoginStatusAndLogout(t *testing.T) {
	keyring.MockInit()
	var pollCount atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "" || r.Header.Get("Cookie") != "" {
			t.Error("OAuth client sent ambient credentials")
		}
		if err := r.ParseForm(); err != nil && r.Method == http.MethodPost {
			t.Fatal(err)
		}
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/oauth/device/authorize":
			if r.Form.Get("client_id") != workfloOAuthClientID {
				t.Errorf("unexpected client id: %q", r.Form.Get("client_id"))
			}
			if r.Form.Get("scope") != strings.Join(workfloOAuthScopes, " ") {
				t.Errorf("unexpected scopes: %q", r.Form.Get("scope"))
			}
			fmt.Fprintf(w, `{"device_code":"device-code-secret","user_code":"ABCD-1234","verification_uri":%q,"verification_uri_complete":%q,"expires_in":600,"interval":1}`,
				"http://"+r.Host+"/device", "http://"+r.Host+"/device?user_code=ABCD-1234")
		case "/oauth/token":
			pollCount.Add(1)
			if r.Form.Get("device_code") != "device-code-secret" ||
				r.Form.Get("grant_type") != "urn:ietf:params:oauth:grant-type:device_code" {
				t.Errorf("unexpected token form: %v", r.Form)
			}
			fmt.Fprintf(w, `{"access_token":"access-token-secret","refresh_token":"refresh-token-secret","token_type":"Bearer","expires_in":900,"scope":%q}`, strings.Join(workfloOAuthScopes, " "))
		case "/oauth/revoke":
			if r.Form.Get("token") != "refresh-token-secret" || r.Form.Get("token_type_hint") != "refresh_token" {
				t.Errorf("unexpected revoke form: %v", r.Form)
			}
			fmt.Fprint(w, `{"revoked":true}`)
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()

	loginCode, loginOut, loginErr := invoke(
		"auth", "login", "--base-url", server.URL,
		"--allow-insecure-loopback", "--no-browser",
	)
	if loginCode != 0 || loginErr != "" {
		t.Fatalf("login code=%d stdout=%q stderr=%q", loginCode, loginOut, loginErr)
	}
	if !strings.Contains(loginOut, "ABCD-1234") || !strings.Contains(loginOut, "Authenticated.") {
		t.Fatalf("login output missing expected user-facing status: %q", loginOut)
	}
	for _, secret := range []string{"device-code-secret", "access-token-secret", "refresh-token-secret"} {
		if strings.Contains(loginOut+loginErr, secret) {
			t.Fatalf("authentication secret leaked in output: %q", secret)
		}
	}
	if got := pollCount.Load(); got != 1 {
		t.Fatalf("got %d device token polls, want 1", got)
	}

	statusCode, statusOut, statusErr := invoke("auth", "status")
	if statusCode != 0 || statusErr != "" || !strings.Contains(statusOut, "local refresh credential found") {
		t.Fatalf("status code=%d stdout=%q stderr=%q", statusCode, statusOut, statusErr)
	}

	logoutCode, logoutOut, logoutErr := invoke("auth", "logout")
	if logoutCode != 0 || logoutErr != "" || !strings.Contains(logoutOut, "revoked") {
		t.Fatalf("logout code=%d stdout=%q stderr=%q", logoutCode, logoutOut, logoutErr)
	}

	statusCode, statusOut, statusErr = invoke("auth", "status")
	if statusCode != 0 || statusErr != "" || !strings.Contains(statusOut, "Not authenticated") {
		t.Fatalf("post-logout status code=%d stdout=%q stderr=%q", statusCode, statusOut, statusErr)
	}
}

func TestNativeAuthRequiresExplicitInsecureLoopbackOptIn(t *testing.T) {
	code, out, errOut := invoke(
		"auth", "login", "--base-url", "http://127.0.0.1:3001", "--no-browser",
	)
	if code != ConfigurationError || out != "" || !strings.Contains(errOut, "invalid control-plane origin") {
		t.Fatalf("code=%d stdout=%q stderr=%q", code, out, errOut)
	}
}

func TestNativeAuthRejectsRemoteHTTP(t *testing.T) {
	code, out, errOut := invoke(
		"auth", "login", "--base-url", "http://control.example", "--allow-insecure-loopback", "--no-browser",
	)
	if code != ConfigurationError || out != "" || !strings.Contains(errOut, "invalid control-plane origin") {
		t.Fatalf("code=%d stdout=%q stderr=%q", code, out, errOut)
	}
}

func TestNativeAuthStatusWithoutSession(t *testing.T) {
	keyring.MockInit()
	code, out, errOut := invoke("auth", "status")
	if code != 0 || errOut != "" || !strings.Contains(out, "Not authenticated") {
		t.Fatalf("code=%d stdout=%q stderr=%q", code, out, errOut)
	}
}

func TestNativeAuthRejectsUnknownAndDuplicateFlags(t *testing.T) {
	for _, args := range [][]string{
		{"auth", "login", "--unknown"},
		{"auth", "login", "--base-url"},
		{"auth", "login", "--base-url", "https://one.example", "--base-url", "https://two.example"},
		{"auth", "status", "extra"},
		{"auth", "logout", "extra"},
		{"auth", "unknown"},
	} {
		code, out, errOut := invoke(args...)
		if code == 0 || out != "" || errOut == "" {
			t.Errorf("args=%v code=%d stdout=%q stderr=%q", args, code, out, errOut)
		}
	}
}
