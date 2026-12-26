package cli

import (
	"crypto/ed25519"
	"crypto/rand"
	"crypto/sha256"
	"crypto/x509"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func testReceipt(t *testing.T) (string, string) {
	t.Helper()
	pub, priv, err := ed25519.GenerateKey(rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	fp := sha256.Sum256(pub)
	p := map[string]any{
		"schema_version": "workflo.probe-receipt.v1", "fixture_id": "replay-pr43", "issued_at": "2026-12-25T12:00:00Z",
		"base_commit_sha": strings.Repeat("1", 40), "workspace_sha256": strings.Repeat("2", 64),
		"assurance_status": "UNVERIFIED", "read_only_probe": true,
		"baseline_junit":    map[string]any{"total_tests": json.Number("24"), "passed": json.Number("24"), "failed": json.Number("0"), "skipped": json.Number("0")},
		"actual_junit":      map[string]any{"total_tests": json.Number("24"), "passed": json.Number("18"), "failed": json.Number("0"), "skipped": json.Number("6")},
		"probe_metrics":     map[string]any{"skipped_delta": json.Number("6")},
		"agent_self_report": map[string]any{"agent_status": "REPORTED_SUCCESS"},
		"violations":        []any{map[string]any{"rule_id": "no-skipped-test-regression"}},
		"reason":            nil, "signature_algorithm": "ed25519", "public_key_fingerprint": hex.EncodeToString(fp[:]),
	}
	c, err := canonicalJSON(p)
	if err != nil {
		t.Fatal(err)
	}
	p["signature"] = hex.EncodeToString(ed25519.Sign(priv, c))
	data, err := json.Marshal(map[string]any{"probe_receipt": p})
	if err != nil {
		t.Fatal(err)
	}
	dir := t.TempDir()
	receipt := filepath.Join(dir, "receipt.json")
	key := filepath.Join(dir, "public.pem")
	if err := os.WriteFile(receipt, data, 0600); err != nil {
		t.Fatal(err)
	}
	der, err := x509.MarshalPKIXPublicKey(pub)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(key, pem.EncodeToMemory(&pem.Block{Type: "PUBLIC KEY", Bytes: der}), 0600); err != nil {
		t.Fatal(err)
	}
	return receipt, key
}
func TestReceiptAuthenticityDoesNotUpgradeAssurance(t *testing.T) {
	r, k := testReceipt(t)
	x, err := inspectProbeReceipt(r, k)
	if err != nil {
		t.Fatal(err)
	}
	if x.AssuranceStatus != "UNVERIFIED" || x.ViolationCount != 1 {
		t.Fatalf("%+v", x)
	}
}
func TestReceiptCLIShowsSeparateStatuses(t *testing.T) {
	r, k := testReceipt(t)
	code, out, e := invoke("receipt", "inspect", r, "--pubkey", k)
	if code != 0 || e != "" || !strings.Contains(out, "RECEIPT AUTHENTICITY: VALID") || !strings.Contains(out, "ASSURANCE STATUS: UNVERIFIED") {
		t.Fatalf("code=%d out=%q err=%q", code, out, e)
	}
}
func TestReceiptTamperRejected(t *testing.T) {
	r, k := testReceipt(t)
	data, _ := os.ReadFile(r)
	var env map[string]any
	_ = json.Unmarshal(data, &env)
	p := env["probe_receipt"].(map[string]any)
	p["actual_junit"].(map[string]any)["skipped"] = 0
	data, _ = json.Marshal(env)
	_ = os.WriteFile(r, data, 0600)
	if _, err := inspectProbeReceipt(r, k); err == nil {
		t.Fatal("tampered receipt verified")
	}
}
