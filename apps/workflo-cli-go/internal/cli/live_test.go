package cli

import (
	"bytes"
	"crypto/ed25519"
	"crypto/sha256"
	"crypto/x509"
	"encoding/base64"
	"encoding/json"
	"encoding/pem"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/Kshitij-Tripathi87/workflo/apps/workflo-cli-go/internal/auth"
	"github.com/zalando/go-keyring"
)

const fixtureRun = "run_0123456789abcdef0123456789abcdef"
const fixtureAttempt = "att_0123456789abcdef0123456789abcdef"

func fixtureReceipt(t *testing.T) ([]byte, []byte) {
	t.Helper()
	public, private, err := ed25519.GenerateKey(nil)
	if err != nil {
		t.Fatal(err)
	}
	fingerprint := fmt.Sprintf("sha256:%x", sha256.Sum256(public))
	body, err := json.Marshal(map[string]any{"receipt_version": 5, "run_id": fixtureRun, "attempt_id": fixtureAttempt,
		"signer_identity": map[string]string{"key_id": "fixture", "public_key_fingerprint": fingerprint, "algorithm": "ed25519"}})
	if err != nil {
		t.Fatal(err)
	}
	message := fmt.Appendf(nil, "DSSEv1 %d %s %d ", len(receiptType), receiptType, len(body))
	signature := ed25519.Sign(private, append(message, body...))
	serialized, err := json.Marshal(map[string]any{"payload_type": receiptType, "payload": base64.StdEncoding.EncodeToString(body),
		"signatures": []map[string]string{{"keyid": "fixture", "sig": base64.StdEncoding.EncodeToString(signature)}}})
	if err != nil {
		t.Fatal(err)
	}
	der, err := x509.MarshalPKIXPublicKey(public)
	if err != nil {
		t.Fatal(err)
	}
	return serialized, pem.EncodeToMemory(&pem.Block{Type: "PUBLIC KEY", Bytes: der})
}

func TestLiveRunStatusEvidenceAndReceipt(t *testing.T) {
	keyring.MockInit()
	receipt, public := fixtureReceipt(t)
	rotations := 0
	services := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/oauth/token" {
			if r.FormValue("refresh_token") != fmt.Sprintf("fixture-refresh-%d", rotations) {
				t.Error("client reused a retired refresh credential")
				http.Error(w, "fixture-private-diagnostic", 400)
				return
			}
			rotations++
			fmt.Fprintf(w, `{"access_token":"fixture-access","refresh_token":"fixture-refresh-%d","expires_in":900,"token_type":"Bearer"}`, rotations)
			return
		}
		if r.Header.Get("Authorization") != "Bearer fixture-access" {
			t.Error("missing bearer authentication")
		}
		switch r.URL.Path {
		case "/v2/me":
			fmt.Fprint(w, `{"project":{"project_id":"fixture-project"}}`)
		case "/v2/runs":
			if r.Method != http.MethodPost || r.Header.Get("Idempotency-Key") != "fixture-retry" {
				t.Error("bad submission request")
			}
			var data struct {
				Project   string            `json:"project_id"`
				Source    map[string]string `json:"source"`
				Selector  map[string]string `json:"runner_selector"`
				Resources map[string]int    `json:"resources"`
			}
			if err := json.NewDecoder(r.Body).Decode(&data); err != nil || data.Project != "fixture-project" || data.Source["commit"] != fullSHA || data.Selector["pool_id"] != "fixture-pool" || data.Resources["timeout_seconds"] != 60 {
				t.Error("wrong admission payload")
			}
			w.WriteHeader(http.StatusCreated)
			fmt.Fprintf(w, `{"run_id":%q,"attempt_id":%q,"state":"ADMITTED","project_id":"fixture-project"}`, fixtureRun, fixtureAttempt)
		case "/v2/runs/" + fixtureRun:
			fmt.Fprintf(w, `{"run_id":%q,"state":"PROVISIONING","attempts":[{"attempt_id":%q}],"worker_completion_status":"recorded","receipt_available":false}`, fixtureRun, fixtureAttempt)
		case "/v2/runs/" + fixtureRun + "/evidence":
			fmt.Fprintf(w, `{"run_id":%q,"manifest_digest":null,"worker_observation":{"classification":"worker_reported"}}`, fixtureRun)
		case "/v2/runs/" + fixtureRun + "/receipt":
			w.Write(receipt)
		default:
			http.Error(w, "fixture-private-diagnostic", http.StatusNotFound)
		}
	}))
	defer services.Close()
	if err := auth.NewKeyringStore().Save(auth.Session{BaseURL: services.URL, AllowInsecure: true, RefreshToken: "fixture-refresh-0"}); err != nil {
		t.Fatal(err)
	}
	code, out, stderr := invoke("run", "--repo", "https://github.com/acme/project.git", "--ref", fullSHA,
		"--test", "--policy-id", "fixture-policy", "--policy-digest", "sha256:"+strings.Repeat("a", 64),
		"--pool-id", "fixture-pool", "--idempotency-key", "fixture-retry", "--timeout-seconds", "60", "--json")
	if code != 0 || stderr != "" || !strings.Contains(out, fixtureRun) {
		t.Fatalf("submission: %d %s %s", code, out, stderr)
	}
	code, out, stderr = invoke("status", fixtureRun, "--json")
	if code != 0 || stderr != "" || !strings.Contains(out, `"worker_completion_status":"recorded"`) {
		t.Fatalf("status: %d %s %s", code, out, stderr)
	}
	code, out, stderr = invoke("evidence", fixtureRun, "--json")
	if code != 0 || stderr != "" || !strings.Contains(out, "worker_reported") {
		t.Fatalf("evidence: %d %s %s", code, out, stderr)
	}
	output := filepath.Join(t.TempDir(), "receipt.json")
	code, _, stderr = invoke("receipt", fixtureRun, "--output", output)
	if code != 0 || stderr != "" {
		t.Fatalf("receipt: %d %s", code, stderr)
	}
	if saved, err := os.ReadFile(output); err != nil || !bytes.Equal(saved, receipt) {
		t.Fatal("receipt bytes changed")
	}
	if code, _, _ := invoke("receipt", fixtureRun, "--output", output); code == 0 {
		t.Fatal("receipt overwritten")
	}
	if code, out, stderr := invoke("status", "run_"+strings.Repeat("f", 32)); code == 0 || out != "" || strings.Contains(stderr, "fixture-private-diagnostic") {
		t.Fatal("untrusted diagnostic exposed")
	}
	keyfile := filepath.Join(t.TempDir(), "public.pem")
	if err := os.WriteFile(keyfile, public, 0600); err != nil {
		t.Fatal(err)
	}
	args := []string{"verify", "--offline", "--signature-only", "--receipt", output, "--trust-key", keyfile, "--json"}
	if code, out, stderr := invoke(args...); code != 0 || stderr != "" || !strings.Contains(out, `"evidence_verified":false`) {
		t.Fatalf("verification: %d %s %s", code, out, stderr)
	}
	_, wrongKey := fixtureReceipt(t)
	if err := os.WriteFile(keyfile, wrongKey, 0600); err != nil {
		t.Fatal(err)
	}
	if code, _, _ := invoke(args...); code == 0 {
		t.Fatal("receipt accepted with wrong key")
	}
}
