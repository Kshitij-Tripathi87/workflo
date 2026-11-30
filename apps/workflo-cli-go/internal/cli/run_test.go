package cli

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"
)

const fullSHA = "0123456789abcdef0123456789abcdef01234567"

func TestDryRunPreview(t *testing.T) {
	code, out, stderr := invoke("run", "--repo", "https://github.com/acme/project.git", "--ref", fullSHA, "--test", "--dry-run", "--json")
	if code != 0 || stderr != "" {
		t.Fatalf("code=%d stderr=%q", code, stderr)
	}
	var plan struct {
		Mode               string `json:"mode"`
		Repository         string `json:"repository"`
		Commit             string `json:"commit"`
		Stage              string `json:"stage"`
		Admission          string `json:"admission"`
		SourceVerification string `json:"source_verification"`
		PolicyVerification string `json:"policy_verification"`
		Sandbox            string `json:"sandbox"`
	}
	if err := json.Unmarshal([]byte(out), &plan); err != nil {
		t.Fatal(err)
	}
	if plan.Mode != "dry-run" || plan.Repository != "https://github.com/acme/project" || plan.Commit != fullSHA || plan.Stage != "test" || plan.Admission != "NOT_SUBMITTED" || plan.SourceVerification != "NOT_VERIFIED" || plan.PolicyVerification != "NOT_VERIFIED" || plan.Sandbox != "NOT_CREATED" {
		t.Fatalf("unexpected plan %+v", plan)
	}
}

func TestDryRunRequiresExplicitSafeSelection(t *testing.T) {
	good := []string{"run", "--repo", "https://github.com/acme/project", "--ref", fullSHA, "--test", "--dry-run"}
	cases := [][]string{
		{"run", "--repo", "https://github.com/acme/project", "--ref", fullSHA, "--test"},
		{"run", "--repo", "https://github.com/acme/project", "--ref", fullSHA, "--dry-run"},
		{"run", "--repo", "https://github.com/acme/project", "--ref", "main", "--test", "--dry-run"},
		{"run", "--repo", "https://github.com/acme/project", "--ref", strings.Repeat("0", 40), "--test", "--dry-run"},
		{"run", "--repo", "https://github.com/acme/project", "--ref", strings.ToUpper(fullSHA), "--test", "--dry-run"},
		{"run", "--repo", "https://user:secret@github.com/acme/project", "--ref", fullSHA, "--test", "--dry-run"},
		{"run", "--repo", "https://github.com/acme/project?token=secret", "--ref", fullSHA, "--test", "--dry-run"},
		{"run", "--repo", "https://github.com/acme/%2e%2e", "--ref", fullSHA, "--test", "--dry-run"},
		{"run", "--repo", "https://github.com/acme/..", "--ref", fullSHA, "--test", "--dry-run"},
		{"run", "--repo", "https://github.com.evil.example/acme/project", "--ref", fullSHA, "--test", "--dry-run"},
		append(append([]string{}, good...), "--repo", "https://github.com/acme/other"),
		append(append([]string{}, good...), "--deep-test"),
		append(append([]string{}, good...), "extra"),
		{"run", "--repo", "--ref", fullSHA, "--test", "--dry-run"},
	}
	for i, args := range cases {
		t.Run(fmt.Sprint(i), func(t *testing.T) {
			code, out, stderr := invoke(args...)
			if code != ConfigurationError || out != "" || stderr == "" {
				t.Fatalf("code=%d out=%q err=%q", code, out, stderr)
			}
			if strings.Contains(stderr, "secret") {
				t.Fatalf("sensitive input leaked: %q", stderr)
			}
		})
	}
}

func TestDryRunTextOutputAndWriteFailure(t *testing.T) {
	args := []string{"run", "--repo", "https://github.com/acme/project", "--ref", fullSHA, "--test", "--dry-run"}
	code, out, _ := invoke(args...)
	if code != 0 || !strings.Contains(out, "NOT_SUBMITTED") || !strings.Contains(out, "NOT_VERIFIED") || !strings.Contains(out, fullSHA) {
		t.Fatalf("code=%d output=%q", code, out)
	}
	if got := Run(args, brokenWriter{}, &strings.Builder{}); got != 6 {
		t.Fatalf("write error exit=%d", got)
	}
}

func FuzzDryRunNeverEchoesInvalidArguments(f *testing.F) {
	f.Add("https://github.com/acme/project", fullSHA)
	f.Add("https://user:fake-canary@github.com/a/b", "bad")
	f.Add("https://github.com/acme/%2e%2e", fullSHA)
	f.Fuzz(func(t *testing.T, repo, ref string) {
		code, out, errOut := invoke("run", "--repo", repo, "--ref", ref, "--test", "--dry-run", "--json")
		if code == 0 {
			var plan dryRunPlan
			if err := json.Unmarshal([]byte(out), &plan); err != nil {
				t.Fatal(err)
			}
			if plan.Admission != "NOT_SUBMITTED" || plan.Sandbox != "NOT_CREATED" || plan.SourceVerification != "NOT_VERIFIED" {
				t.Fatalf("misleading status: %+v", plan)
			}
		} else if code != ConfigurationError || out != "" || errOut == "" {
			t.Fatalf("unexpected invalid result: code=%d out=%q err=%q", code, out, errOut)
		}
	})
}

func TestRunHelpExplainsPreview(t *testing.T) {
	code, out, stderr := invoke("run", "--help")
	if code != 0 || stderr != "" || !strings.Contains(out, "--dry-run") || !strings.Contains(out, "no sandbox") {
		t.Fatalf("code=%d stdout=%q stderr=%q", code, out, stderr)
	}
}
