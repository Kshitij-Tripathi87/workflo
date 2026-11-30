package cli

import (
	"context"
	"errors"
	"strings"
	"time"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/apperr"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/credstore"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/oauth"
)

// authStatus is the machine-readable `workflo auth status` result. It contains
// no token values.
type authStatus struct {
	Authenticated   bool                  `json:"authenticated"`
	Subject         string                `json:"subject,omitempty"`
	Email           string                `json:"email,omitempty"`
	Scopes          string                `json:"scopes,omitempty"`
	ExpiresAt       string                `json:"expires_at,omitempty"`
	APIBaseURL      string                `json:"api_base_url,omitempty"`
	HasRefreshToken bool                  `json:"has_refresh_token"`
	Store           credstore.Description `json:"credential_store"`
}

func (a *App) runAuth(ctx context.Context, args []string) error {
	sub, rest, err := requireSubcommand("auth", args, "login", "status", "logout", "refresh")
	if err != nil {
		return err
	}
	switch sub {
	case "login":
		return a.runAuthLogin(ctx, rest)
	case "status":
		return a.runAuthStatus(ctx, rest)
	case "logout":
		return a.runAuthLogout(ctx, rest)
	default:
		return a.runAuthRefresh(ctx, rest)
	}
}

func (a *App) runAuthStatus(ctx context.Context, args []string) error {
	fs := newFlagSet("auth status")
	jsonOut := fs.Bool("json", false, "machine-readable output")
	if help, err := parseFlags(fs, args); err != nil {
		return err
	} else if help {
		a.printer(false).Printf("%s", commandHelp["auth"])
		return nil
	}

	store, err := a.openStore()
	if err != nil {
		return err
	}
	status, err := a.statusFromStore(ctx, store)
	if err != nil {
		return err
	}

	p := a.printer(*jsonOut)
	if *jsonOut {
		return p.Emit(status)
	}
	if !status.Authenticated {
		p.Println("Not logged in.")
	} else {
		subject := status.Subject
		if subject == "" {
			subject = "(subject not recorded)"
		}
		p.Println("Logged in as: " + subject)
		if status.Scopes != "" {
			p.Println("Scopes:      " + status.Scopes)
		}
		if status.ExpiresAt != "" {
			p.Println("Expires:     " + status.ExpiresAt)
		}
		if status.APIBaseURL != "" {
			p.Println("Control plane: " + status.APIBaseURL)
		}
	}
	p.Println("Credential store: " + status.Store.Backend + " (" + status.Store.Path + ")")
	p.Println("  ! " + status.Store.Disclosure)
	return nil
}

func (a *App) runAuthLogout(ctx context.Context, args []string) error {
	fs := newFlagSet("auth logout")
	apiURL := fs.String("api-url", "", "control-plane base URL used for revocation")
	jsonOut := fs.Bool("json", false, "machine-readable output")
	if help, err := parseFlags(fs, args); err != nil {
		return err
	} else if help {
		a.printer(false).Printf("%s", commandHelp["auth"])
		return nil
	}

	store, err := a.openStore()
	if err != nil {
		return err
	}

	// Revoke server-side first: local deletion alone would leave a usable
	// refresh token behind. RFC 7009 makes an unknown token a success.
	remote := "not_attempted"
	var revokeErr error
	refreshToken, err := optionalValue(ctx, store, credstore.KeyRefreshToken)
	if err != nil {
		return apperr.Configf("cannot read credential store: %v", err)
	}
	if refreshToken != "" {
		if base, baseErr := a.apiBaseURL(ctx, store, *apiURL); baseErr != nil {
			remote = "no_control_plane"
		} else if client, clientErr := a.oauthClient(base); clientErr != nil {
			revokeErr = clientErr
		} else {
			revoked, callErr := client.Revoke(ctx, refreshToken, oauth.TokenHintRefresh)
			switch {
			case callErr != nil:
				revokeErr = callErr
				remote = "failed"
			case revoked:
				remote = "revoked"
			default:
				remote = "already_invalid"
			}
		}
	}

	for _, key := range []string{
		credstore.KeyAccessToken,
		credstore.KeyRefreshToken,
		credstore.KeySubject,
		credstore.KeyScopes,
		credstore.KeyExpiresAt,
	} {
		if err := store.Delete(ctx, key); err != nil {
			return apperr.Configf("cannot update credential store: %v", err)
		}
	}

	p := a.printer(*jsonOut)
	if *jsonOut {
		if err := p.Emit(struct {
			LoggedOut bool   `json:"logged_out"`
			Remote    string `json:"remote"`
		}{LoggedOut: true, Remote: remote}); err != nil {
			return apperr.Infraf("cannot write JSON result: %v", err)
		}
	} else {
		p.Println("Logged out. Stored credentials removed.")
		switch remote {
		case "already_invalid":
			p.Println("The control plane had already invalidated this session.")
		case "no_control_plane":
			p.Println("  ! No control-plane URL was configured, so server-side revocation was not attempted.")
		}
	}

	if revokeErr != nil {
		return apperr.Infraf("local credentials were removed, but server-side revocation failed: %v", revokeErr)
	}
	return nil
}

func (a *App) runAuthRefresh(ctx context.Context, args []string) error {
	fs := newFlagSet("auth refresh")
	apiURL := fs.String("api-url", "", "control-plane base URL")
	jsonOut := fs.Bool("json", false, "machine-readable output")
	if help, err := parseFlags(fs, args); err != nil {
		return err
	} else if help {
		a.printer(false).Printf("%s", commandHelp["auth"])
		return nil
	}

	store, err := a.openStore()
	if err != nil {
		return err
	}
	base, err := a.apiBaseURL(ctx, store, *apiURL)
	if err != nil {
		return err
	}
	client, err := a.oauthClient(base)
	if err != nil {
		return err
	}

	source := newTokenSource(store, client, a.env.now)
	tok, err := source.ForceRefresh(ctx)
	if err != nil {
		return err
	}

	status, err := a.statusFromStore(ctx, store)
	if err != nil {
		return err
	}
	status.APIBaseURL = base

	p := a.printer(*jsonOut)
	if *jsonOut {
		return p.Emit(status)
	}
	p.Println("Session refreshed.")
	if status.Subject != "" {
		p.Println("Logged in as: " + status.Subject)
	}
	if status.ExpiresAt != "" {
		p.Println("Expires:     " + status.ExpiresAt)
	}
	if tok.Scope != "" {
		p.Println("Scopes:      " + tok.Scope)
	}
	return nil
}

// statusFromStore builds the reported identity without exposing any secret.
func (a *App) statusFromStore(ctx context.Context, store credstore.Store) (authStatus, error) {
	status := authStatus{Store: store.Describe()}
	access, err := optionalValue(ctx, store, credstore.KeyAccessToken)
	if err != nil {
		return status, apperr.Configf("cannot read credential store: %v", err)
	}
	status.Authenticated = access != ""
	if access != "" {
		if claims, ok := oauth.ParseClaims(access); ok && claims.Email != "" {
			status.Email = claims.Email
		}
	}
	status.Subject, _ = optionalValue(ctx, store, credstore.KeySubject)
	if status.Subject == "" {
		status.Subject = status.Email
	}
	status.Scopes, _ = optionalValue(ctx, store, credstore.KeyScopes)
	status.ExpiresAt, _ = optionalValue(ctx, store, credstore.KeyExpiresAt)
	status.APIBaseURL, _ = optionalValue(ctx, store, credstore.KeyAPIBaseURL)
	if status.APIBaseURL == "" {
		status.APIBaseURL = a.env.getenv("WORKFLO_API_URL")
	}
	refresh, err := optionalValue(ctx, store, credstore.KeyRefreshToken)
	if err != nil {
		return status, apperr.Configf("cannot read credential store: %v", err)
	}
	status.HasRefreshToken = refresh != ""
	return status, nil
}

// apiBaseURL resolves the control-plane origin. An explicit flag wins over the
// environment, which wins over the origin recorded at login. The CLI never
// guesses a host.
func (a *App) apiBaseURL(ctx context.Context, store credstore.Store, explicit string) (string, error) {
	if value := strings.TrimSpace(explicit); value != "" {
		return value, nil
	}
	if value := strings.TrimSpace(a.env.getenv("WORKFLO_API_URL")); value != "" {
		return value, nil
	}
	stored, err := optionalValue(ctx, store, credstore.KeyAPIBaseURL)
	if err != nil {
		return "", apperr.Configf("cannot read credential store: %v", err)
	}
	if strings.TrimSpace(stored) != "" {
		return stored, nil
	}
	return "", apperr.Configf("no control-plane URL configured").
		WithHint("pass --api-url or set WORKFLO_API_URL")
}

func (a *App) oauthClient(baseURL string) (*oauth.Client, error) {
	client, err := oauth.New(oauth.Config{
		BaseURL:    baseURL,
		HTTPClient: a.env.HTTPClient,
		Now:        a.env.Now,
		Sleep:      a.env.Sleep,
		UserAgent:  "workflo-cli/" + a.env.Version.Version,
	})
	if err != nil {
		var oe *oauth.Error
		if errors.As(err, &oe) {
			return nil, apperr.Configf("%s", oe.Description)
		}
		return nil, apperr.Configf("%v", err)
	}
	return client, nil
}

func expiryFrom(now time.Time, tok oauth.Token) string {
	if expiry := tok.ExpiresAt(now); !expiry.IsZero() {
		return expiry.UTC().Format(time.RFC3339)
	}
	return ""
}
