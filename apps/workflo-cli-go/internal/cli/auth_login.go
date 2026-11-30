package cli

import (
	"context"
	"errors"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/apperr"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/credstore"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/oauth"
)

// runAuthLogin performs the RFC 8628 device authorization flow against the
// existing /v1/auth endpoints. It collects no password: the user approves the
// device in a browser, and the CLI only ever holds the resulting tokens.
func (a *App) runAuthLogin(ctx context.Context, args []string) error {
	fs := newFlagSet("auth login")
	apiURL := fs.String("api-url", "", "control-plane base URL")
	noBrowser := fs.Bool("no-browser", false, "print the verification URL instead of opening a browser")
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

	device, err := client.RequestDeviceCode(ctx)
	if err != nil {
		return classifyOAuthError(err, "could not start device authorization")
	}

	verification := device.VerificationURIComplete
	if verification == "" {
		verification = device.VerificationURI
	}
	a.printer(false).Diagnostic("To authorize this device, open:\n  %s", verification)
	a.printer(false).Diagnostic("If prompted, enter the code: %s", device.UserCode)
	if !*noBrowser {
		if openErr := a.openBrowser(verification); openErr != nil {
			a.printer(false).Diagnostic("Could not open a browser (%v); open the URL above manually.", openErr)
		}
	}
	a.printer(false).Diagnostic("Waiting for approval...")

	tok, err := client.PollForToken(ctx, device)
	if err != nil {
		return classifyOAuthError(err, "device authorization did not complete")
	}

	now := a.env.now()
	expiresAt := expiryFrom(now, tok)
	subject := ""
	if claims, ok := oauth.ParseClaims(tok.AccessToken); ok {
		if claims.Email != "" {
			subject = claims.Email
		} else {
			subject = claims.Subject
		}
	}
	values := map[string]string{
		credstore.KeyAccessToken:  tok.AccessToken,
		credstore.KeyRefreshToken: tok.RefreshToken,
		credstore.KeyScopes:       tok.Scope,
		credstore.KeyAPIBaseURL:   base,
	}
	if expiresAt != "" {
		values[credstore.KeyExpiresAt] = expiresAt
	}
	if subject != "" {
		values[credstore.KeySubject] = subject
	}
	if err := store.SetAll(ctx, values); err != nil {
		return apperr.Configf("login succeeded but the credentials could not be stored: %v", err)
	}

	status := authStatus{
		Authenticated:   true,
		Subject:         subject,
		Scopes:          tok.Scope,
		ExpiresAt:       expiresAt,
		APIBaseURL:      base,
		HasRefreshToken: tok.RefreshToken != "",
		Store:           store.Describe(),
	}
	if claims, ok := oauth.ParseClaims(tok.AccessToken); ok {
		status.Email = claims.Email
	}

	p := a.printer(*jsonOut)
	if *jsonOut {
		if err := p.Emit(status); err != nil {
			return apperr.Infraf("cannot write JSON result: %v", err)
		}
		return nil
	}
	if subject != "" {
		p.Println("Logged in as: " + subject)
	} else {
		p.Println("Logged in.")
	}
	if status.ExpiresAt != "" {
		p.Println("Expires:     " + status.ExpiresAt)
	}
	if status.Scopes != "" {
		p.Println("Scopes:      " + status.Scopes)
	}
	p.Println("Credential store: " + status.Store.Backend + " (" + status.Store.Path + ")")
	p.Println("  ! " + status.Store.Disclosure)
	return nil
}

// classifyOAuthError maps the server's RFC error codes onto the CLI taxonomy.
// Terminal authorization failures are configuration errors (exit 5); transport
// and 5xx failures are infrastructure errors (exit 6).
func classifyOAuthError(err error, context string) error {
	var oe *oauth.Error
	if !errors.As(err, &oe) {
		return apperr.Infraf("%s: %v", context, err)
	}
	switch oe.Code {
	case "authorization_pending", "slow_down":
		// Polling handles these; reaching here means the deadline was hit.
		return apperr.Authn("%s: %s", context, oe.Description)
	case "access_denied":
		return apperr.Authn("%s: the request was denied in the browser", context)
	case "expired_token":
		return apperr.Authn("%s: the device code expired", context).
			WithHint("run `workflo auth login` again")
	case "invalid_grant", "unauthorized":
		return apperr.Authn("%s: %s", context, oe.Description)
	case "server_error":
		return apperr.Infraf("%s: %s", context, oe.Description)
	default:
		return apperr.Usagef("%s: %s (%s)", context, oe.Description, oe.Code)
	}
}
