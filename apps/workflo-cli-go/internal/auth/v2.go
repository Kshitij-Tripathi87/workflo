package auth

import (
	"bytes"
	"context"
	"io"
	"net/http"
	"strings"
)

// RequestV2 uses the same pinned origin, redirect rules and transport limits as device login.
func (c *Client) RequestV2(ctx context.Context, method, path, token, key string, data []byte, limit int64) (int, []byte, error) {
	if !strings.HasPrefix(path, "/v2/") || strings.ContainsAny(path, "\\?#%") || strings.Contains(path, "..") {
		return 0, nil, ErrInvalidResponse
	}
	req, err := http.NewRequestWithContext(ctx, method, c.Origin()+path, bytes.NewReader(data))
	if err != nil {
		return 0, nil, ErrInvalidResponse
	}
	req.Header.Set("Authorization", "Bearer "+token)
	if data != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if key != "" {
		req.Header.Set("Idempotency-Key", key)
	}
	response, err := c.http.Do(req)
	if err != nil {
		return 0, nil, ErrNetwork
	}
	defer response.Body.Close()
	if response.StatusCode < 200 || response.StatusCode >= 300 {
		return response.StatusCode, nil, nil
	}
	body, err := io.ReadAll(io.LimitReader(response.Body, limit+1))
	if err != nil || int64(len(body)) > limit {
		return 0, nil, ErrInvalidResponse
	}
	return response.StatusCode, body, nil
}
