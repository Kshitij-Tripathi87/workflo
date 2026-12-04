package cli

import (
	"encoding/json"
	"fmt"
	"io"
	"regexp"
	"strings"
)

var (
	githubRepo = regexp.MustCompile(`^https://github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?)/([A-Za-z0-9_.-]{1,100})$`)
	fullCommit = regexp.MustCompile(`^[0-9a-f]{40}$`)
)

type dryRunPlan struct {
	Mode               string `json:"mode"`
	Repository         string `json:"repository"`
	Commit             string `json:"commit"`
	Stage              string `json:"stage"`
	Admission          string `json:"admission"`
	SourceVerification string `json:"source_verification"`
	PolicyVerification string `json:"policy_verification"`
	Sandbox            string `json:"sandbox"`
	Limitations        string `json:"limitations"`
}

// runPreview accepts only an offline, local syntax preview. It does not
// resolve references, access the repository, authorize a project or create a VM.
func runPreview(args []string, out, errOut io.Writer) int {
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") {
		_, err := fmt.Fprint(out, "Usage: workflo run --repo <GitHub HTTPS URL> --ref <full lowercase SHA> --test --dry-run [--json]\n\nOffline syntax preview only; no sandbox is created and no request is submitted.\n")
		if err != nil {
			fmt.Fprintln(errOut, "error: could not write run help")
			return 6
		}
		return 0
	}
	seen := make(map[string]bool)
	values := make(map[string]string)
	valid := true
	for i := 0; i < len(args); i++ {
		flag := args[i]
		if seen[flag] {
			valid = false
			break
		}
		seen[flag] = true
		switch flag {
		case "--repo", "--ref":
			if i+1 >= len(args) || strings.HasPrefix(args[i+1], "--") {
				valid = false
				break
			}
			i++
			values[flag] = args[i]
		case "--test", "--dry-run", "--json":
		default:
			valid = false
		}
		if !valid {
			break
		}
	}
	repo := values["--repo"]
	match := githubRepo.FindStringSubmatch(repo)
	if len(match) != 3 {
		valid = false
	} else {
		owner, name := match[1], strings.TrimSuffix(match[2], ".git")
		if name == "" || name == "." || name == ".." || strings.HasSuffix(name, ".git") || strings.Contains(owner, "--") {
			valid = false
		} else {
			repo = "https://github.com/" + owner + "/" + name
		}
	}
	sha := values["--ref"]
	if !fullCommit.MatchString(sha) || sha == strings.Repeat("0", 40) || !seen["--test"] || !seen["--dry-run"] {
		valid = false
	}
	if !valid {
		fmt.Fprintln(errOut, "error: dry-run requires --repo <GitHub HTTPS URL> --ref <full lowercase SHA> --test --dry-run; submission is not implemented")
		return ConfigurationError
	}
	plan := dryRunPlan{
		Mode: "dry-run", Repository: repo, Commit: sha, Stage: "test",
		Admission: "NOT_SUBMITTED", SourceVerification: "NOT_VERIFIED",
		PolicyVerification: "NOT_VERIFIED", Sandbox: "NOT_CREATED",
		Limitations: "Syntax preview only; repository access, commit existence, policy, profile and runner eligibility are not verified.",
	}
	var err error
	if seen["--json"] {
		err = json.NewEncoder(out).Encode(plan)
	} else {
		_, err = fmt.Fprintf(out, "Dry run — syntax preview only\nRepository: %s\nCommit: %s\nStage: %s\nAdmission: %s\nSource: %s\nPolicy: %s\nSandbox: %s\n%s\n", plan.Repository, plan.Commit, plan.Stage, plan.Admission, plan.SourceVerification, plan.PolicyVerification, plan.Sandbox, plan.Limitations)
	}
	if err != nil {
		fmt.Fprintln(errOut, "error: could not write dry-run preview")
		return 6
	}
	return 0
}
