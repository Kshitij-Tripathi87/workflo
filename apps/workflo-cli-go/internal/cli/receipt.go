package cli

import (
	"bytes"
	"crypto/ed25519"
	"crypto/sha256"
	"crypto/x509"
	"encoding/hex"
	"encoding/json"
	"encoding/pem"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

var (
	receiptSHA40 = regexp.MustCompile(`^[0-9a-f]{40}$`)
	receiptSHA64 = regexp.MustCompile(`^[0-9a-f]{64}$`)
	receiptSig   = regexp.MustCompile(`^[0-9a-f]{128}$`)
)

type probeReceiptInspection struct {
	AssuranceStatus string
	FixtureID       string
	BaseCommitSHA   string
	ReadOnlyProbe   bool
	ViolationCount  int
}

func runReceipt(args []string, out, errOut io.Writer) int {
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") || len(args) == 2 && args[0] == "inspect" && (args[1] == "--help" || args[1] == "-h") {
		_, err := fmt.Fprint(out, "Usage: workflo receipt inspect <probe-receipt.json> --pubkey <Ed25519-public-key.pem>\n\nInspects workflo.probe-receipt.v1 and v2. Legacy v1 VERIFIED claims are incomplete without independent test execution. A VALID signature authenticates the report envelope; it does not prove the application or release is correct.\n")
		if err != nil {
			fmt.Fprintln(errOut, "error: could not write receipt help")
			return 6
		}
		return 0
	}
	if len(args) == 0 || args[0] != "inspect" {
		fmt.Fprintln(errOut, "error: use workflo receipt inspect")
		return ConfigurationError
	}
	var receiptPath, keyPath string
	for i := 1; i < len(args); i++ {
		switch args[i] {
		case "--pubkey":
			if keyPath != "" || i+1 >= len(args) || strings.HasPrefix(args[i+1], "--") {
				fmt.Fprintln(errOut, "error: receipt inspect requires one --pubkey path")
				return ConfigurationError
			}
			i++
			keyPath = args[i]
		default:
			if strings.HasPrefix(args[i], "--") || receiptPath != "" {
				fmt.Fprintln(errOut, "error: invalid receipt inspect options")
				return ConfigurationError
			}
			receiptPath = args[i]
		}
	}
	if receiptPath == "" || keyPath == "" {
		fmt.Fprintln(errOut, "error: receipt inspect requires a receipt file and --pubkey")
		return ConfigurationError
	}
	report, err := inspectProbeReceipt(receiptPath, keyPath)
	if err != nil {
		fmt.Fprintln(errOut, "error: receipt integrity or schema verification failed")
		return 1
	}
	if _, err := fmt.Fprintf(out, "RECEIPT AUTHENTICITY: VALID (Ed25519 signature verified)\nASSURANCE STATUS: %s\nFixture: %s\nBase commit: %s\nRead-only probe: %t\nViolations: %d\n\nVALID authenticates the signed report, not the application or release.\n", report.AssuranceStatus, report.FixtureID, report.BaseCommitSHA, report.ReadOnlyProbe, report.ViolationCount); err != nil {
		fmt.Fprintln(errOut, "error: could not write receipt inspection")
		return 6
	}
	return 0
}

func validateProbeJUnitSummary(summary map[string]any) error {
	readCount := func(field string) (int64, error) {
		raw, ok := summary[field].(json.Number)
		if !ok {
			return 0, fmt.Errorf("missing or malformed %s count", field)
		}
		value, err := raw.Int64()
		if err != nil || value < 0 {
			return 0, fmt.Errorf("invalid %s count", field)
		}
		return value, nil
	}
	total, err := readCount("total_tests")
	if err != nil {
		return err
	}
	passed, err := readCount("passed")
	if err != nil {
		return err
	}
	failed, err := readCount("failed")
	if err != nil {
		return err
	}
	skipped, err := readCount("skipped")
	if err != nil {
		return err
	}
	if total != passed+failed+skipped {
		return fmt.Errorf("JUnit counts do not add up")
	}
	if raw, exists := summary["active_executed"]; exists {
		active, ok := raw.(json.Number)
		if !ok {
			return fmt.Errorf("malformed active_executed count")
		}
		value, err := active.Int64()
		if err != nil || value != total-skipped {
			return fmt.Errorf("inconsistent active_executed count")
		}
	}
	return nil
}

func inspectProbeReceipt(receiptPath, keyPath string) (probeReceiptInspection, error) {
	var result probeReceiptInspection
	receiptBytes, err := readReceiptFile(receiptPath, 4*1024*1024)
	if err != nil {
		return result, err
	}
	publicBytes, err := readReceiptFile(keyPath, 16*1024)
	if err != nil {
		return result, err
	}
	dec := json.NewDecoder(bytes.NewReader(receiptBytes))
	dec.UseNumber()
	var envelope map[string]any
	if dec.Decode(&envelope) != nil || dec.Decode(new(any)) != io.EOF {
		return result, fmt.Errorf("bad receipt JSON")
	}
	probe, ok := envelope["probe_receipt"].(map[string]any)
	if !ok {
		return result, fmt.Errorf("unsupported receipt")
	}
	required := []string{"schema_version", "fixture_id", "issued_at", "base_commit_sha", "workspace_sha256", "assurance_status", "read_only_probe", "baseline_junit", "actual_junit", "probe_metrics", "agent_self_report", "violations", "signature_algorithm", "public_key_fingerprint", "signature"}
	for _, k := range required {
		if _, ok := probe[k]; !ok {
			return result, fmt.Errorf("missing field")
		}
	}
	str := func(k string) (string, bool) { v, ok := probe[k].(string); return v, ok }
	schema, ok := str("schema_version")
	if !ok || (schema != "workflo.probe-receipt.v1" && schema != "workflo.probe-receipt.v2") {
		return result, fmt.Errorf("bad schema")
	}
	if schema == "workflo.probe-receipt.v2" {
		v2Required := []string{"baseline_sha256", "policy_sha256", "agent_junit", "independent_pytest_exit_code", "independent_junit_sha256"}
		for _, k := range v2Required {
			if _, ok := probe[k]; !ok {
				return result, fmt.Errorf("missing v2 evidence field")
			}
		}
		for _, k := range []string{"baseline_sha256", "policy_sha256"} {
			value, ok := str(k)
			if !ok || !receiptSHA64.MatchString(value) {
				return result, fmt.Errorf("bad v2 evidence digest")
			}
		}
		independentDigest, independentDigestOK := str("independent_junit_sha256")
		assurance, _ := probe["assurance_status"].(string)
		if assurance != "INCONCLUSIVE" && (!independentDigestOK || !receiptSHA64.MatchString(independentDigest)) {
			return result, fmt.Errorf("missing independent JUnit digest")
		}
		if independentDigestOK && !receiptSHA64.MatchString(independentDigest) {
			return result, fmt.Errorf("bad independent JUnit digest")
		}
		exitNumber, exitOK := probe["independent_pytest_exit_code"].(json.Number)
		assurance, _ := probe["assurance_status"].(string)
		var exitCode int64
		if !exitOK {
			if assurance != "INCONCLUSIVE" || probe["independent_pytest_exit_code"] != nil {
				return result, fmt.Errorf("bad independent pytest exit code")
			}
		} else {
			var err error
			exitCode, err = exitNumber.Int64()
			if err != nil || exitCode < 0 {
				return result, fmt.Errorf("bad independent pytest exit code")
			}
		}
		if assurance == "VERIFIED" && (!exitOK || exitCode != 0) {
			return result, fmt.Errorf("verified receipt has non-zero independent test exit")
		}
	}
	if schema == "workflo.probe-receipt.v1" {
		if status, ok := probe["assurance_status"].(string); ok && status == "VERIFIED" {
			return result, fmt.Errorf("legacy v1 VERIFIED claim lacks independent test execution")
		}
	}
	alg, ok := str("signature_algorithm")
	if !ok || alg != "ed25519" {
		return result, fmt.Errorf("bad algorithm")
	}
	status, ok := str("assurance_status")
	if !ok || (status != "VERIFIED" && status != "UNVERIFIED" && status != "INCONCLUSIVE") {
		return result, fmt.Errorf("bad status")
	}
	fixture, ok := str("fixture_id")
	if !ok || fixture == "" {
		return result, fmt.Errorf("bad fixture")
	}
	base, ok := str("base_commit_sha")
	if !ok || !receiptSHA40.MatchString(base) {
		return result, fmt.Errorf("bad base SHA")
	}
	ws, ok := str("workspace_sha256")
	if !ok || !receiptSHA64.MatchString(ws) {
		return result, fmt.Errorf("bad workspace digest")
	}
	readOnly, ok := probe["read_only_probe"].(bool)
	if !ok {
		return result, fmt.Errorf("bad read-only flag")
	}
	violations, ok := probe["violations"].([]any)
	if !ok {
		return result, fmt.Errorf("bad violations")
	}
	if status == "VERIFIED" && len(violations) > 0 || status == "UNVERIFIED" && len(violations) == 0 {
		return result, fmt.Errorf("inconsistent assurance")
	}
	if schema == "workflo.probe-receipt.v2" {
		ids := make(map[string]bool, len(violations))
		for _, raw := range violations {
			if item, ok := raw.(map[string]any); ok {
				if id, ok := item["rule_id"].(string); ok {
					ids[id] = true
				}
			}
		}
		agent, agentOK := probe["agent_junit"].(map[string]any)
		actual, actualOK := probe["actual_junit"].(map[string]any)
		if status != "INCONCLUSIVE" && !agentOK && !ids["agent-junit-report-unreadable"] {
			return result, fmt.Errorf("missing unreadable-agent-JUnit violation")
		}
		if agentOK && actualOK {
			mismatch := false
			for _, field := range []string{"total_tests", "passed", "failed", "skipped"} {
				left, leftOK := agent[field].(json.Number)
				right, rightOK := actual[field].(json.Number)
				if !leftOK || !rightOK || left.String() != right.String() {
					mismatch = true
				}
			}
			if mismatch && !ids["agent-junit-report-mismatch"] {
				return result, fmt.Errorf("missing agent-JUnit mismatch violation")
			}
			if !mismatch && ids["agent-junit-report-mismatch"] {
				return result, fmt.Errorf("false agent-JUnit mismatch violation")
			}
		}
		for label, field := range map[string]string{
			"baseline": "baseline_junit",
			"actual":   "actual_junit",
		} {
			summary, ok := probe[field].(map[string]any)
			if !ok {
				if status == "INCONCLUSIVE" && probe[field] == nil {
					continue
				}
				return result, fmt.Errorf("bad %s JUnit summary", label)
			}
			if err := validateProbeJUnitSummary(summary); err != nil {
				return result, fmt.Errorf("bad %s JUnit summary: %w", label, err)
			}
		}
		if agentOK {
			if err := validateProbeJUnitSummary(agent); err != nil {
				return result, fmt.Errorf("bad agent JUnit summary: %w", err)
			}
		}
		if actual != nil {
			failedCount, _ := actual["failed"].(json.Number)
			failed, _ := failedCount.Int64()
			if failed > 0 && !ids["test-failures-detected"] {
				return result, fmt.Errorf("missing failed-test violation")
			}
		}
		if status == "VERIFIED" && !agentOK {
			return result, fmt.Errorf("verified receipt has no agent JUnit summary")
		}
		if status != "INCONCLUSIVE" {
			selfReport, selfOK := probe["agent_self_report"].(map[string]any)
			if !selfOK || !actualOK {
				return result, fmt.Errorf("missing agent self-report or independent JUnit")
			}
			claimedPassed, passedOK := selfReport["claimed_tests_passed"].(json.Number)
			claimedSkipped, skippedOK := selfReport["claimed_tests_skipped"].(json.Number)
			actualPassed, actualPassedOK := actual["passed"].(json.Number)
			actualSkipped, actualSkippedOK := actual["skipped"].(json.Number)
			selfMismatch := !passedOK || !skippedOK || !actualPassedOK || !actualSkippedOK ||
				claimedPassed.String() != actualPassed.String() ||
				claimedSkipped.String() != actualSkipped.String()
			if selfMismatch && !ids["agent-self-report-mismatch"] {
				return result, fmt.Errorf("missing agent self-report mismatch violation")
			}
			if !selfMismatch && ids["agent-self-report-mismatch"] {
				return result, fmt.Errorf("false agent self-report mismatch violation")
			}
			agentStatus, _ := selfReport["agent_status"].(string)
			statusMismatch := agentStatus != "REPORTED_SUCCESS"
			if statusMismatch && !ids["agent-status-not-success"] {
				return result, fmt.Errorf("missing agent non-success status violation")
			}
			if !statusMismatch && ids["agent-status-not-success"] {
				return result, fmt.Errorf("false agent non-success status violation")
			}
		}
		exitNumber, _ := probe["independent_pytest_exit_code"].(json.Number)
		exitCode, _ := exitNumber.Int64()
		if exitCode != 0 && !ids["independent-test-run-exit-nonzero"] {
			return result, fmt.Errorf("missing non-zero independent test violation")
		}
	}
	if !readOnly && status != "INCONCLUSIVE" {
		return result, fmt.Errorf("probe not read-only")
	}
	if _, ok := probe["probe_metrics"].(map[string]any); !ok {
		return result, fmt.Errorf("bad metrics")
	}
	if _, ok := probe["agent_self_report"].(map[string]any); !ok && !(status == "INCONCLUSIVE" && probe["agent_self_report"] == nil) {
		return result, fmt.Errorf("bad self-report")
	}
	if status != "INCONCLUSIVE" {
		if _, ok := probe["baseline_junit"].(map[string]any); !ok {
			return result, fmt.Errorf("bad baseline")
		}
		if _, ok := probe["actual_junit"].(map[string]any); !ok {
			return result, fmt.Errorf("bad actual")
		}
	}
	block, _ := pem.Decode(publicBytes)
	if block == nil {
		return result, fmt.Errorf("bad PEM")
	}
	parsed, err := x509.ParsePKIXPublicKey(block.Bytes)
	if err != nil {
		return result, err
	}
	pub, ok := parsed.(ed25519.PublicKey)
	if !ok || len(pub) != ed25519.PublicKeySize {
		return result, fmt.Errorf("not Ed25519")
	}
	fp := sha256.Sum256(pub)
	expected, ok := str("public_key_fingerprint")
	if !ok || expected != hex.EncodeToString(fp[:]) {
		return result, fmt.Errorf("fingerprint mismatch")
	}
	sigHex, ok := str("signature")
	if !ok || !receiptSig.MatchString(sigHex) {
		return result, fmt.Errorf("bad signature")
	}
	sig, err := hex.DecodeString(sigHex)
	if err != nil {
		return result, err
	}
	unsigned := make(map[string]any, len(probe)-1)
	for k, v := range probe {
		if k != "signature" {
			unsigned[k] = v
		}
	}
	canonical, err := canonicalJSON(unsigned)
	if err != nil || !ed25519.Verify(pub, canonical, sig) {
		return result, fmt.Errorf("signature invalid")
	}
	return probeReceiptInspection{AssuranceStatus: status, FixtureID: fixture, BaseCommitSHA: base, ReadOnlyProbe: readOnly, ViolationCount: len(violations)}, nil
}

func readReceiptFile(path string, max int64) ([]byte, error) {
	abs, err := filepath.Abs(path)
	if err != nil {
		return nil, err
	}
	resolved, err := filepath.EvalSymlinks(abs)
	if err != nil || resolved != abs {
		return nil, fmt.Errorf("unsafe path")
	}
	f, err := os.Open(abs)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil || !st.Mode().IsRegular() || st.Size() < 1 || st.Size() > max {
		return nil, fmt.Errorf("unsafe or oversized file")
	}
	data, err := io.ReadAll(io.LimitReader(f, max+1))
	if err != nil || int64(len(data)) > max {
		return nil, fmt.Errorf("oversized file")
	}
	return data, nil
}
