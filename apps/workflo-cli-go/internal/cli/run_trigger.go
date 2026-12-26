package cli

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"

	"github.com/Kshitij-Tripathi87/workflo/apps/workflo-cli-go/internal/auth"
)

var (
	triggerUUIDPattern   = regexp.MustCompile(`^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$`)
	triggerDigestPattern = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)
)

type triggerOptions struct {
	org, project, repo, commit, key string
	jsonOutput                      bool
}
type triggerPolicy struct {
	repository, profile, pool, digest string
}
type admissionResult struct {
	RunID     string `json:"run_id"`
	AttemptID string `json:"attempt_id"`
	State     string `json:"state"`
}
type triggerAdmission struct {
	SchemaVersion string `json:"schema_version"`
	ProjectID     string `json:"project_id"`
	Repository    string `json:"repository"`
	Commit        string `json:"commit"`
	PolicyDigest  string `json:"policy_digest"`
	Profile       string `json:"profile"`
	Pool          string `json:"pool"`
}

func parseTriggerOptions(args []string) (triggerOptions, error) {
	var o triggerOptions
	seen := map[string]bool{}
	for i := 0; i < len(args); i++ {
		flag := args[i]
		if seen[flag] {
			return o, fmt.Errorf("duplicate option")
		}
		seen[flag] = true
		switch flag {
		case "--org", "--project", "--repo", "--ref", "--key":
			if i+1 >= len(args) || strings.HasPrefix(args[i+1], "--") {
				return o, fmt.Errorf("missing value")
			}
			i++
			switch flag {
			case "--org":
				o.org = args[i]
			case "--project":
				o.project = args[i]
			case "--repo":
				o.repo = args[i]
			case "--ref":
				o.commit = args[i]
			case "--key":
				o.key = args[i]
			}
		case "--json":
			o.jsonOutput = true
		default:
			return o, fmt.Errorf("unsupported option")
		}
	}
	if !seen["--org"] || !seen["--project"] || !seen["--repo"] || !seen["--ref"] || !seen["--key"] {
		return o, fmt.Errorf("required option missing")
	}
	for _, id := range []string{o.org, o.project, o.key} {
		if !triggerUUIDPattern.MatchString(id) || strings.EqualFold(id, "00000000-0000-0000-0000-000000000000") {
			return o, fmt.Errorf("invalid UUID")
		}
	}
	o.org, o.project, o.key = strings.ToLower(o.org), strings.ToLower(o.project), strings.ToLower(o.key)
	match := githubRepo.FindStringSubmatch(o.repo)
	if len(match) != 3 {
		return o, fmt.Errorf("repository must be an HTTPS GitHub URL")
	}
	name := strings.TrimSuffix(match[2], ".git")
	if name == "" || name == "." || name == ".." || strings.HasSuffix(name, ".git") || strings.Contains(match[1], "--") {
		return o, fmt.Errorf("invalid repository")
	}
	o.repo = match[1] + "/" + name
	if !fullCommit.MatchString(o.commit) || o.commit == strings.Repeat("0", 40) {
		return o, fmt.Errorf("full non-zero lowercase commit SHA required")
	}
	return o, nil
}

func runTrigger(args []string, out, errOut io.Writer) int {
	if len(args) == 1 && (args[0] == "--help" || args[0] == "-h") {
		_, err := fmt.Fprint(out, "Usage: workflo run trigger --org <UUID> --project <UUID> --repo <GitHub HTTPS URL> --ref <40-character commit SHA> --key <UUID> [--json]\n\nThe policy is read from the control plane. Reuse the same --key when retrying an unconfirmed submission. Admission is not execution or a QA verdict.\n")
		if err != nil {
			fmt.Fprintln(errOut, "error: could not write run trigger help")
			return 6
		}
		return 0
	}
	o, err := parseTriggerOptions(args)
	if err != nil {
		fmt.Fprintln(errOut, "error: run trigger requires valid --org, --project, --repo, --ref and --key options")
		return ConfigurationError
	}
	ctx, cancel := context.WithTimeout(context.Background(), 45*time.Second)
	defer cancel()
	store := auth.NewKeyringStore()
	token, err := auth.RenewAccessToken(ctx, store, workfloOAuthClientID, workfloOAuthScopes)
	if err != nil {
		fmt.Fprintln(errOut, "error: authentication is unavailable; run workflo auth login again")
		return AuthenticationError
	}
	session, found, err := store.Load()
	if err != nil || !found {
		fmt.Fprintln(errOut, "error: authentication session is unavailable; run workflo auth login")
		return AuthenticationError
	}
	client := newAuthenticatedAPIClient()
	defer client.CloseIdleConnections()
	policy, err := readPinnedPolicy(ctx, client, session.BaseURL, token.AccessToken, o)
	if err != nil {
		fmt.Fprintln(errOut, "error: could not read and validate the project's pinned runner policy")
		return 1
	}
	if policy.repository != o.repo {
		fmt.Fprintln(errOut, "error: requested repository does not match the project's pinned policy")
		return ConfigurationError
	}
	body, err := json.Marshal(triggerAdmission{
		SchemaVersion: "2", ProjectID: o.project, Repository: policy.repository,
		Commit: o.commit, PolicyDigest: policy.digest, Profile: policy.profile, Pool: policy.pool,
	})
	if err != nil {
		fmt.Fprintln(errOut, "error: could not encode run admission")
		return 6
	}
	endpoint := strings.TrimRight(session.BaseURL, "/") + "/v2/runs?org=" + url.QueryEscape(o.org)
	request, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint, bytes.NewReader(body))
	if err != nil {
		fmt.Fprintln(errOut, "error: could not construct run admission request")
		return 6
	}
	request.Header.Set("Authorization", "Bearer "+token.AccessToken)
	request.Header.Set("Content-Type", "application/json")
	request.Header.Set("Accept", "application/json")
	request.Header.Set("Idempotency-Key", o.key)
	// Do not automatically retry an admission request: an interrupted response is ambiguous.
	// The operator must inspect run history and retry with the same idempotency key.
	response, err := client.Do(request)
	if err != nil {
		fmt.Fprintln(errOut, "error: submission unconfirmed; inspect run history and retry with the same --key")
		return 1
	}
	defer response.Body.Close()
	responseData, err := readBoundedJSON(response.Body)
	if err != nil {
		fmt.Fprintln(errOut, "error: control plane returned an invalid admission response")
		return 1
	}
	if response.StatusCode != http.StatusOK && response.StatusCode != http.StatusCreated {
		fmt.Fprintf(errOut, "error: run admission rejected (HTTP %d)\n", response.StatusCode)
		return 1
	}
	var admitted admissionResult
	if err := json.Unmarshal(responseData, &admitted); err != nil ||
		!triggerUUIDPattern.MatchString(admitted.RunID) ||
		!triggerUUIDPattern.MatchString(admitted.AttemptID) || admitted.State != "ADMITTED" {
		fmt.Fprintln(errOut, "error: control plane returned an unexpected admission response")
		return 1
	}
	admitted.RunID, admitted.AttemptID = strings.ToLower(admitted.RunID), strings.ToLower(admitted.AttemptID)
	if o.jsonOutput {
		if err := json.NewEncoder(out).Encode(admitted); err != nil {
			fmt.Fprintln(errOut, "error: could not write admission result")
			return 6
		}
		return 0
	}
	if _, err := fmt.Fprintf(out,
		"Run admitted: %s\nAttempt: %s\nState: ADMITTED\nRepository: %s\nCommit: %s\n\nAdmission does not mean a worker has executed the run or that QA has passed. Inspect run status and its evidence separately.\n",
		admitted.RunID, admitted.AttemptID, o.repo, o.commit); err != nil {
		fmt.Fprintln(errOut, "error: could not write admission result")
		return 6
	}
	return 0
}

func newAuthenticatedAPIClient() *http.Client {
	transport := &http.Transport{
		Proxy:               nil,
		DialContext:         (&net.Dialer{Timeout: 5 * time.Second, KeepAlive: 20 * time.Second}).DialContext,
		TLSHandshakeTimeout: 5 * time.Second, ResponseHeaderTimeout: 10 * time.Second,
		MaxResponseHeaderBytes: 8192, DisableCompression: true,
	}
	return &http.Client{Transport: transport, Timeout: 15 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
}

func readPinnedPolicy(ctx context.Context, client *http.Client, origin, accessToken string, o triggerOptions) (triggerPolicy, error) {
	endpoint := strings.TrimRight(origin, "/") + "/v2/projects/" + url.PathEscape(o.project) +
		"/policy?org=" + url.QueryEscape(o.org)
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, endpoint, nil)
	if err != nil {
		return triggerPolicy{}, err
	}
	request.Header.Set("Authorization", "Bearer "+accessToken)
	request.Header.Set("Accept", "application/json")
	response, err := client.Do(request)
	if err != nil {
		return triggerPolicy{}, err
	}
	defer response.Body.Close()
	data, err := readBoundedJSON(response.Body)
	if err != nil || response.StatusCode != http.StatusOK {
		return triggerPolicy{}, fmt.Errorf("policy unavailable")
	}
	var pin struct {
		Digest string         `json:"digest"`
		Policy map[string]any `json:"policy"`
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.UseNumber()
	if err := decoder.Decode(&pin); err != nil || pin.Policy == nil {
		return triggerPolicy{}, fmt.Errorf("pinned policy missing")
	}
	digest, err := canonicalDigest(pin.Policy)
	if err != nil || digest != pin.Digest || !triggerDigestPattern.MatchString(pin.Digest) {
		return triggerPolicy{}, fmt.Errorf("pinned policy digest mismatch")
	}
	repository, _ := pin.Policy["repository"].(string)
	profile, _ := pin.Policy["profile"].(string)
	pool, _ := pin.Policy["pool"].(string)
	image, _ := pin.Policy["image"].(string)
	schema, _ := pin.Policy["schema_version"].(string)
	if schema != "2" || !triggerUUIDPattern.MatchString(pool) || !triggerDigestPattern.MatchString(image) ||
		profile != "python-pytest@1.0.0" || repository == "" {
		return triggerPolicy{}, fmt.Errorf("unsupported runner policy")
	}
	queueNumber, queueOK := pin.Policy["queue_limit"].(json.Number)
	timeoutNumber, timeoutOK := pin.Policy["timeout_seconds"].(json.Number)
	if !queueOK || !timeoutOK {
		return triggerPolicy{}, fmt.Errorf("invalid policy limits")
	}
	queueLimit, queueErr := strconv.Atoi(queueNumber.String())
	timeout, timeoutErr := strconv.Atoi(timeoutNumber.String())
	if queueErr != nil || timeoutErr != nil || queueLimit < 1 || queueLimit > 500 || timeout < 10 || timeout > 900 {
		return triggerPolicy{}, fmt.Errorf("policy limits out of range")
	}
	return triggerPolicy{repository: repository, profile: profile, pool: strings.ToLower(pool), digest: pin.Digest}, nil
}

func readBoundedJSON(reader io.Reader) ([]byte, error) {
	data, err := io.ReadAll(io.LimitReader(reader, 64*1024+1))
	if err != nil || len(data) == 0 || len(data) > 64*1024 || !json.Valid(data) {
		return nil, fmt.Errorf("response read/size error")
	}
	return data, nil
}

func canonicalDigest(value any) (string, error) {
	encoded, err := canonicalJSON(value)
	if err != nil {
		return "", err
	}
	digest := sha256.Sum256(encoded)
	return "sha256:" + hex.EncodeToString(digest[:]), nil
}

func canonicalJSON(value any) ([]byte, error) {
	var buffer bytes.Buffer
	if err := writeCanonicalJSON(&buffer, value); err != nil {
		return nil, err
	}
	return buffer.Bytes(), nil
}

func writeCanonicalJSON(buffer *bytes.Buffer, value any) error {
	switch item := value.(type) {
	case nil:
		buffer.WriteString("null")
	case bool:
		if item {
			buffer.WriteString("true")
		} else {
			buffer.WriteString("false")
		}
	case string:
		var encoded bytes.Buffer
		encoder := json.NewEncoder(&encoded)
		encoder.SetEscapeHTML(false)
		if err := encoder.Encode(item); err != nil {
			return err
		}
		buffer.Write(bytes.TrimSuffix(encoded.Bytes(), []byte("\n")))
	case json.Number:
		raw := item.String()
		if !json.Valid([]byte(raw)) {
			return fmt.Errorf("invalid number")
		}
		buffer.WriteString(raw)
	case map[string]any:
		keys := make([]string, 0, len(item))
		for key := range item {
			for i := 0; i < len(key); i++ {
				if key[i] > 0x7f {
					return fmt.Errorf("non-ASCII key")
				}
			}
			keys = append(keys, key)
		}
		sort.Strings(keys)
		buffer.WriteByte('{')
		for i, key := range keys {
			if i > 0 {
				buffer.WriteByte(',')
			}
			if err := writeCanonicalJSON(buffer, key); err != nil {
				return err
			}
			buffer.WriteByte(':')
			if err := writeCanonicalJSON(buffer, item[key]); err != nil {
				return err
			}
		}
		buffer.WriteByte('}')
	case []any:
		buffer.WriteByte('[')
		for i, nested := range item {
			if i > 0 {
				buffer.WriteByte(',')
			}
			if err := writeCanonicalJSON(buffer, nested); err != nil {
				return err
			}
		}
		buffer.WriteByte(']')
	default:
		return fmt.Errorf("unsupported canonical JSON value")
	}
	return nil
}
