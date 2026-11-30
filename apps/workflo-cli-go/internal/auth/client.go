// Package auth implements the native Workflo OAuth device flow.
package auth

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const (
	DeviceGrantType  = "urn:ietf:params:oauth:grant-type:device_code"
	RefreshGrantType = "refresh_token"
	maxOriginBytes   = 2048
	maxResponseBytes = 16 * 1024
	maxDeviceTTL     = 30 * time.Minute
	maxAccessTTL     = 24 * time.Hour
)

var (
	ErrInvalidOrigin   = errors.New("invalid authorization server origin")
	ErrNetwork         = errors.New("authorization server request failed")
	ErrInvalidResponse = errors.New("invalid authorization server response")
	ErrDeviceExpired   = errors.New("device authorization expired")
	clientIDPattern    = regexp.MustCompile(`^[A-Za-z0-9_-]{1,100}// Package auth implements the native Workflo OAuth device flow.
package auth

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const (
	DeviceGrantType  = "urn:ietf:params:oauth:grant-type:device_code"
	RefreshGrantType = "refresh_token"
	maxOriginBytes   = 2048
	maxResponseBytes = 16 * 1024
	maxDeviceTTL     = 30 * time.Minute
	maxAccessTTL     = 24 * time.Hour
)

var (
)
	scopePattern       = regexp.MustCompile(`^[A-Za-z0-9:._-]{1,128}// Package auth implements the native Workflo OAuth device flow.
package auth

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const (
	DeviceGrantType  = "urn:ietf:params:oauth:grant-type:device_code"
	RefreshGrantType = "refresh_token"
	maxOriginBytes   = 2048
	maxResponseBytes = 16 * 1024
	maxDeviceTTL     = 30 * time.Minute
	maxAccessTTL     = 24 * time.Hour
)

var (
)
	userCodePattern    = regexp.MustCompile(`^[A-Za-z0-9-]{4,32}// Package auth implements the native Workflo OAuth device flow.
package auth

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"
)

const (
	DeviceGrantType  = "urn:ietf:params:oauth:grant-type:device_code"
	RefreshGrantType = "refresh_token"
	maxOriginBytes   = 2048
	maxResponseBytes = 16 * 1024
	maxDeviceTTL     = 30 * time.Minute
	maxAccessTTL     = 24 * time.Hour
)

var (
)
	allowedOAuthErrors = map[string]bool{
		"authorization_pending":   true,
		"slow_down":               true,
		"access_denied":           true,
		"expired_token":           true,
		"invalid_grant":           true,
		"invalid_request":         true,
		"invalid_client":          true,
		"unauthorized_client":     true,
		"unsupported_grant_type":  true,
		"invalid_scope":           true,
		"server_error":            true,
		"temporarily_unavailable": true,
	}
)

// OAuthError contains only a validated OAuth error code. Untrusted server
// descriptions are deliberately discarded so they cannot inject terminal
// control sequences or leak internal data into CLI diagnostics.
type OAuthError struct {
	Code string
}

func (e *OAuthError) Error() string {
	return "authorization server rejected the request (" + e.Code + ")"
}

type DeviceCode struct {
	DeviceCode              string
	UserCode                string
	VerificationURI         string
	VerificationURIComplete string
	ExpiresAt               time.Time
	Interval                time.Duration
}

type TokenResponse struct {
	AccessToken  string
	RefreshToken string
	TokenType    string
	ExpiresIn    time.Duration
	Scope        string
}

type Client struct {
	origin *url.URL
	http   *http.Client
	wait   func(context.Context, time.Duration) error
}

// NewClient accepts HTTPS origins. Plain HTTP is accepted only when the
// caller explicitly opts in and the host is a numeric loopback IP. It never
// uses ambient proxies and never follows redirects.
func NewClient(origin string, allowHTTPOnLoopback bool) (*Client, error) {
	u, err := parseOrigin(origin, allowHTTPOnLoopback)
	if err != nil {
		return nil, err
	}
	transport := &http.Transport{
		Proxy: nil,
		DialContext: (&net.Dialer{
			Timeout:   5 * time.Second,
			KeepAlive: 30 * time.Second,
		}).DialContext,
		TLSHandshakeTimeout:    5 * time.Second,
		ResponseHeaderTimeout: 10 * time.Second,
		MaxResponseHeaderBytes: 8192,
		DisableCompression:     true,
		DisableKeepAlives:      true,
	}
	client := &http.Client{
		Timeout:   15 * time.Second,
		Transport: transport,
		CheckRedirect: func(*http.Request, []*http.Request) error {
			return http.ErrUseLastResponse
		},
	}
	return &Client{origin: u, http: client, wait: waitContext}, nil
}

func (c *Client) Close() {
	if c != nil && c.http != nil {
		c.http.CloseIdleConnections()
	}
}

func (c *Client) Origin() string {
	if c == nil || c.origin == nil {
		return ""
	}
	return c.origin.String()
}

func parseOrigin(raw string, allowHTTPOnLoopback bool) (*url.URL, error) {
	if raw == "" || len(raw) > maxOriginBytes || strings.TrimSpace(raw) != raw {
		return nil, ErrInvalidOrigin
	}
	u, err := url.Parse(raw)
	if err != nil || u.Opaque != "" || u.Hostname() == "" || u.User != nil ||
		u.RawQuery != "" || u.ForceQuery || u.Fragment != "" ||
		(u.Path != "" && u.Path != "/") || u.RawPath != "" ||
		strings.HasSuffix(u.Host, ":") {
		return nil, ErrInvalidOrigin
	}
	switch u.Scheme {
	case "https":
		// TLS verification remains enabled by net/http defaults.
	case "http":
		ip := net.ParseIP(u.Hostname())
		if !allowHTTPOnLoopback || ip == nil || !ip.IsLoopback() {
			return nil, ErrInvalidOrigin
		}
	default:
		return nil, ErrInvalidOrigin
	}
	if port := u.Port(); port != "" {
		n, err := strconv.Atoi(port)
		if err != nil || n < 1 || n > 65535 {
			return nil, ErrInvalidOrigin
		}
	}
	u.Path = ""
	u.RawPath = ""
	u.RawQuery = ""
	u.Fragment = ""
	return u, nil
}

func (c *Client) RequestDeviceCode(ctx context.Context, clientID string, scopes []string) (DeviceCode, error) {
	if c == nil || c.origin == nil || !clientIDPattern.MatchString(clientID) || !validScopes(scopes) {
		return DeviceCode{}, ErrInvalidResponse
	}
	form := url.Values{
		"client_id": {clientID},
		"scope":     {strings.Join(scopes, " ")},
	}
	status, body, err := c.postForm(ctx, "/oauth/device/authorize", form)
	if err != nil {
		return DeviceCode{}, err
	}
	if status != http.StatusOK {
		return DeviceCode{}, oauthError(body)
	}
	var raw struct {
		DeviceCode              string `json:"device_code"`
		UserCode                string `json:"user_code"`
		VerificationURI         string `json:"verification_uri"`
		VerificationURIComplete string `json:"verification_uri_complete"`
		ExpiresIn               int    `json:"expires_in"`
		Interval                int    `json:"interval"`
	}
	if err := json.Unmarshal(body, &raw); err != nil {
		return DeviceCode{}, ErrInvalidResponse
	}
	if raw.DeviceCode == "" || len(raw.DeviceCode) > 4096 ||
		!userCodePattern.MatchString(raw.UserCode) ||
		raw.ExpiresIn < 1 || raw.ExpiresIn > int(maxDeviceTTL/time.Second) ||
		raw.Interval < 1 || raw.Interval > 60 {
		return DeviceCode{}, ErrInvalidResponse
	}
	if !c.validVerificationURL(raw.VerificationURI, false, raw.UserCode) {
		return DeviceCode{}, ErrInvalidResponse
	}
	complete := raw.VerificationURIComplete
	if complete == "" {
		complete = raw.VerificationURI + "?user_code=" + url.QueryEscape(raw.UserCode)
	}
	if !c.validVerificationURL(complete, true, raw.UserCode) {
		return DeviceCode{}, ErrInvalidResponse
	}
	return DeviceCode{
		DeviceCode:              raw.DeviceCode,
		UserCode:                raw.UserCode,
		VerificationURI:         raw.VerificationURI,
		VerificationURIComplete: complete,
		ExpiresAt:               time.Now().Add(time.Duration(raw.ExpiresIn) * time.Second),
		Interval:                time.Duration(raw.Interval) * time.Second,
	}, nil
}

func (c *Client) validVerificationURL(raw string, complete bool, userCode string) bool {
	if raw == "" || len(raw) > maxOriginBytes {
		return false
	}
	u, err := url.Parse(raw)
	if err != nil || u.User != nil || u.Fragment != "" || u.RawPath != "" ||
		u.Scheme != c.origin.Scheme || !strings.EqualFold(u.Host, c.origin.Host) ||
		u.Path != "/device" {
		return false
	}
	if !complete {
		return u.RawQuery == "" && !u.ForceQuery
	}
	query, err := url.ParseQuery(u.RawQuery)
	return err == nil && len(query) == 1 && len(query["user_code"]) == 1 &&
		query.Get("user_code") == userCode
}

// PollForToken follows the server's interval and RFC 8628 slow_down behavior.
// Context cancellation is honored during waits and requests.
func (c *Client) PollForToken(ctx context.Context, device DeviceCode, clientID string, scopes []string) (TokenResponse, error) {
	if c == nil || !clientIDPattern.MatchString(clientID) || !validScopes(scopes) ||
		device.DeviceCode == "" || len(device.DeviceCode) > 4096 ||
		device.Interval < time.Second || device.Interval > 60*time.Second ||
		device.ExpiresAt.IsZero() {
		return TokenResponse{}, ErrInvalidResponse
	}
	interval := device.Interval
	for {
		remaining := time.Until(device.ExpiresAt)
		if remaining <= 0 {
			return TokenResponse{}, ErrDeviceExpired
		}
		wait := interval
		if wait > remaining {
			wait = remaining
		}
		if err := c.wait(ctx, wait); err != nil {
			return TokenResponse{}, err
		}
		if time.Now().After(device.ExpiresAt) {
			return TokenResponse{}, ErrDeviceExpired
		}

		form := url.Values{
			"grant_type":  {DeviceGrantType},
			"device_code": {device.DeviceCode},
			"client_id":   {clientID},
		}
		status, body, err := c.postForm(ctx, "/oauth/token", form)
		if err != nil {
			return TokenResponse{}, err
		}
		if status == http.StatusOK {
			return parseTokenResponse(body, scopes)
		}
		oauthErr := oauthError(body)
		var typed *OAuthError
		if !errors.As(oauthErr, &typed) {
			return TokenResponse{}, oauthErr
		}
		switch typed.Code {
		case "authorization_pending":
			continue
		case "slow_down":
			interval += 5 * time.Second
			if interval > 60*time.Second {
				interval = 60 * time.Second
			}
		default:
			return TokenResponse{}, oauthErr
		}
	}
}

func (c *Client) RefreshToken(ctx context.Context, refreshToken, clientID string, scopes []string) (TokenResponse, error) {
	if c == nil || refreshToken == "" || len(refreshToken) > 4096 ||
		!clientIDPattern.MatchString(clientID) || !validScopes(scopes) {
		return TokenResponse{}, ErrInvalidResponse
	}
	form := url.Values{
		"grant_type":    {RefreshGrantType},
		"refresh_token": {refreshToken},
		"client_id":     {clientID},
	}
	status, body, err := c.postForm(ctx, "/oauth/token", form)
	if err != nil {
		return TokenResponse{}, err
	}
	if status != http.StatusOK {
		return TokenResponse{}, oauthError(body)
	}
	return parseTokenResponse(body, scopes)
}

func (c *Client) RevokeToken(ctx context.Context, token, clientID string) error {
	if c == nil || token == "" || len(token) > 4096 || !clientIDPattern.MatchString(clientID) {
		return ErrInvalidResponse
	}
	form := url.Values{
		"token":           {token},
		"token_type_hint": {"refresh_token"},
		"client_id":       {clientID},
	}
	status, body, err := c.postForm(ctx, "/oauth/revoke", form)
	if err != nil {
		return err
	}
	if status != http.StatusOK {
		return oauthError(body)
	}
	var result struct {
		Revoked bool `json:"revoked"`
	}
	if json.Unmarshal(body, &result) != nil {
		return ErrInvalidResponse
	}
	// RFC 7009 treats an unknown/already-revoked token as a successful
	// revocation response, so false is not an error.
	return nil
}

func (c *Client) postForm(ctx context.Context, path string, form url.Values) (int, []byte, error) {
	endpoint := c.origin.String() + path
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, endpoint, strings.NewReader(form.Encode()))
	if err != nil {
		return 0, nil, ErrInvalidResponse
	}
	req.Header.Set("Accept", "application/json")
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	resp, err := c.http.Do(req)
	if err != nil {
		return 0, nil, ErrNetwork
	}
	defer resp.Body.Close()
	body, err := io.ReadAll(io.LimitReader(resp.Body, maxResponseBytes+1))
	if err != nil || len(body) > maxResponseBytes {
		return 0, nil, ErrInvalidResponse
	}
	return resp.StatusCode, body, nil
}

func oauthError(body []byte) error {
	var payload struct {
		Error string `json:"error"`
	}
	if json.Unmarshal(body, &payload) == nil && allowedOAuthErrors[payload.Error] {
		return &OAuthError{Code: payload.Error}
	}
	return errors.New("authorization server returned an unexpected response")
}

func parseTokenResponse(body []byte, requestedScopes []string) (TokenResponse, error) {
	var raw struct {
		AccessToken  string `json:"access_token"`
		RefreshToken string `json:"refresh_token"`
		TokenType    string `json:"token_type"`
		ExpiresIn    int    `json:"expires_in"`
		Scope        string `json:"scope"`
	}
	if json.Unmarshal(body, &raw) != nil ||
		raw.AccessToken == "" || len(raw.AccessToken) > 4096 ||
		raw.RefreshToken == "" || len(raw.RefreshToken) > 4096 ||
		!strings.EqualFold(raw.TokenType, "Bearer") ||
		raw.ExpiresIn < 1 || raw.ExpiresIn > int(maxAccessTTL/time.Second) {
		return TokenResponse{}, ErrInvalidResponse
	}
	scope := strings.Fields(raw.Scope)
	if raw.Scope == "" {
		scope = requestedScopes // OAuth permits omission when the grant is unchanged.
	}
	requested := make(map[string]bool, len(requestedScopes))
	for _, required := range requestedScopes {
		requested[required] = true
	}
	granted := make(map[string]bool, len(scope))
	for _, item := range scope {
		// Fail closed on unexpected or duplicate scopes. A token response
		// must never silently broaden the CLI's requested authority.
		if !scopePattern.MatchString(item) || !requested[item] || granted[item] {
			return TokenResponse{}, ErrInvalidResponse
		}
		granted[item] = true
	}
	for _, required := range requestedScopes {
		if !granted[required] {
			return TokenResponse{}, ErrInvalidResponse
		}
	}
	return TokenResponse{
		AccessToken:  raw.AccessToken,
		RefreshToken: raw.RefreshToken,
		TokenType:    "Bearer",
		ExpiresIn:    time.Duration(raw.ExpiresIn) * time.Second,
		Scope:        strings.Join(scope, " "),
	}, nil
}

func validScopes(scopes []string) bool {
	if len(scopes) == 0 || len(scopes) > 32 {
		return false
	}
	seen := make(map[string]bool, len(scopes))
	for _, scope := range scopes {
		if !scopePattern.MatchString(scope) || seen[scope] {
			return false
		}
		seen[scope] = true
	}
	return true
}

func waitContext(ctx context.Context, duration time.Duration) error {
	timer := time.NewTimer(duration)
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return ctx.Err()
	case <-timer.C:
		return nil
	}
}
