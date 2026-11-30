package cli

import (
	"context"
	"crypto/rand"
	"encoding/hex"
	"fmt"
	"net/url"
	"strings"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/apiclient"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/apperr"
)

type runSource struct {
	Provider   string `json:"provider"`
	Repository string `json:"repository"`
	Commit     string `json:"commit"`
}
type runPart struct {
	ID      string `json:"id"`
	Version string `json:"version,omitempty"`
	Digest  string `json:"digest,omitempty"`
}
type runCreateRequest struct {
	OrganizationID string    `json:"organization_id"`
	ProjectID      string    `json:"project_id"`
	Source         runSource `json:"source"`
	Profile        runPart   `json:"profile"`
	Policy         runPart   `json:"policy"`
	RunnerPool     string    `json:"runner_pool,omitempty"`
}
type runResponse struct {
	RunID          string    `json:"run_id"`
	AttemptID      string    `json:"attempt_id,omitempty"`
	ProjectID      string    `json:"project_id,omitempty"`
	Status         string    `json:"status"`
	LifecycleState string    `json:"lifecycle_state,omitempty"`
	Source         runSource `json:"source,omitempty"`
	Replayed       bool      `json:"replayed,omitempty"`
	Attempt        any       `json:"attempt,omitempty"`
	Summary        any       `json:"summary,omitempty"`
}

func randomKey() (string, error) {
	var b [16]byte
	if _, err := rand.Read(b[:]); err != nil {
		return "", fmt.Errorf("generate idempotency key: %w", err)
	}
	return "workflo-" + hex.EncodeToString(b[:]), nil
}

func validFullCommitSHA(value string) bool {
	if len(value) != 40 || strings.ToLower(value) != value {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func (a *App) runRun(ctx context.Context, args []string) error {
	fs := newFlagSet("run")
	apiURL := fs.String("api-url", "", "control-plane base URL")
	org := fs.String("organization", "", "organization ID")
	project := fs.String("project", "", "project ID")
	repo := fs.String("repo", "", "GitHub repository (owner/name)")
	ref := fs.String("ref", "", "full lowercase commit SHA")
	profile := fs.String("profile", "python-pytest@1", "run profile")
	policy := fs.String("policy", "m1-default", "policy ID")
	policyDigest := fs.String("policy-digest", "sha256:local", "policy digest")
	runner := fs.String("runner-pool", "default-linux-x86_64", "runner pool")
	key := fs.String("idempotency-key", "", "idempotency key; generated when omitted")
	jsonOut := fs.Bool("json", false, "machine-readable output")
	if help, err := parseFlags(fs, args); err != nil {
		return err
	} else if help {
		fmt.Fprint(a.env.Stdout, commandHelp["run"])
		return nil
	}
	if *org == "" || *project == "" || *repo == "" || *ref == "" {
		return apperr.Usagef("--organization, --project, --repo and --ref are required")
	}
	if !validFullCommitSHA(*ref) {
		return apperr.Usagef("--ref must be a 40-character lowercase commit SHA")
	}
	prof := strings.SplitN(*profile, "@", 2)
	if len(prof) != 2 || prof[0] != "python-pytest" || prof[1] == "" {
		return apperr.Usagef("--profile must be python-pytest@VERSION")
	}
	store, err := a.openStore()
	if err != nil {
		return err
	}
	base, err := a.apiBaseURL(ctx, store, *apiURL)
	if err != nil {
		return err
	}
	oauthClient, err := a.oauthClient(base)
	if err != nil {
		return err
	}
	source := newTokenSource(store, oauthClient, a.env.now)
	client, err := apiclient.New(apiclient.Options{BaseURL: base, TokenFunc: source.Token, HTTPClient: a.env.HTTPClient})
	if err != nil {
		return err
	}
	if *key == "" {
		generated, err := randomKey()
		if err != nil {
			return err
		}
		*key = generated
	}
	var out runResponse
	req := runCreateRequest{OrganizationID: *org, ProjectID: *project, Source: runSource{Provider: "github", Repository: *repo, Commit: *ref}, Profile: runPart{ID: prof[0], Version: prof[1]}, Policy: runPart{ID: *policy, Digest: *policyDigest}, RunnerPool: *runner}
	if err := client.PostJSON(ctx, "/v2/runs", req, &out, *key); err != nil {
		return err
	}
	if *jsonOut {
		return a.printer(true).Emit(out)
	}
	a.printer(false).Printf("Run admitted: %s\nStatus: %s\n", out.RunID, out.Status)
	if out.AttemptID != "" {
		a.printer(false).Printf("Attempt: %s\n", out.AttemptID)
	}
	if out.Replayed {
		a.printer(false).Println("Idempotent replay: existing run returned.")
	}
	return nil
}

func (a *App) runStatus(ctx context.Context, args []string) error {
	fs := newFlagSet("run status")
	apiURL := fs.String("api-url", "", "control-plane base URL")
	org := fs.String("organization", "", "organization ID")
	project := fs.String("project", "", "project ID")
	jsonOut := fs.Bool("json", false, "machine-readable output")
	if len(args) == 0 {
		return apperr.Usagef("run status requires a run ID")
	}
	runID := args[0]
	args = args[1:]
	if help, err := parseFlags(fs, args); err != nil {
		return err
	} else if help {
		fmt.Fprint(a.env.Stdout, commandHelp["status"])
		return nil
	}
	if *org == "" || *project == "" {
		return apperr.Usagef("--organization and --project are required")
	}
	store, err := a.openStore()
	if err != nil {
		return err
	}
	base, err := a.apiBaseURL(ctx, store, *apiURL)
	if err != nil {
		return err
	}
	oc, err := a.oauthClient(base)
	if err != nil {
		return err
	}
	ts := newTokenSource(store, oc, a.env.now)
	client, err := apiclient.New(apiclient.Options{BaseURL: base, TokenFunc: ts.Token, HTTPClient: a.env.HTTPClient})
	if err != nil {
		return err
	}
	var out runResponse
	query := url.Values{}
	query.Set("organization_id", *org)
	query.Set("project_id", *project)
	path := fmt.Sprintf("/v2/runs/%s?%s", url.PathEscape(runID), query.Encode())
	if err := client.GetJSON(ctx, path, &out); err != nil {
		return err
	}
	if *jsonOut {
		return a.printer(true).Emit(out)
	}
	a.printer(false).Printf("Run %s\nStatus: %s\n", out.RunID, out.Status)
	if out.LifecycleState != "" {
		a.printer(false).Printf("Lifecycle: %s\n", out.LifecycleState)
	}
	return nil
}
