package cli

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/signal"
	"regexp"
	"strconv"
	"strings"
	"time"

	"github.com/Kshitij-Tripathi87/workflo/apps/workflo-cli-go/internal/auth"
)

const runHelp = `Usage:
  workflo run --repo <GitHub HTTPS URL> --ref <full SHA> --test --dry-run [--json]
  workflo run --repo <GitHub HTTPS URL> --ref <full SHA> --test --policy-id <ID> --policy-digest <SHA-256 digest>
              (--runner-id <ID> | --pool-id <ID>) --idempotency-key <key> [--json]
              [--vcpu 2] [--memory-mib 2048] [--disk-mib 4096] [--timeout-seconds 900]

Dry run is an offline syntax preview. No request is submitted and no sandbox is created.
Live submission uses the signed-in personal project and the python-pytest 1.0.0 profile.
Keep the idempotency key and reuse it with identical arguments after an uncertain submission.
`

var (
	identifier   = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$`)
	idempotency  = regexp.MustCompile(`^[A-Za-z0-9._:-]{1,128}$`)
	shaDigest    = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)
	runID        = regexp.MustCompile(`^run_[0-9a-f]{32}$`)
	attemptID    = regexp.MustCompile(`^att_[0-9a-f]{32}$`)
	statePattern = regexp.MustCompile(`^[A-Z][A-Z_]{0,31}$`)
)

type liveSession struct {
	client *auth.Client
	access string
	ctx    context.Context
	unlock func()
}

func openLive(ctx context.Context) (*liveSession, error) {
	unlock, err := auth.LockVault(ctx)
	if err != nil {
		return nil, err
	}
	ready := false
	defer func() {
		if !ready {
			unlock()
		}
	}()
	store := auth.NewKeyringStore()
	session, found, err := store.Load()
	if err != nil {
		return nil, err
	}
	if !found {
		return nil, auth.ErrNoSession
	}
	client, err := auth.NewClient(session.BaseURL, session.AllowInsecure)
	if err != nil {
		return nil, err
	}
	tokens, err := client.RotateSession(ctx, store, session, workfloOAuthClientID, workfloOAuthScopes)
	if err != nil {
		client.Close()
		return nil, err
	}
	ready = true
	return &liveSession{client: client, access: tokens.AccessToken, ctx: ctx, unlock: unlock}, nil
}

func liveContext() (context.Context, context.CancelFunc) {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	deadline, cancel := context.WithTimeout(ctx, 45*time.Second)
	return deadline, func() { cancel(); stop() }
}

func withLive(errOut io.Writer, action func(*liveSession) int) int {
	ctx, cancel := liveContext()
	defer cancel()
	live, err := openLive(ctx)
	if err != nil {
		if errors.Is(ctx.Err(), context.Canceled) {
			return 130
		}
		var rejected *auth.OAuthError
		if errors.Is(err, auth.ErrNoSession) || errors.As(err, &rejected) && rejected.Code == "invalid_grant" {
			fmt.Fprintln(errOut, "error: sign in with workflo auth login")
		} else {
			fmt.Fprintln(errOut, "error: could not refresh the Workflo session")
		}
		return AuthenticationError
	}
	defer live.client.Close()
	defer live.unlock()
	return action(live)
}

func liveError(errOut io.Writer, status int, err error, submitting bool) int {
	if err != nil {
		if submitting {
			fmt.Fprintln(errOut, "error: could not confirm submission; retry with the same arguments and idempotency key")
		} else {
			fmt.Fprintln(errOut, "error: could not read a valid response from the control plane")
		}
	} else {
		fmt.Fprintf(errOut, "error: control plane returned HTTP %d\n", status)
	}
	if submitting && status == http.StatusUnprocessableEntity {
		return 2 // Admission rejected the requested run.
	}
	return AuthenticationError
}

type verificationOutcome struct {
	Execution string `json:"execution_status"`
	QA        string `json:"qa_verdict"`
	Trust     string `json:"trust_status"`
}

type runSummary struct {
	RunID            string               `json:"run_id"`
	AttemptID        string               `json:"attempt_id,omitempty"`
	ProjectID        string               `json:"project_id,omitempty"`
	State            string               `json:"state"`
	WorkerCompletion string               `json:"worker_completion_status,omitempty"`
	ReceiptAvailable bool                 `json:"receipt_available"`
	Outcome          *verificationOutcome `json:"outcome,omitempty"`
}

func submitRun(repo, commit string, flags map[string]string, machine bool, out, errOut io.Writer) int {
	runner, pool, policy, digest, key := flags["--runner-id"], flags["--pool-id"], flags["--policy-id"], flags["--policy-digest"], flags["--idempotency-key"]
	if (runner == "") == (pool == "") || (runner != "" && !identifier.MatchString(runner)) ||
		(pool != "" && !identifier.MatchString(pool)) || !identifier.MatchString(policy) ||
		!shaDigest.MatchString(digest) || !idempotency.MatchString(key) {
		fmt.Fprintln(errOut, "error: live submission requires a policy ID and digest, one runner or pool, and an idempotency key")
		return ConfigurationError
	}
	resources := map[string]int{"vcpu": 2, "memory_mib": 2048, "disk_mib": 4096, "timeout_seconds": 900}
	for field := range resources {
		if value, supplied := flags["--"+strings.ReplaceAll(field, "_", "-")]; supplied {
			number, err := strconv.ParseInt(value, 10, 32)
			if err != nil || number < 1 {
				fmt.Fprintln(errOut, "error: resource limits must be positive 32-bit integers")
				return ConfigurationError
			}
			resources[field] = int(number)
		}
	}
	selector := map[string]string{"runner_id": runner}
	if pool != "" {
		selector = map[string]string{"pool_id": pool}
	}
	return withLive(errOut, func(live *liveSession) int {
		var me struct {
			Project struct {
				ID string `json:"project_id"`
			} `json:"project"`
		}
		status, body, err := live.client.RequestV2(live.ctx, http.MethodGet, "/v2/me", live.access, "", nil, 65536)
		if err != nil || status != http.StatusOK {
			return liveError(errOut, status, err, false)
		}
		if json.Unmarshal(body, &me) != nil || !identifier.MatchString(me.Project.ID) {
			return liveError(errOut, status, auth.ErrInvalidResponse, false)
		}
		data, _ := json.Marshal(map[string]any{
			"schema_version": "2", "project_id": me.Project.ID,
			"source":  map[string]string{"provider": "github", "repository": strings.TrimPrefix(repo, "https://github.com/"), "clone_url": repo, "object_format": "sha1", "commit": commit},
			"profile": map[string]string{"id": "python-pytest", "version": "1.0.0"},
			"policy":  map[string]string{"id": policy, "digest": digest}, "runner_selector": selector,
			"resources": resources, "inference": map[string]string{"mode": "disabled"}, "queue_if_busy": true,
		})
		status, body, err = live.client.RequestV2(live.ctx, http.MethodPost, "/v2/runs", live.access, key, data, 65536)
		if err != nil || (status != http.StatusOK && status != http.StatusCreated) {
			return liveError(errOut, status, err, true)
		}
		var result runSummary
		if json.Unmarshal(body, &result) != nil || !runID.MatchString(result.RunID) || !attemptID.MatchString(result.AttemptID) ||
			result.ProjectID != me.Project.ID || result.State != "ADMITTED" || result.Outcome != nil ||
			result.ReceiptAvailable || result.WorkerCompletion != "" {
			return liveError(errOut, status, auth.ErrInvalidResponse, true)
		}
		return writeStatus(result, machine, out, errOut)
	})
}

func writeStatus(summary runSummary, machine bool, out, errOut io.Writer) int {
	var err error
	if machine {
		err = json.NewEncoder(out).Encode(summary)
	} else {
		_, err = fmt.Fprintf(out, "Run: %s\nState: %s\nWorker completion: %s\nReceipt available: %t\n", summary.RunID, summary.State, summary.WorkerCompletion, summary.ReceiptAvailable)
		if err == nil && summary.Outcome != nil {
			_, err = fmt.Fprintf(out, "Execution: %s\nQA: %s\nTrust: %s\n", summary.Outcome.Execution, summary.Outcome.QA, summary.Outcome.Trust)
		}
	}
	if err != nil {
		fmt.Fprintln(errOut, "error: could not write run information")
		return AuthenticationError
	}
	return 0
}

func readRunCommand(command string, args []string, out, errOut io.Writer) int {
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") {
		option := "[--json]"
		if command == "receipt" {
			option = "--output <file>"
		} else if command == "evidence" {
			option = "[--json | --output <bundle-file>]"
		}
		if _, err := fmt.Fprintf(out, "Usage: workflo %s <run-id> %s\n", command, option); err != nil {
			return liveError(errOut, 0, err, false)
		}
		return 0
	}
	valid := len(args) > 0 && runID.MatchString(args[0])
	fileOutput := command == "receipt" || (command == "evidence" && len(args) > 1 && args[1] == "--output")
	if fileOutput {
		valid = valid && len(args) == 3 && args[1] == "--output" && args[2] != "" && !strings.HasPrefix(args[2], "--")
	} else {
		valid = valid && (len(args) == 1 || len(args) == 2 && args[1] == "--json")
	}
	if !valid {
		fmt.Fprintln(errOut, "error: invalid run ID or options; see command help")
		return ConfigurationError
	}
	path := "/v2/runs/" + args[0]
	limit := int64(65536)
	if command != "status" {
		path += "/" + command
	}
	if command == "evidence" && fileOutput {
		path += "/bundle"
		limit = maxEvidenceBytes
	}
	if command == "receipt" {
		limit = maxReceiptBytes
	}
	return withLive(errOut, func(live *liveSession) int {
		status, body, err := live.client.RequestV2(live.ctx, http.MethodGet, path, live.access, "", nil, limit)
		if err != nil || status != http.StatusOK {
			return liveError(errOut, status, err, false)
		}
		switch command {
		case "receipt":
			if receipt, err := parseReceipt(body); err != nil || receipt.RunID != args[0] {
				return liveError(errOut, status, auth.ErrInvalidResponse, false)
			}
			if err := writeNewFile(args[2], body); err != nil {
				fmt.Fprintln(errOut, "error: could not create a new receipt file")
				return ConfigurationError
			}
			if _, err := fmt.Fprintln(out, "Receipt downloaded. Verify the signature with the trusted public key."); err != nil {
				fmt.Fprintln(errOut, "error: could not write receipt download confirmation")
				return AuthenticationError
			}
			return 0
		case "evidence":
			if fileOutput {
				if evidenceRun(body) != args[0] {
					return liveError(errOut, status, auth.ErrInvalidResponse, false)
				}
				if err := writeNewFile(args[2], body); err != nil {
					fmt.Fprintln(errOut, "error: could not create a new evidence bundle file")
					return ConfigurationError
				}
				return 0
			}
			var data struct {
				RunID              string            `json:"run_id"`
				ManifestDigest     *string           `json:"manifest_digest"`
				WorkerBundleDigest *string           `json:"worker_bundle_digest"`
				Observation        json.RawMessage   `json:"worker_observation"`
				Artifacts          []json.RawMessage `json:"artifacts"`
			}
			if json.Unmarshal(body, &data) != nil || data.RunID != args[0] ||
				(data.ManifestDigest != nil && !shaDigest.MatchString(*data.ManifestDigest)) ||
				(data.WorkerBundleDigest != nil && !shaDigest.MatchString(*data.WorkerBundleDigest)) {
				return liveError(errOut, status, auth.ErrInvalidResponse, false)
			}
			if err := json.NewEncoder(out).Encode(data); err != nil {
				return liveError(errOut, 0, err, false)
			}
			return 0
		default:
			var response struct {
				runSummary
				Attempts []struct {
					ID string `json:"attempt_id"`
				} `json:"attempts"`
			}
			if json.Unmarshal(body, &response) != nil || response.RunID != args[0] || !statePattern.MatchString(response.State) ||
				(response.WorkerCompletion != "" && response.WorkerCompletion != "recorded") ||
				len(response.Attempts) == 0 || !attemptID.MatchString(response.Attempts[len(response.Attempts)-1].ID) ||
				!validOutcome(response.Outcome, response.ReceiptAvailable) {
				return liveError(errOut, status, auth.ErrInvalidResponse, false)
			}
			response.AttemptID = response.Attempts[len(response.Attempts)-1].ID
			return writeStatus(response.runSummary, len(args) == 2, out, errOut)
		}
	})
}

func validOutcome(outcome *verificationOutcome, receiptAvailable bool) bool {
	if outcome == nil {
		return !receiptAvailable
	}
	if !receiptAvailable || outcome.Execution != "completed" || outcome.Trust != "verified_clean" {
		return false
	}
	switch outcome.QA {
	case "pass", "fail", "warn", "inconclusive", "not_applicable":
		return true
	default:
		return false
	}
}
