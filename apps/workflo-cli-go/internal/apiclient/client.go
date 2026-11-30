// Package apiclient is the CLI's HTTP transport to the Workflo control plane.
//
// Scope: timeouts, request IDs, cancellation, the stable M1 error envelope and
// error classification. It adds no automatic retries: a retry is only safe
// with an idempotency key, which is a command-level decision (DS-03).
//
// It never logs headers or request bodies, and it bounds response reads so a
// misbehaving server cannot exhaust CLI memory.
package apiclient

import (
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/apperr"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/version"
)

// DefaultTimeout bounds a single control-plane call.
const DefaultTimeout = 15 * time.Second

// maxErrorBody bounds how much of an error response is read.
const maxErrorBody = 64 << 10

// Options configures a Client. Token is resolved per request so a refresh can
// rotate it without rebuilding the client.
type Options struct {
	BaseURL      string
	TokenFunc    func(ctx context.Context) (string, error)
	Timeout      time.Duration
	UserAgent    string
	HTTPClient   *http.Client
	NewRequestID func() string
}

// Client is a control-plane transport.
type Client struct {
	base         *url.URL
	http         *http.Client
	tokenFunc    func(ctx context.Context) (string, error)
	timeout      time.Duration
	userAgent    string
	newRequestID func() string
}

// New validates the base URL and builds a client. A URL carrying userinfo is
// rejected so credentials cannot be smuggled through the endpoint setting.
func New(opts Options) (*Client, error) {
	raw := strings.TrimSpace(opts.BaseURL)
	if raw == "" {
		return nil, apperr.Configf("no control-plane URL configured").
			WithHint("set WORKFLO_API_URL or `workflo auth login`")
	}
	parsed, err := url.Parse(raw)
	if err != nil {
		return nil, apperr.Configf("invalid control-plane URL %q: %v", raw, err)
	}
	if parsed.Scheme != "http" && parsed.Scheme != "https" {
		return nil, apperr.Configf("control-plane URL must be http or https, got %q", parsed.Scheme)
	}
	if parsed.User != nil {
		return nil, apperr.Configf("control-plane URL must not embed credentials")
	}
	if parsed.Host == "" {
		return nil, apperr.Configf("control-plane URL %q has no host", raw)
	}

	hc := opts.HTTPClient
	if hc == nil {
		hc = &http.Client{}
	}
	timeout := opts.Timeout
	if timeout <= 0 {
		timeout = DefaultTimeout
	}
	ua := opts.UserAgent
	if ua == "" {
		ua = "workflo-cli/" + version.Version
	}
	newID := opts.NewRequestID
	if newID == nil {
		newID = RequestID
	}
	return &Client{
		base:         parsed,
		http:         hc,
		tokenFunc:    opts.TokenFunc,
		timeout:      timeout,
		userAgent:    ua,
		newRequestID: newID,
	}, nil
}

// RequestID returns a fresh correlation identifier.
func RequestID() string {
	var b [16]byte
	if _, err := rand.Read(b[:]); err != nil {
		return "req_unknown"
	}
	return "req_" + hex.EncodeToString(b[:])
}

// ResponseError is a non-2xx control-plane response.
type ResponseError struct {
	Operation     string
	StatusCode    int
	Code          string
	Message       string
	Retryable     bool
	CorrelationID string
	RequestID     string
}

func (e *ResponseError) Error() string {
	parts := []string{fmt.Sprintf("%s: HTTP %d", e.Operation, e.StatusCode)}
	if e.Code != "" {
		parts = append(parts, e.Code)
	}
	if e.Message != "" {
		parts = append(parts, e.Message)
	}
	if e.RequestID != "" {
		parts = append(parts, "request_id="+e.RequestID)
	}
	return strings.Join(parts, " ")
}

// Kind classifies the response for the CLI error taxonomy.
func (e *ResponseError) Kind() apperr.Kind {
	switch {
	case e.StatusCode == http.StatusUnauthorized:
		return apperr.KindAuthentication
	case e.StatusCode == http.StatusForbidden:
		return apperr.KindAuthorization
	case e.StatusCode == http.StatusNotFound:
		return apperr.KindAdmission
	case e.StatusCode == http.StatusConflict:
		return apperr.KindAdmission
	case e.StatusCode == http.StatusTooManyRequests:
		return apperr.KindInfrastructure
	case e.StatusCode >= 500:
		return apperr.KindInfrastructure
	default:
		return apperr.KindUsage
	}
}

// GetJSON performs a GET and decodes a JSON response into out.
func (c *Client) GetJSON(ctx context.Context, path string, out any) error {
	return c.do(ctx, http.MethodGet, path, nil, out, "")
}

// PostJSON performs a POST. idempotencyKey, when set, is sent as
// Idempotency-Key so a retry cannot create a duplicate run.
func (c *Client) PostJSON(ctx context.Context, path string, in, out any, idempotencyKey string) error {
	return c.do(ctx, http.MethodPost, path, in, out, idempotencyKey)
}

func (c *Client) do(ctx context.Context, method, path string, in, out any, idempotencyKey string) error {
	ctx, cancel := context.WithTimeout(ctx, c.timeout)
	defer cancel()

	endpoint, err := c.resolve(path)
	if err != nil {
		return err
	}

	var body io.Reader
	if in != nil {
		encoded, encErr := json.Marshal(in)
		if encErr != nil {
			return apperr.Infraf("cannot encode request body: %v", encErr)
		}
		body = bytes.NewReader(encoded)
	}

	req, err := http.NewRequestWithContext(ctx, method, endpoint, body)
	if err != nil {
		return apperr.Infraf("cannot build request: %v", err)
	}
	requestID := c.newRequestID()
	req.Header.Set("Accept", "application/json")
	req.Header.Set("User-Agent", c.userAgent)
	req.Header.Set("X-Request-ID", requestID)
	req.Header.Set("X-Workflo-CLI", version.CLIAPI)
	if in != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if idempotencyKey != "" {
		req.Header.Set("Idempotency-Key", idempotencyKey)
	}
	if c.tokenFunc != nil {
		token, tokenErr := c.tokenFunc(ctx)
		if tokenErr != nil {
			return tokenErr
		}
		if token != "" {
			req.Header.Set("Authorization", "Bearer "+token)
		}
	}

	op := method + " " + path
	resp, err := c.http.Do(req)
	if err != nil {
		if errors.Is(err, context.Canceled) || errors.Is(err, context.DeadlineExceeded) {
			return fmt.Errorf("%s: %w", op, err)
		}
		// net/http errors do not include the Authorization header, so this is
		// safe to surface; still avoid dumping the URL query.
		return apperr.Infraf("%s: %v", op, err)
	}
	defer resp.Body.Close()

	if resp.StatusCode < 200 || resp.StatusCode > 299 {
		return decodeError(op, requestID, resp)
	}
	if out == nil || resp.StatusCode == http.StatusNoContent {
		return nil
	}
	dec := json.NewDecoder(io.LimitReader(resp.Body, maxErrorBody))
	if err := dec.Decode(out); err != nil {
		return apperr.Infraf("%s: malformed JSON response from control plane", op)
	}
	return nil
}

func (c *Client) resolve(path string) (string, error) {
	rel, err := url.Parse(path)
	if err != nil {
		return "", apperr.Usagef("invalid API path %q", path)
	}
	if rel.IsAbs() || rel.Host != "" {
		return "", apperr.Usagef("API path must be relative, got %q", path)
	}
	base := *c.base
	base.Path = strings.TrimRight(base.Path, "/") + "/" + strings.TrimLeft(rel.Path, "/")
	base.RawQuery = rel.RawQuery
	return base.String(), nil
}

func decodeError(op, requestID string, resp *http.Response) error {
	raw, _ := io.ReadAll(io.LimitReader(resp.Body, maxErrorBody))
	out := &ResponseError{Operation: op, StatusCode: resp.StatusCode, RequestID: requestID}

	var envelope struct {
		Error struct {
			Code          string `json:"code"`
			Message       string `json:"message"`
			Retryable     bool   `json:"retryable"`
			CorrelationID string `json:"correlation_id"`
		} `json:"error"`
	}
	if err := json.Unmarshal(raw, &envelope); err == nil && envelope.Error.Code != "" {
		out.Code = envelope.Error.Code
		out.Message = envelope.Error.Message
		out.Retryable = envelope.Error.Retryable
		out.CorrelationID = envelope.Error.CorrelationID
	} else {
		// FastAPI's default HTTPException shape is {"detail": ...}, while
		// structured services use {"error": {...}}. Preserve safe string
		// details so operators can distinguish a 409 idempotency conflict
		// from an unrelated admission failure without dumping response bodies.
		var fastAPI struct {
			Detail any `json:"detail"`
		}
		if err := json.Unmarshal(raw, &fastAPI); err == nil {
			switch detail := fastAPI.Detail.(type) {
			case string:
				out.Message = detail
				if detail == "IDEMPOTENCY_CONFLICT" {
					out.Code = detail
				}
			case map[string]any:
				if code, ok := detail["error"].(string); ok {
					out.Code = code
				}
				if description, ok := detail["error_description"].(string); ok {
					out.Message = description
				}
			}
		}
		if out.Message == "" {
			out.Message = "control plane returned an unstructured error"
		}
	}
	return out
}
