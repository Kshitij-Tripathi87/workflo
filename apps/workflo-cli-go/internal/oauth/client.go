// Package oauth implements the control plane's RFC 8628 device authorization
// flow exactly as it exists in apps/control-plane/app/api/v1/auth.py.
//
// Endpoints used (all form-encoded, all under /v1):
//
//	POST /v1/auth/device/code     -> device_code, user_code, verification URIs
//	POST /v1/auth/device/token    -> access/refresh token, or an RFC error
//	POST /v1/auth/token/refresh   -> rotated access/refresh token
//	POST /v1/auth/token/revoke    -> RFC 7009 revocation
//
// The package invents no endpoints and no request fields. Errors are the
// server's RFC error codes; descriptions are bounded and never include a
// token, because the server never sends one there and this package never adds
// request or response bodies to an error string.
package oauth

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/apiclient"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/version"
)

const (
	// WorkfloClientID is the only client_id this CLI may use. The control
	// plane rejects unknown clients and allows workflo_cli a fixed scope set;
	// the CLI does not request scopes the server would refuse.
	WorkfloClientID = "workflo_cli"

	// DeviceGrantType is the RFC 8628 grant type the server accepts.
	DeviceGrantType = "urn:ietf:params:oauth:grant-type:device_code"

	// RefreshGrantType is the RFC 6749 refresh grant type.
	RefreshGrantType = "refresh_token"

	// TokenHintRefresh and TokenHintAccess are RFC 7009 hints.
	TokenHintRefresh = "refresh_token"
	TokenHintAccess  = "access_token"

	deviceCodePath  = "/v1/auth/device/code"
	deviceTokenPath = "/v1/auth/device/token"
	refreshPath     = "/v1/auth/token/refresh"
	revokePath      = "/v1/auth/token/revoke"
)

// maxBody bounds every response read so a misbehaving server cannot exhaust
// CLI memory.
const maxBody = 64 << 10

// Config configures a Client. Tests inject Now and Sleep to exercise polling
// without real waiting.
type Config struct {
	BaseURL      string
	ClientID     string
	HTTPClient   *http.Client
	Now          func() time.Time
	Sleep        func(ctx context.Context, d time.Duration) error
	NewRequestID func() string
	UserAgent    string
}

// Client speaks the device-flow endpoints.
type Client struct {
	base         *url.URL
	clientID     string
	http         *http.Client
	now          func() time.Time
	sleep        func(ctx context.Context, d time.Duration) error
	newRequestID func() string
	userAgent    string
}

// DeviceCode is the server's device authorization response.
type DeviceCode struct {
	DeviceCode              string `json:"device_code"`
	UserCode                string `json:"user_code"`
	VerificationURI         string `json:"verification_uri"`
	VerificationURIComplete string `json:"verification_uri_complete"`
	ExpiresIn               int    `json:"expires_in"`
	Interval                int    `json:"interval"`
}

// Token is the server's token response.
type Token struct {
	AccessToken  string `json:"access_token"`
	TokenType    string `json:"token_type"`
	ExpiresIn    int    `json:"expires_in"`
	RefreshToken string `json:"refresh_token"`
	Scope        string `json:"scope"`
}

// ExpiresAt converts the relative expiry into an absolute instant using the
// client's clock at the time the response was received.
func (t Token) ExpiresAt(now time.Time) time.Time {
	if t.ExpiresIn <= 0 {
		return time.Time{}
	}
	return now.Add(time.Duration(t.ExpiresIn) * time.Second)
}

// Error is an RFC 8628/6749/7009 error returned by the server.
//
// Code is the machine-readable value (`authorization_pending`, `slow_down`,
// `access_denied`, `expired_token`, `invalid_grant`, ...). Description is the
// server's short human text. Neither field is ever a credential.
type Error struct {
	Code        string
	Description string
	Status      int
	RequestID   string
}

func (e *Error) Error() string {
	parts := []string{"authorization failed"}
	if e.Code != "" {
		parts = append(parts, e.Code)
	}
	if e.Description != "" {
		parts = append(parts, e.Description)
	}
	if e.Status != 0 {
		parts = append(parts, fmt.Sprintf("HTTP %d", e.Status))
	}
	if e.RequestID != "" {
		parts = append(parts, "request_id="+e.RequestID)
	}
	return strings.Join(parts, ": ")
}

// IsCode reports whether err is a server error with the given RFC code.
func IsCode(err error, code string) bool {
	var oe *Error
	return errors.As(err, &oe) && oe.Code == code
}

// New validates the base URL and applies defaults.
func New(cfg Config) (*Client, error) {
	raw := strings.TrimSpace(cfg.BaseURL)
	if raw == "" {
		return nil, &Error{Code: "invalid_request", Description: "no control-plane URL configured"}
	}
	parsed, err := url.Parse(raw)
	if err != nil {
		return nil, &Error{Code: "invalid_request", Description: fmt.Sprintf("invalid control-plane URL %q", raw)}
	}
	if parsed.Scheme != "http" && parsed.Scheme != "https" {
		return nil, &Error{Code: "invalid_request", Description: "control-plane URL must be http or https"}
	}
	if parsed.User != nil {
		return nil, &Error{Code: "invalid_request", Description: "control-plane URL must not embed credentials"}
	}
	if parsed.Host == "" {
		return nil, &Error{Code: "invalid_request", Description: fmt.Sprintf("control-plane URL %q has no host", raw)}
	}

	clientID := cfg.ClientID
	if clientID == "" {
		clientID = WorkfloClientID
	}
	hc := cfg.HTTPClient
	if hc == nil {
		hc = &http.Client{Timeout: 30 * time.Second}
	}
	now := cfg.Now
	if now == nil {
		now = time.Now
	}
	sleep := cfg.Sleep
	if sleep == nil {
		sleep = sleepContext
	}
	newID := cfg.NewRequestID
	if newID == nil {
		newID = apiclient.RequestID
	}
	ua := cfg.UserAgent
	if ua == "" {
		ua = "workflo-cli/" + version.Version
	}
	return &Client{
		base:         parsed,
		clientID:     clientID,
		http:         hc,
		now:          now,
		sleep:        sleep,
		newRequestID: newID,
		userAgent:    ua,
	}, nil
}

func sleepContext(ctx context.Context, d time.Duration) error {
	t := time.NewTimer(d)
	defer t.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-t.C:
		return nil
	}
}

// RequestDeviceCode starts a device authorization (RFC 8628 §3.1).
func (c *Client) RequestDeviceCode(ctx context.Context) (DeviceCode, error) {
	form := url.Values{"client_id": {c.clientID}}
	var out DeviceCode
	if err := c.post(ctx, deviceCodePath, form, &out); err != nil {
		return DeviceCode{}, err
	}
	if out.DeviceCode == "" || out.UserCode == "" || out.VerificationURI == "" {
		return DeviceCode{}, &Error{Code: "invalid_response", Description: "device code response is missing required fields"}
	}
	return out, nil
}

// PollForToken waits for the user to approve the device and returns the grant.
//
// It follows RFC 8628 §3.4: poll no faster than interval, honor
// authorization_pending, add five seconds on slow_down, and stop at the
// server-declared expiry or when the caller cancels. It never retries a
// terminal error (access_denied, expired_token, invalid_grant).
func (c *Client) PollForToken(ctx context.Context, dc DeviceCode) (Token, error) {
	interval := time.Duration(dc.Interval) * time.Second
	if interval <= 0 {
		interval = 5 * time.Second
	}
	lifetime := 30 * time.Minute
	if dc.ExpiresIn > 0 {
		lifetime = time.Duration(dc.ExpiresIn) * time.Second
	}
	deadline := c.now().Add(lifetime)

	for {
		if !c.now().Before(deadline) {
			return Token{}, &Error{Code: "expired_token", Description: "device code expired before it was approved"}
		}
		if err := c.sleep(ctx, interval); err != nil {
			return Token{}, err
		}
		if !c.now().Before(deadline) {
			return Token{}, &Error{Code: "expired_token", Description: "device code expired before it was approved"}
		}

		tok, err := c.pollOnce(ctx, dc.DeviceCode)
		if err == nil {
			return tok, nil
		}
		var oe *Error
		if !errors.As(err, &oe) {
			return Token{}, err
		}
		switch oe.Code {
		case "authorization_pending":
			continue
		case "slow_down":
			interval += 5 * time.Second
			continue
		default:
			return Token{}, err
		}
	}
}

func (c *Client) pollOnce(ctx context.Context, deviceCode string) (Token, error) {
	form := url.Values{
		"grant_type":  {DeviceGrantType},
		"device_code": {deviceCode},
		"client_id":   {c.clientID},
	}
	var out Token
	if err := c.post(ctx, deviceTokenPath, form, &out); err != nil {
		return Token{}, err
	}
	if out.AccessToken == "" || out.RefreshToken == "" {
		return Token{}, &Error{Code: "invalid_response", Description: "token response is missing required fields"}
	}
	return out, nil
}

// Refresh rotates the stored refresh token (RFC 6749 §6). The server revokes
// the old pair and issues a new one, so callers must persist both values
// atomically and must not run two refreshes concurrently.
func (c *Client) Refresh(ctx context.Context, refreshToken string) (Token, error) {
	if refreshToken == "" {
		return Token{}, &Error{Code: "invalid_request", Description: "no refresh token stored"}
	}
	form := url.Values{
		"grant_type":    {RefreshGrantType},
		"refresh_token": {refreshToken},
		"client_id":     {c.clientID},
	}
	var out Token
	if err := c.post(ctx, refreshPath, form, &out); err != nil {
		return Token{}, err
	}
	if out.AccessToken == "" || out.RefreshToken == "" {
		return Token{}, &Error{Code: "invalid_response", Description: "refresh response is missing required fields"}
	}
	return out, nil
}

// Revoke revokes a token (RFC 7009). The server answers 200 with
// {"revoked":false} for an unknown token, which is not an error.
func (c *Client) Revoke(ctx context.Context, token, hint string) (bool, error) {
	if token == "" {
		return false, nil
	}
	form := url.Values{
		"token":     {token},
		"client_id": {c.clientID},
	}
	if hint != "" {
		form.Set("token_type_hint", hint)
	}
	var out struct {
		Revoked bool `json:"revoked"`
	}
	if err := c.post(ctx, revokePath, form, &out); err != nil {
		return false, err
	}
	return out.Revoked, nil
}

func (c *Client) post(ctx context.Context, path string, form url.Values, out any) error {
	ctx, cancel := context.WithTimeout(ctx, 30*time.Second)
	defer cancel()

	endpoint := *c.base
	endpoint.Path = strings.TrimRight(endpoint.Path, "/") + path

	req, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint.String(), strings.NewReader(form.Encode()))
	if err != nil {
		return &Error{Code: "invalid_request", Description: "cannot build the authorization request"}
	}
	requestID := c.newRequestID()
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	req.Header.Set("Accept", "application/json")
	req.Header.Set("User-Agent", c.userAgent)
	req.Header.Set("X-Request-ID", requestID)
	req.Header.Set("X-Workflo-CLI", version.CLIAPI)

	resp, err := c.http.Do(req)
	if err != nil {
		// net/http errors never include the body or Authorization header;
		// the CLI still redacts before printing.
		return fmt.Errorf("authorization request failed: %w", err)
	}
	defer resp.Body.Close()

	if resp.StatusCode < 200 || resp.StatusCode > 299 {
		return decodeError(resp, requestID)
	}
	if out == nil {
		return nil
	}
	dec := json.NewDecoder(io.LimitReader(resp.Body, maxBody))
	if err := dec.Decode(out); err != nil {
		return &Error{Code: "invalid_response", Description: "control plane returned a malformed JSON response", RequestID: requestID}
	}
	return nil
}

// decodeError reads the two shapes this control plane uses:
//
//	FastAPI HTTPException: {"detail": {"error": "...", "error_description": "..."}}
//	standard OAuth body:   {"error": "...", "error_description": "..."}
//
// A plain string detail is kept as a description only. The raw body is never
// echoed, so an unexpected HTML error page cannot leak into CLI output.
func decodeError(resp *http.Response, requestID string) error {
	raw, _ := io.ReadAll(io.LimitReader(resp.Body, maxBody))
	out := &Error{Status: resp.StatusCode, RequestID: requestID}

	var envelope struct {
		Error       string          `json:"error"`
		Description string          `json:"error_description"`
		Detail      json.RawMessage `json:"detail"`
	}
	if err := json.Unmarshal(raw, &envelope); err == nil {
		out.Code = envelope.Error
		out.Description = envelope.Description
		if len(envelope.Detail) > 0 && envelope.Error == "" {
			var detail struct {
				Error       string `json:"error"`
				Description string `json:"error_description"`
			}
			if err := json.Unmarshal(envelope.Detail, &detail); err == nil && detail.Error != "" {
				out.Code = detail.Error
				out.Description = detail.Description
			} else {
				var text string
				if err := json.Unmarshal(envelope.Detail, &text); err == nil {
					out.Description = text
				}
			}
		}
	}

	if out.Code == "" {
		if resp.StatusCode == http.StatusUnauthorized {
			out.Code = "unauthorized"
		} else if resp.StatusCode == http.StatusTooManyRequests {
			out.Code = "slow_down"
		} else if resp.StatusCode >= 500 {
			out.Code = "server_error"
		} else {
			out.Code = "invalid_response"
		}
	}
	if out.Description == "" {
		out.Description = http.StatusText(resp.StatusCode)
	}
	// Bound and flatten server text: it is printed, and must not become a
	// multi-line transcript.
	out.Description = strings.Join(strings.Fields(out.Description), " ")
	if len(out.Description) > 300 {
		out.Description = out.Description[:300]
	}
	return out
}

// Claims is the identity the access token carries. It is decoded for display
// only: the CLI never treats an unverified claim as authorization.
type Claims struct {
	Subject   string
	Email     string
	ExpiresAt time.Time
}

// ParseClaims decodes the JWT payload without verifying the signature. A
// malformed token returns ok=false; callers must still treat the stored
// token as valid only because the server accepts it.
func ParseClaims(accessToken string) (Claims, bool) {
	parts := strings.Split(accessToken, ".")
	if len(parts) != 3 {
		return Claims{}, false
	}
	payload, err := base64.RawURLEncoding.DecodeString(strings.TrimRight(parts[1], "="))
	if err != nil {
		return Claims{}, false
	}
	var raw struct {
		Sub   string `json:"sub"`
		Email string `json:"email"`
		Exp   int64  `json:"exp"`
	}
	if err := json.Unmarshal(payload, &raw); err != nil {
		return Claims{}, false
	}
	if raw.Sub == "" && raw.Email == "" {
		return Claims{}, false
	}
	claims := Claims{Subject: raw.Sub, Email: raw.Email}
	if raw.Exp > 0 {
		claims.ExpiresAt = time.Unix(raw.Exp, 0).UTC()
	}
	return claims, true
}
