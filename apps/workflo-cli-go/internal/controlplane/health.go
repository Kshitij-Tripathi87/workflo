// Package controlplane implements narrowly scoped control-plane interactions.
package controlplane

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"net/url"
	"time"
)

var (
	ErrInvalidOrigin = errors.New("invalid control-plane origin")
	ErrUnavailable   = errors.New("control-plane health check failed")
)

const maxHealthResponse = 4096

// CheckHealth calls only the existing unauthenticated /v1/health endpoint.
// It never forwards credentials, follows redirects, uses ambient proxies, or
// returns untrusted server content or endpoint details in error strings.
func CheckHealth(ctx context.Context, origin string, allowHTTPOnLoopback bool) error {
	if len(origin) > 2048 {
		return ErrInvalidOrigin
	}
	u, err := url.Parse(origin)
	if err != nil || u.Opaque != "" || u.Hostname() == "" || u.User != nil || u.RawQuery != "" || u.ForceQuery || u.Fragment != "" || (u.Path != "" && u.Path != "/") || u.RawPath != "" {
		return ErrInvalidOrigin
	}
	if u.Scheme != "https" {
		ip := net.ParseIP(u.Hostname())
		if u.Scheme != "http" || !allowHTTPOnLoopback || ip == nil || !ip.IsLoopback() {
			return ErrInvalidOrigin
		}
	}
	u.Path = "/v1/health"
	request, err := http.NewRequestWithContext(ctx, http.MethodGet, u.String(), nil)
	if err != nil {
		return ErrInvalidOrigin
	}
	request.Header.Set("Accept", "application/json")
	transport := &http.Transport{Proxy: nil, DisableKeepAlives: true, MaxResponseHeaderBytes: 8192}
	defer transport.CloseIdleConnections()
	client := &http.Client{
		Timeout:       5 * time.Second,
		Transport:     transport,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}
	response, err := client.Do(request)
	if err != nil {
		return ErrUnavailable
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return ErrUnavailable
	}
	data, err := io.ReadAll(io.LimitReader(response.Body, maxHealthResponse+1))
	if err != nil || len(data) > maxHealthResponse {
		return ErrUnavailable
	}
	var health struct {
		Status  string `json:"status"`
		Service string `json:"service"`
	}
	if json.Unmarshal(data, &health) != nil || health.Status != "ok" || health.Service != "control-plane" {
		return ErrUnavailable
	}
	return nil
}
