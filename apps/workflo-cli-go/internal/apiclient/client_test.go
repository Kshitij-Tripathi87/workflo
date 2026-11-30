package apiclient

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/apperr"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/exitcode"
)

func newClient(t *testing.T, baseURL string, opts ...func(*Options)) *Client {
	t.Helper()
	o := Options{
		BaseURL:   baseURL,
		TokenFunc: func(context.Context) (string, error) { return "token-123", nil },
		Timeout:   2 * time.Second,
	}
	for _, fn := range opts {
		fn(&o)
	}
	c, err := New(o)
	if err != nil {
		t.Fatalf("New: %v", err)
	}
	return c
}

func TestGetSendsIdentityHeaders(t *testing.T) {
	var gotReqID, gotAuth, gotUA, gotCLI string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotReqID = r.Header.Get("X-Request-ID")
		gotAuth = r.Header.Get("Authorization")
		gotUA = r.Header.Get("User-Agent")
		gotCLI = r.Header.Get("X-Workflo-CLI")
		if r.URL.Path != "/v2/me" {
			t.Errorf("path = %q", r.URL.Path)
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(map[string]any{"id": "user_1"})
	}))
	defer srv.Close()

	var out struct {
		ID string `json:"id"`
	}
	if err := newClient(t, srv.URL).GetJSON(context.Background(), "/v2/me", &out); err != nil {
		t.Fatalf("GetJSON: %v", err)
	}
	if out.ID != "user_1" {
		t.Fatalf("decoded id = %q", out.ID)
	}
	if !strings.HasPrefix(gotReqID, "req_") {
		t.Errorf("X-Request-ID = %q", gotReqID)
	}
	if gotAuth != "Bearer token-123" {
		t.Errorf("Authorization = %q", gotAuth)
	}
	if !strings.HasPrefix(gotUA, "workflo-cli/") {
		t.Errorf("User-Agent = %q", gotUA)
	}
	if gotCLI == "" {
		t.Error("X-Workflo-CLI missing")
	}
}

func TestPostSendsIdempotencyKey(t *testing.T) {
	var gotKey string
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		gotKey = r.Header.Get("Idempotency-Key")
		w.WriteHeader(http.StatusCreated)
		json.NewEncoder(w).Encode(map[string]any{"run_id": "run_1"})
	}))
	defer srv.Close()

	var out map[string]any
	if err := newClient(t, srv.URL).PostJSON(context.Background(), "/v2/runs", map[string]any{"a": 1}, &out, "idem-1"); err != nil {
		t.Fatalf("PostJSON: %v", err)
	}
	if gotKey != "idem-1" {
		t.Fatalf("Idempotency-Key = %q", gotKey)
	}
	if out["run_id"] != "run_1" {
		t.Fatalf("out = %v", out)
	}
}

func TestErrorEnvelopeIsClassified(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusUnauthorized)
		w.Write([]byte(`{"error":{"code":"UNAUTHENTICATED","message":"token expired","retryable":false,"correlation_id":"corr_1"}}`))
	}))
	defer srv.Close()

	err := newClient(t, srv.URL).GetJSON(context.Background(), "/v2/me", nil)
	var respErr *ResponseError
	if !errors.As(err, &respErr) {
		t.Fatalf("err = %T %v, want *ResponseError", err, err)
	}
	if respErr.Code != "UNAUTHENTICATED" || respErr.StatusCode != 401 {
		t.Fatalf("respErr = %+v", respErr)
	}
	if respErr.Kind() != apperr.KindAuthentication {
		t.Fatalf("kind = %s", respErr.Kind())
	}
	if !strings.Contains(err.Error(), "request_id=req_") {
		t.Errorf("error should carry the request id: %v", err)
	}
}

func TestServerErrorIsInfrastructureAndNotRetried(t *testing.T) {
	var hits atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		hits.Add(1)
		w.WriteHeader(http.StatusInternalServerError)
		w.Write([]byte(`not json`))
	}))
	defer srv.Close()

	err := newClient(t, srv.URL).GetJSON(context.Background(), "/v1/health", nil)
	if got := apperr.ExitCode(err); got != exitcode.InfrastructureError {
		t.Fatalf("exit code = %d, want 6", int(got))
	}
	if hits.Load() != 1 {
		t.Fatalf("server hit %d times; the foundation must not retry blindly", hits.Load())
	}
	if !strings.Contains(err.Error(), "unstructured error") {
		t.Fatalf("non-JSON error body should be described, not echoed: %v", err)
	}
}

func TestTimeoutCancelsRequest(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		time.Sleep(300 * time.Millisecond)
	}))
	defer srv.Close()

	c := newClient(t, srv.URL, func(o *Options) { o.Timeout = 30 * time.Millisecond })
	err := c.GetJSON(context.Background(), "/slow", nil)
	if !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("err = %v, want deadline exceeded", err)
	}
	if got := apperr.ExitCode(err); got != exitcode.InfrastructureError {
		t.Fatalf("exit code = %d", int(got))
	}
}

func TestCallerCancellationIsCanceledExit(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		time.Sleep(200 * time.Millisecond)
	}))
	defer srv.Close()

	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	err := newClient(t, srv.URL).GetJSON(ctx, "/slow", nil)
	if got := apperr.ExitCode(err); got != exitcode.Canceled {
		t.Fatalf("exit code = %d, want 130 (err=%v)", int(got), err)
	}
}

func TestNewRejectsUnsafeURLs(t *testing.T) {
	cases := []string{
		"",
		"ftp://example.com",
		"https://user:pass@example.com",
		"not a url",
	}
	for _, base := range cases {
		if _, err := New(Options{BaseURL: base}); err == nil {
			t.Errorf("New(%q) accepted an unsafe URL", base)
		}
	}
}

func TestAbsolutePathRejected(t *testing.T) {
	c := newClient(t, "http://127.0.0.1:1")
	err := c.GetJSON(context.Background(), "https://evil.example/v2/me", nil)
	if got := apperr.ExitCode(err); got != exitcode.ConfigurationError {
		t.Fatalf("exit code = %d (err=%v)", int(got), err)
	}
}

func TestNoContentResponseIsNotDecoded(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusNoContent)
	}))
	defer srv.Close()

	if err := newClient(t, srv.URL).GetJSON(context.Background(), "/v2/runs/x", &struct{}{}); err != nil {
		t.Fatalf("204 must not require a body: %v", err)
	}
}
