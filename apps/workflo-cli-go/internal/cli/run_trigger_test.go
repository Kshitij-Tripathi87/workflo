package cli

import (
	"encoding/json"
	"fmt"
	"github.com/Kshitij-Tripathi87/workflo/apps/workflo-cli-go/internal/auth"
	"github.com/zalando/go-keyring"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

const orgID = "11111111-1111-4111-8111-111111111111"
const projectID = "22222222-2222-4222-8222-222222222222"
const poolID = "33333333-3333-4333-8333-333333333333"
const runID = "44444444-4444-4444-8444-444444444444"
const attemptID = "55555555-5555-4555-8555-555555555555"
const idemKey = "66666666-6666-4666-8666-666666666666"

func TestRunTriggerRefreshesAndAdmitsWithPinnedPolicy(t *testing.T) {
	keyring.MockInit()
	policy := map[string]any{"schema_version": "2", "repository": "acme/repo", "profile": "python-pytest@1.0.0", "image": "sha256:" + strings.Repeat("a", 64), "pool": poolID, "queue_limit": json.Number("20"), "timeout_seconds": json.Number("300")}
	digest, err := canonicalDigest(policy)
	if err != nil {
		t.Fatal(err)
	}
	posts := 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/oauth/token":
			_ = r.ParseForm()
			w.Header().Set("Content-Type", "application/json")
			fmt.Fprintf(w, `{"access_token":"access-test","refresh_token":"new-refresh","token_type":"Bearer","expires_in":900,"scope":%q}`, strings.Join(workfloOAuthScopes, " "))
		case "/v2/projects/" + projectID + "/policy":
			if r.Header.Get("Authorization") != "Bearer access-test" || r.URL.Query().Get("org") != orgID {
				t.Error("policy GET missing auth/scope")
			}
			w.Header().Set("Content-Type", "application/json")
			_ = json.NewEncoder(w).Encode(map[string]any{"digest": digest, "policy": policy})
		case "/v2/runs":
			posts++
			if r.Header.Get("Authorization") != "Bearer access-test" || r.Header.Get("Idempotency-Key") != idemKey {
				t.Error("admission missing auth/idempotency")
			}
			var body triggerAdmission
			_ = json.NewDecoder(r.Body).Decode(&body)
			if body.Repository != "acme/repo" || body.ProjectID != projectID || body.PolicyDigest != digest {
				t.Errorf("bad body: %+v", body)
			}
			w.Header().Set("Content-Type", "application/json")
			w.WriteHeader(201)
			_ = json.NewEncoder(w).Encode(admissionResult{RunID: runID, AttemptID: attemptID, State: "ADMITTED"})
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()
	store := auth.NewKeyringStore()
	if err := store.Save(auth.Session{BaseURL: server.URL, RefreshToken: "old-refresh", AllowInsecure: true}); err != nil {
		t.Fatal(err)
	}
	code, out, e := invoke("run", "trigger", "--org", orgID, "--project", projectID, "--repo", "https://github.com/acme/repo", "--ref", fullSHA, "--key", idemKey, "--json")
	if code != 0 || e != "" {
		t.Fatalf("code=%d out=%q err=%q", code, out, e)
	}
	var result admissionResult
	if err := json.Unmarshal([]byte(out), &result); err != nil {
		t.Fatal(err)
	}
	if result.RunID != runID || result.State != "ADMITTED" || posts != 1 {
		t.Fatalf("%+v posts=%d", result, posts)
	}
	saved, found, err := store.Load()
	if err != nil || !found || saved.RefreshToken != "new-refresh" {
		t.Fatal("rotated refresh not saved")
	}
}
func TestRunTriggerRejectsInvalidArgsBeforeLogin(t *testing.T) {
	code, out, e := invoke("run", "trigger", "--org", "bad", "--project", projectID, "--repo", "https://github.com/acme/repo", "--ref", fullSHA, "--key", idemKey)
	if code != ConfigurationError || out != "" || e == "" {
		t.Fatalf("code=%d out=%q err=%q", code, out, e)
	}
}
