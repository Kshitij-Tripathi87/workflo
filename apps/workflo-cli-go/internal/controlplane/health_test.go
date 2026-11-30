package controlplane

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestCheckHealth(t *testing.T) {
	var requests atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests.Add(1)
		if r.URL.Path != "/v1/health" || r.Method != "GET" || r.Header.Get("Authorization") != "" || r.Header.Get("Cookie") != "" {
			t.Errorf("unexpected request %s %s headers=%v", r.Method, r.URL.Path, r.Header)
		}
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprint(w, `{"status":"ok","service":"control-plane"}`)
	}))
	defer server.Close()
	if err := CheckHealth(context.Background(), server.URL, true); err != nil {
		t.Fatal(err)
	}
	if requests.Load() != 1 {
		t.Fatalf("got %d requests", requests.Load())
	}
}

func TestInvalidOriginsFailClosed(t *testing.T) {
	urls := []string{"http://127.0.0.1:1", "http://localhost:1", "http://example.com", "https://fake-secret@example.com", "https://example.com?api_key=fake-secret", "https://example.com/#fake-secret", "https://example.com/prefix", "https://example.com/%2F", "https://", "file:///etc/passwd", "https://example.com:invalid"}
	for _, u := range urls {
		t.Run(u, func(t *testing.T) {
			err := CheckHealth(context.Background(), u, true)
			if u == "http://127.0.0.1:1" {
				err = CheckHealth(context.Background(), u, false)
			}
			if err != ErrInvalidOrigin {
				t.Fatalf("expected invalid origin, got %v", err)
			}
			if strings.Contains(err.Error(), "fake-secret") {
				t.Fatal("secret leaked")
			}
		})
	}
}

func TestBadResponsesAreRejected(t *testing.T) {
	cases := []struct {
		name string
		code int
		body string
	}{
		{"wrong status", 503, `{"status":"ok","service":"control-plane"}`},
		{"wrong service", 200, `{"status":"ok","service":"something-else"}`},
		{"malformed", 200, `{`},
		{"trailing object", 200, `{"status":"ok","service":"control-plane"} {}`},
		{"oversized", 200, strings.Repeat("x", 5000)},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(tc.code); fmt.Fprint(w, tc.body) }))
			defer s.Close()
			if err := CheckHealth(context.Background(), s.URL, true); err != ErrUnavailable {
				t.Fatalf("expected unavailable, got %v", err)
			}
		})
	}
}

func TestRedirectAndInvalidTLSAreRejected(t *testing.T) {
	var destinationCalls atomic.Int32
	destination := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { destinationCalls.Add(1) }))
	defer destination.Close()
	redirect := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { http.Redirect(w, r, destination.URL, http.StatusFound) }))
	defer redirect.Close()
	if err := CheckHealth(context.Background(), redirect.URL, true); err != ErrUnavailable {
		t.Fatal(err)
	}
	if destinationCalls.Load() != 0 {
		t.Fatal("redirect was followed")
	}
	tls := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprint(w, `{"status":"ok","service":"control-plane"}`)
	}))
	defer tls.Close()
	if err := CheckHealth(context.Background(), tls.URL, false); err != ErrUnavailable {
		t.Fatalf("untrusted TLS accepted: %v", err)
	}
}

func TestCancelledRequestDoesNotSucceed(t *testing.T) {
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { <-r.Context().Done() }))
	defer s.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 50*time.Millisecond)
	defer cancel()
	start := time.Now()
	if err := CheckHealth(ctx, s.URL, true); err != ErrUnavailable {
		t.Fatalf("expected unavailable, got %v", err)
	}
	if time.Since(start) > time.Second {
		t.Fatal("request did not cancel promptly")
	}
}

func TestConcurrentHealthChecks(t *testing.T) {
	var seen atomic.Int32
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		seen.Add(1)
		fmt.Fprint(w, `{"status":"ok","service":"control-plane"}`)
	}))
	defer s.Close()
	const workers, each = 15, 3
	var wg sync.WaitGroup
	errors := make(chan error, workers*each)
	for i := 0; i < workers; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			for j := 0; j < each; j++ {
				if err := CheckHealth(context.Background(), s.URL, true); err != nil {
					errors <- err
				}
			}
		}()
	}
	wg.Wait()
	close(errors)
	for err := range errors {
		t.Errorf("health probe: %v", err)
	}
	if got := seen.Load(); got != workers*each {
		t.Fatalf("expected %d requests, got %d", workers*each, got)
	}
}

func TestOversizedResponseHeadersAreRejected(t *testing.T) {
	s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("X-Large", strings.Repeat("x", 9000))
		fmt.Fprint(w, `{"status":"ok","service":"control-plane"}`)
	}))
	defer s.Close()
	if err := CheckHealth(context.Background(), s.URL, true); err != ErrUnavailable {
		t.Fatalf("expected unavailable, got %v", err)
	}
}
