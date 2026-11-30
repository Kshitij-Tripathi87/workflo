package cli

import (
	"context"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strconv"
	"strings"
	"time"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/apperr"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/config"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/exitcode"
)

// Check statuses. They mirror the Python doctor's vocabulary so operators do
// not have to learn a second set of words.
const (
	StatusOK            = "OK"
	StatusDegraded      = "DEGRADED"
	StatusNotConfigured = "NOT_CONFIGURED"
	StatusUnavailable   = "UNAVAILABLE"
)

// Verdicts required by CLI-PRODUCT-SPEC §2.
const (
	VerdictClientReady      = "CLIENT_READY"
	VerdictStrictEligible   = "RUNNER_STRICT_ELIGIBLE"
	VerdictDevOnly          = "RUNNER_DEV_ONLY"
	VerdictRunnerIneligible = "RUNNER_INELIGIBLE"
)

// Check is one capability probe.
type Check struct {
	Name     string `json:"name"`
	Status   string `json:"status"`
	Detail   string `json:"detail"`
	Blocking bool   `json:"blocking"`
}

// DoctorReport is the machine-readable doctor result.
type DoctorReport struct {
	Verdict  string   `json:"verdict"`
	Strict   bool     `json:"strict_capable"`
	Platform string   `json:"platform"`
	Root     string   `json:"root"`
	Client   []Check  `json:"client"`
	Runner   []Check  `json:"runner"`
	Notes    []string `json:"notes,omitempty"`
}

func (a *App) runDoctor(ctx context.Context, args []string) error {
	fs := newFlagSet("doctor")
	path := fs.String("path", ".", "project root")
	jsonOut := fs.Bool("json", false, "machine-readable output")
	if help, err := parseFlags(fs, args); err != nil {
		return err
	} else if help {
		a.printer(false).Printf("%s", commandHelp["doctor"])
		return nil
	}

	root, err := filepath.Abs(*path)
	if err != nil {
		return apperr.Usagef("invalid --path %q: %v", *path, err)
	}

	report := a.diagnose(ctx, root)
	p := a.printer(*jsonOut)
	if *jsonOut {
		if err := p.Emit(report); err != nil {
			return apperr.Infraf("cannot write JSON report: %v", err)
		}
	} else {
		p.Println(renderDoctor(report))
	}

	if report.Verdict == VerdictRunnerIneligible {
		return apperr.New(apperr.KindConfiguration, exitcode.VerifiedWithFindings,
			"doctor found a blocking client problem")
	}
	return nil
}

func (a *App) diagnose(ctx context.Context, root string) DoctorReport {
	report := DoctorReport{
		Platform: runtime.GOOS + "/" + runtime.GOARCH,
		Root:     root,
		Client:   []Check{},
		Runner:   []Check{},
	}

	report.Client = append(report.Client, Check{
		Name:   "platform",
		Status: StatusOK,
		Detail: report.Platform + " (client supported)",
	})

	cfg, warnings, cfgErr := config.Load(config.Path(root))
	switch {
	case cfgErr != nil:
		report.Client = append(report.Client, Check{
			Name:     "config",
			Status:   StatusUnavailable,
			Detail:   cfgErr.Error(),
			Blocking: false, // A missing config blocks runs, not doctor/capability checks.
		})
		report.Notes = append(report.Notes, "run `workflo init` to create .workflo/config.yaml")
	case cfg != nil:
		detail := "schema v1 valid"
		if cfg.Security.Mode == "hardened" {
			detail += ", security mode hardened"
		}
		report.Client = append(report.Client, Check{Name: "config", Status: StatusOK, Detail: detail})
	}
	report.Notes = append(report.Notes, warnings...)

	if _, err := a.openStore(); err != nil {
		report.Client = append(report.Client, Check{
			Name:     "credential store",
			Status:   StatusUnavailable,
			Detail:   err.Error(),
			Blocking: true,
		})
	} else {
		report.Client = append(report.Client, Check{
			Name:   "credential store",
			Status: StatusOK,
			Detail: "file fallback available (0600, not vault-encrypted)",
		})
	}

	report.Client = append(report.Client, a.controlPlaneCheck(ctx))

	if runtime.GOOS == "linux" {
		report.Runner = append(report.Runner, Check{
			Name:   "operating system",
			Status: StatusOK,
			Detail: "Linux strict runner host",
		})
	} else {
		report.Runner = append(report.Runner, Check{
			Name:   "operating system",
			Status: StatusUnavailable,
			Detail: "strict Firecracker/KVM execution is Linux-only (ADR-0022); dispatch to a customer-owned Linux KVM runner",
		})
		report.Notes = append(report.Notes,
			"Docker, WSL2 and namespace modes are development/CI only and never satisfy the strict profile")
	}

	kvm := checkKVM()
	report.Runner = append(report.Runner, kvm)
	firecracker := checkBinary("firecracker", "Firecracker VMM")
	jailer := checkBinary("jailer", "Firecracker jailer")
	report.Runner = append(report.Runner, firecracker, jailer)
	report.Runner = append(report.Runner, checkGuestImage(a.env.getenv))

	switch {
	case hasBlockingFailure(report.Client):
		report.Verdict = VerdictRunnerIneligible
	case runtime.GOOS == "linux" && kvm.Status == StatusOK &&
		firecracker.Status == StatusOK && jailer.Status == StatusOK:
		report.Verdict = VerdictStrictEligible
		report.Strict = true
	case runtime.GOOS == "linux":
		report.Verdict = VerdictDevOnly
	default:
		report.Verdict = VerdictClientReady
	}
	return report
}

func (a *App) controlPlaneCheck(ctx context.Context) Check {
	base := strings.TrimSpace(a.env.getenv("WORKFLO_API_URL"))
	if base == "" {
		return Check{
			Name:   "control plane",
			Status: StatusNotConfigured,
			Detail: "no WORKFLO_API_URL set; offline `verify` still works",
		}
	}
	ctx, cancel := context.WithTimeout(ctx, 2*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, strings.TrimRight(base, "/")+"/v1/health", nil)
	if err != nil {
		return Check{Name: "control plane", Status: StatusDegraded, Detail: "invalid URL"}
	}
	req.Header.Set("User-Agent", "workflo-cli/"+a.env.Version.Version)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return Check{Name: "control plane", Status: StatusDegraded, Detail: "unreachable: " + err.Error()}
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return Check{Name: "control plane", Status: StatusDegraded, Detail: "health returned HTTP " + strconv.Itoa(resp.StatusCode)}
	}
	return Check{Name: "control plane", Status: StatusOK, Detail: "reachable"}
}

func checkKVM() Check {
	if runtime.GOOS != "linux" {
		return Check{
			Name:   "KVM",
			Status: StatusUnavailable,
			Detail: "/dev/kvm is a Linux KVM interface; not available on this host",
		}
	}
	f, err := os.OpenFile("/dev/kvm", os.O_RDWR, 0)
	if err != nil {
		if os.IsNotExist(err) {
			return Check{Name: "KVM", Status: StatusUnavailable, Detail: "/dev/kvm is absent"}
		}
		return Check{Name: "KVM", Status: StatusUnavailable, Detail: "/dev/kvm is not read-write for this user: " + err.Error()}
	}
	f.Close()
	return Check{Name: "KVM", Status: StatusOK, Detail: "/dev/kvm is present and read-write"}
}

func checkBinary(name, label string) Check {
	path, err := exec.LookPath(name)
	if err != nil {
		return Check{
			Name:   name,
			Status: StatusNotConfigured,
			Detail: label + " not found on PATH; pinned artifact identity is required for strict runs",
		}
	}
	return Check{Name: name, Status: StatusOK, Detail: path}
}

func checkGuestImage(getenv func(string) string) Check {
	if getenv("WORKFLO_GUEST_IMAGE") == "" {
		return Check{
			Name:   "guest image",
			Status: StatusNotConfigured,
			Detail: "no pinned guest image configured (WORKFLO_GUEST_IMAGE)",
		}
	}
	return Check{Name: "guest image", Status: StatusOK, Detail: "configured by environment"}
}

func hasBlockingFailure(checks []Check) bool {
	for _, c := range checks {
		if c.Blocking && c.Status == StatusUnavailable {
			return true
		}
	}
	return false
}

func renderDoctor(r DoctorReport) string {
	var b strings.Builder
	b.WriteString("Workflo doctor\n\n")
	b.WriteString("Client:\n")
	for _, c := range r.Client {
		b.WriteString("  " + statusMark(c.Status) + " " + c.Name + ": " + c.Detail + "\n")
	}
	b.WriteString("\nRunner:\n")
	for _, c := range r.Runner {
		b.WriteString("  " + statusMark(c.Status) + " " + c.Name + ": " + c.Detail + "\n")
	}
	for _, note := range r.Notes {
		b.WriteString("  ! " + note + "\n")
	}
	b.WriteString("\nSTATUS: " + r.Verdict + "\n")
	if r.Strict {
		b.WriteString("Strict local execution is available on this host.\n")
	} else if r.Verdict == VerdictClientReady {
		b.WriteString("This machine is a client only: strict runs dispatch to a customer-owned Linux KVM runner.\n")
	}
	return strings.TrimRight(b.String(), "\n")
}

func statusMark(status string) string {
	switch status {
	case StatusOK:
		return "+"
	case StatusDegraded:
		return "~"
	case StatusNotConfigured:
		return "o"
	default:
		return "!"
	}
}
