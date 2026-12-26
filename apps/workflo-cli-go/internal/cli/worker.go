package cli

import (
	"context"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/url"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
)

var (
	workerUUIDPattern   = regexp.MustCompile(`^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$`)
	workerKeyIDPattern  = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`)
	workerDigestPattern = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)
)

func runWorker(args []string, out, errOut io.Writer) int {
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") ||
		len(args) == 2 && args[0] == "up" && (args[1] == "--help" || args[1] == "-h") {
		_, err := fmt.Fprint(out, "Usage: workflo worker up [--python <executable>] [--dry-run]\n\nStarts the pre-enrolled graph worker in continuous watch mode. It does not enroll a host, install Python packages, or provision KVM. Configure the WORKFLO_CONTROL_ORIGIN, WORKFLO_ORG_ID, WORKFLO_PROJECT_ID, WORKFLO_RUNNER_ID, WORKFLO_POLICY_DIGEST, WORKFLO_RUNNER_KEY_FILE and WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON environment variables first.\n")
		if err != nil {
			fmt.Fprintln(errOut, "error: could not write worker help")
			return 6
		}
		return 0
	}
	if len(args) == 0 || args[0] != "up" {
		fmt.Fprintln(errOut, "error: use workflo worker up")
		return ConfigurationError
	}
	var python string
	dryRun := false
	seen := make(map[string]bool)
	for i := 1; i < len(args); i++ {
		switch args[i] {
		case "--python":
			if seen["python"] || i+1 >= len(args) || strings.HasPrefix(args[i+1], "--") {
				fmt.Fprintln(errOut, "error: invalid worker up options")
				return ConfigurationError
			}
			seen["python"] = true
			i++
			python = args[i]
		case "--dry-run":
			if seen["dry-run"] {
				fmt.Fprintln(errOut, "error: duplicate --dry-run")
				return ConfigurationError
			}
			seen["dry-run"] = true
			dryRun = true
		default:
			fmt.Fprintln(errOut, "error: invalid worker up options")
			return ConfigurationError
		}
	}
	if err := validateGraphWorkerEnvironment(os.Environ()); err != nil {
		fmt.Fprintln(errOut, "error: graph worker configuration is incomplete or unsafe")
		return ConfigurationError
	}
	if python == "" {
		python = os.Getenv("WORKFLO_PYTHON")
	}
	if python == "" {
		if runtime.GOOS == "windows" {
			python = "python"
		} else {
			python = "python3"
		}
	}
	resolved, err := exec.LookPath(python)
	if err != nil {
		fmt.Fprintln(errOut, "error: Python executable was not found; install the worker graph extra and configure WORKFLO_PYTHON")
		return ConfigurationError
	}
	if dryRun {
		_, err := fmt.Fprintf(out, "Graph worker configuration valid.\nPython: %s\nMode: continuous watch\nRunner: %s\nNo worker was started.\n",
			resolved, strings.ToLower(os.Getenv("WORKFLO_RUNNER_ID")))
		if err != nil {
			fmt.Fprintln(errOut, "error: could not write worker plan")
			return 6
		}
		return 0
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	command := exec.CommandContext(ctx, resolved, "-m", "workflo_worker_host.agent_graph", "--watch")
	command.Env = os.Environ()
	command.Stdin, command.Stdout, command.Stderr = os.Stdin, os.Stdout, os.Stderr
	if err := command.Run(); err != nil {
		if ctx.Err() != nil {
			return 130
		}
		if exit, ok := err.(*exec.ExitError); ok {
			if code := exit.ExitCode(); code >= 1 && code <= 125 {
				return code
			}
		}
		fmt.Fprintln(errOut, "error: graph worker process could not be started or stopped cleanly")
		return 1
	}
	return 0
}

func validateGraphWorkerEnvironment(entries []string) error {
	env := make(map[string]string, len(entries))
	for _, entry := range entries {
		parts := strings.SplitN(entry, "=", 2)
		if len(parts) == 2 {
			env[parts[0]] = parts[1]
		}
	}
	for _, name := range []string{"WORKFLO_CONTROL_ORIGIN", "WORKFLO_ORG_ID", "WORKFLO_PROJECT_ID",
		"WORKFLO_RUNNER_ID", "WORKFLO_POLICY_DIGEST", "WORKFLO_RUNNER_KEY_FILE", "WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON"} {
		if strings.TrimSpace(env[name]) == "" {
			return fmt.Errorf("required environment missing")
		}
	}
	for _, name := range []string{"WORKFLO_ORG_ID", "WORKFLO_PROJECT_ID", "WORKFLO_RUNNER_ID"} {
		if !workerUUIDPattern.MatchString(env[name]) || strings.EqualFold(env[name], "00000000-0000-0000-0000-000000000000") {
			return fmt.Errorf("invalid UUID")
		}
	}
	if !workerDigestPattern.MatchString(env["WORKFLO_POLICY_DIGEST"]) {
		return fmt.Errorf("invalid policy digest")
	}
	if err := validateWorkerOrigin(env["WORKFLO_CONTROL_ORIGIN"]); err != nil {
		return err
	}
	if err := validatePrivateKeyFile(env["WORKFLO_RUNNER_KEY_FILE"]); err != nil {
		return err
	}
	if err := validateAssignmentKeyring(env["WORKFLO_ASSIGNMENT_PUBLIC_KEYS_JSON"]); err != nil {
		return err
	}
	if ca := env["WORKFLO_CONTROL_CA_FILE"]; ca != "" {
		if err := validateRegularPath(ca, false); err != nil {
			return err
		}
	}
	if root := env["WORKFLO_GRAPH_INPUT_DIR"]; root != "" {
		if err := validateRegularPath(root, true); err != nil {
			return err
		}
	}
	return nil
}

func validateWorkerOrigin(raw string) error {
	parsed, err := url.Parse(raw)
	if err != nil || parsed.Hostname() == "" || parsed.User != nil || parsed.RawQuery != "" ||
		parsed.Fragment != "" || (parsed.Path != "" && parsed.Path != "/") {
		return fmt.Errorf("invalid origin")
	}
	switch parsed.Scheme {
	case "https":
	case "http":
		ip := net.ParseIP(parsed.Hostname())
		if ip == nil || !ip.IsLoopback() {
			return fmt.Errorf("insecure origin")
		}
	default:
		return fmt.Errorf("unsupported scheme")
	}
	return nil
}

func validateRegularPath(raw string, directory bool) error {
	if !filepath.IsAbs(raw) {
		return fmt.Errorf("path must be absolute")
	}
	clean := filepath.Clean(raw)
	resolved, err := filepath.EvalSymlinks(clean)
	if err != nil || resolved != clean {
		return fmt.Errorf("path must not traverse symlinks")
	}
	info, err := os.Stat(clean)
	if err != nil {
		return fmt.Errorf("path unavailable")
	}
	if directory && !info.IsDir() || !directory && !info.Mode().IsRegular() {
		return fmt.Errorf("unexpected path type")
	}
	return nil
}

func validatePrivateKeyFile(raw string) error {
	if err := validateRegularPath(raw, false); err != nil {
		return err
	}
	info, err := os.Stat(raw)
	if err != nil || info.Size() < 64 || info.Size() > 66 {
		return fmt.Errorf("invalid key size")
	}
	if runtime.GOOS != "windows" && info.Mode().Perm()&0o077 != 0 {
		return fmt.Errorf("private key must be owner-only")
	}
	contents, err := os.ReadFile(raw)
	if err != nil {
		return fmt.Errorf("private key unreadable")
	}
	value := strings.TrimSpace(string(contents))
	if len(value) != 64 {
		return fmt.Errorf("invalid private key material")
	}
	if _, err := hex.DecodeString(value); err != nil {
		return fmt.Errorf("invalid private key material")
	}
	return nil
}

func validateAssignmentKeyring(raw string) error {
	if len(raw) == 0 || len(raw) > 16384 {
		return fmt.Errorf("invalid keyring size")
	}
	decoder := json.NewDecoder(strings.NewReader(raw))
	opening, err := decoder.Token()
	if err != nil || opening != json.Delim('{') {
		return fmt.Errorf("keyring must be object")
	}
	seen, count := map[string]bool{}, 0
	for decoder.More() {
		token, err := decoder.Token()
		if err != nil {
			return fmt.Errorf("invalid keyring")
		}
		keyID, ok := token.(string)
		if !ok || !workerKeyIDPattern.MatchString(keyID) || seen[keyID] {
			return fmt.Errorf("invalid key ID")
		}
		seen[keyID] = true
		var encoded string
		if err := decoder.Decode(&encoded); err != nil || len(encoded) != 64 {
			return fmt.Errorf("invalid public key")
		}
		rawKey, err := hex.DecodeString(encoded)
		if err != nil || len(rawKey) != 32 || encoded != strings.ToLower(encoded) {
			return fmt.Errorf("invalid public key")
		}
		count++
	}
	closing, err := decoder.Token()
	if err != nil || closing != json.Delim('}') || count == 0 {
		return fmt.Errorf("empty keyring")
	}
	if decoder.Decode(new(any)) != io.EOF {
		return fmt.Errorf("trailing keyring data")
	}
	return nil
}
