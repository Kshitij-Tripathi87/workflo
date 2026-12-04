package auth

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/zalando/go-keyring"
)

func TestKeyringStorePersistsAndClearsSession(t *testing.T) {
	keyring.MockInit()
	store := NewKeyringStore()
	want := Session{BaseURL: "https://control.example", RefreshToken: "refresh-token-canary"}
	if err := store.Save(want); err != nil {
		t.Fatal(err)
	}
	got, found, err := store.Load()
	if err != nil || !found {
		t.Fatalf("Load() found=%v err=%v", found, err)
	}
	if got != want {
		t.Fatalf("Load()=%+v, want %+v", got, want)
	}
	if err := store.Clear(); err != nil {
		t.Fatal(err)
	}
	_, found, err = store.Load()
	if err != nil || found {
		t.Fatalf("after Clear(), found=%v err=%v", found, err)
	}
}

func TestKeyringStoreRejectsUnsafeOriginAndOversizedRefreshToken(t *testing.T) {
	keyring.MockInit()
	store := NewKeyringStore()
	for _, session := range []Session{
		{BaseURL: "http://control.example", RefreshToken: "refresh"},
		{BaseURL: "https://control.example", RefreshToken: strings.Repeat("x", 2401)},
	} {
		if err := store.Save(session); err == nil {
			t.Fatalf("Save(%+v) unexpectedly succeeded", session)
		}
	}
}

func TestKeyringStoreReplacesSessionWithoutLeavingOldActive(t *testing.T) {
	keyring.MockInit()
	store := NewKeyringStore()
	first := Session{BaseURL: "https://one.example", RefreshToken: "first-refresh"}
	second := Session{BaseURL: "https://two.example", RefreshToken: "second-refresh"}
	if err := store.Save(first); err != nil {
		t.Fatal(err)
	}
	if err := store.Save(second); err != nil {
		t.Fatal(err)
	}
	got, found, err := store.Load()
	if err != nil || !found || got != second {
		t.Fatalf("Load()=%+v found=%v err=%v, want second session", got, found, err)
	}
}

func TestRenewAccessTokenPersistsRotatedRefreshToken(t *testing.T) {
	keyring.MockInit()
	store := NewKeyringStore()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/oauth/token" || r.Method != http.MethodPost {
			http.NotFound(w, r)
			return
		}
		if err := r.ParseForm(); err != nil {
			t.Fatal(err)
		}
		if r.Form.Get("grant_type") != RefreshGrantType ||
			r.Form.Get("refresh_token") != "old-refresh" ||
			r.Form.Get("client_id") != "workflo_cli" {
			t.Errorf("unexpected form: %v", r.Form)
		}
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprint(w, `{"access_token":"access-token","refresh_token":"new-refresh","token_type":"Bearer","expires_in":900,"scope":"openid workflo:runs:create"}`)
	}))
	defer server.Close()
	if err := store.Save(Session{
		BaseURL: server.URL, RefreshToken: "old-refresh", AllowInsecure: true,
	}); err != nil {
		t.Fatal(err)
	}
	token, err := RenewAccessToken(context.Background(), store, "workflo_cli", []string{"openid", "workflo:runs:create"})
	if err != nil {
		t.Fatal(err)
	}
	if token.AccessToken != "access-token" {
		t.Fatal("access token was not returned to the caller")
	}
	session, found, err := store.Load()
	if err != nil || !found || session.RefreshToken != "new-refresh" {
		t.Fatalf("rotated session not persisted: %+v found=%v err=%v", session, found, err)
	}
}
