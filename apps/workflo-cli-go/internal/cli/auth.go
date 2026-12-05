package cli

import (
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"os/signal"
	"runtime"
	"strings"
	"time"

	"github.com/Kshitij-Tripathi87/workflo/apps/workflo-cli-go/internal/auth"
)

const (
	workfloOAuthClientID = "workflo_cli"
	AuthenticationError  = 6
)

var workfloOAuthScopes = []string{
	"openid",
	"profile",
	"offline_access",
	"workflo:runs:create",
	"workflo:runs:read",
	"workflo:receipts:read",
	"workflo:projects:read",
}

const authHelp = `Workflo authentication

Usage:
  workflo auth login [--base-url <origin>] [--allow-insecure-loopback] [--no-browser]
  workflo auth status
  workflo auth logout

Environment:
  WORKFLO_AUTH_BASE_URL   Control-plane origin (HTTPS required outside numeric loopback)

Examples:
  workflo auth login --base-url https://control.example
  workflo auth login --base-url http://127.0.0.1:3001 --allow-insecure-loopback
  workflo auth status
  workflo auth logout

Refresh credentials are stored only in the native OS credential vault.
`

func runAuth(args []string, out, errOut io.Writer) int {
	if len(args) == 0 || args[0] == "--help" || args[0] == "-h" {
		fmt.Fprint(out, authHelp)
		return 0
	}
	switch args[0] {
	case "login":
		return authLogin(args[1:], out, errOut)
	case "status":
		if len(args) != 1 {
			fmt.Fprintln(errOut, "error: auth status accepts no arguments")
			return ConfigurationError
		}
		return authStatus(out, errOut)
	case "logout":
		if len(args) != 1 {
			fmt.Fprintln(errOut, "error: auth logout accepts no arguments")
			return ConfigurationError
		}
		return authLogout(out, errOut)
	default:
		fmt.Fprintln(errOut, "error: unsupported auth command; use workflo auth --help")
		return ConfigurationError
	}
}

func authLogin(args []string, out, errOut io.Writer) int {
	baseURL := os.Getenv("WORKFLO_AUTH_BASE_URL")
	allowInsecure := false
	noBrowser := false
	seen := make(map[string]bool)

	for i := 0; i < len(args); i++ {
		switch args[i] {
		case "--base-url":
			if seen["base-url"] || i+1 >= len(args) || strings.HasPrefix(args[i+1], "--") {
				fmt.Fprintln(errOut, "error: --base-url requires one origin and may be used only once")
				return ConfigurationError
			}
			seen["base-url"] = true
			i++
			baseURL = args[i]
		case "--allow-insecure-loopback":
			if seen["allow-insecure-loopback"] {
				fmt.Fprintln(errOut, "error: duplicate --allow-insecure-loopback")
				return ConfigurationError
			}
			seen["allow-insecure-loopback"] = true
			allowInsecure = true
		case "--no-browser":
			if seen["no-browser"] {
				fmt.Fprintln(errOut, "error: duplicate --no-browser")
				return ConfigurationError
			}
			seen["no-browser"] = true
			noBrowser = true
		default:
			fmt.Fprintln(errOut, "error: unsupported auth login option")
			return ConfigurationError
		}
	}
	if baseURL == "" {
		fmt.Fprintln(errOut, "error: set WORKFLO_AUTH_BASE_URL or pass --base-url; HTTPS is required except for explicitly allowed numeric loopback")
		return ConfigurationError
	}

	client, err := auth.NewClient(baseURL, allowInsecure)
	if err != nil {
		fmt.Fprintln(errOut, "error: invalid control-plane origin; use HTTPS, or explicitly allow HTTP on a numeric loopback IP")
		return ConfigurationError
	}
	defer client.Close()

	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt)
	defer cancel()

	device, err := client.RequestDeviceCode(ctx, workfloOAuthClientID, workfloOAuthScopes)
	if err != nil {
		fmt.Fprintf(errOut, "error: could not start device authorization: %v\n", err)
		return AuthenticationError
	}
	fmt.Fprintf(out, "Verification URL: %s\nUser code: %s\n", device.VerificationURIComplete, device.UserCode)
	if !noBrowser {
		if err := openVerificationURL(device.VerificationURIComplete); err != nil {
			fmt.Fprintln(out, "Browser could not be opened automatically; use the verification URL above.")
		}
	}
	fmt.Fprintln(out, "Waiting for authorization...")

	token, err := client.PollForToken(ctx, device, workfloOAuthClientID, workfloOAuthScopes)
	if err != nil {
		if errors.Is(err, context.Canceled) {
			fmt.Fprintln(errOut, "error: device authorization cancelled")
			return 130
		}
		fmt.Fprintf(errOut, "error: device authorization failed: %v\n", err)
		return AuthenticationError
	}

	store := auth.NewKeyringStore()
	lockCtx, lockCancel := context.WithTimeout(ctx, 15*time.Second)
	defer lockCancel()
	unlock, err := auth.LockVault(lockCtx)
	if err == nil {
		defer unlock()
		err = store.Save(auth.Session{
			BaseURL:       client.Origin(),
			RefreshToken:  token.RefreshToken,
			AllowInsecure: allowInsecure,
		})
	}
	if err != nil {
		// The credential vault rejected storage; revoke the newly issued
		// refresh token instead of leaving an unreachable active session.
		revokeCtx, revokeCancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer revokeCancel()
		_ = client.RevokeToken(revokeCtx, token.RefreshToken, workfloOAuthClientID)
		fmt.Fprintln(errOut, "error: native OS credential vault unavailable; login was not saved")
		return AuthenticationError
	}
	fmt.Fprintln(out, "Authenticated. Refresh credentials were stored in the native OS credential vault.")
	return 0
}

func authStatus(out, errOut io.Writer) int {
	store := auth.NewKeyringStore()
	session, found, err := store.Load()
	if err != nil {
		fmt.Fprintln(errOut, "error: native OS credential vault could not be read")
		return AuthenticationError
	}
	if !found {
		fmt.Fprintln(out, "Not authenticated. Run workflo auth login.")
		return 0
	}
	fmt.Fprintln(out, "Authenticated: local refresh credential found")
	fmt.Fprintf(out, "Control plane: %s\n", session.BaseURL)
	fmt.Fprintln(out, "Server-side validity: not checked; the control plane validates the credential on use")
	fmt.Fprintln(out, "Credential storage: native OS vault")
	return 0
}

func authLogout(out, errOut io.Writer) int {
	ctx, cancel := context.WithTimeout(context.Background(), 15*time.Second)
	defer cancel()
	unlock, err := auth.LockVault(ctx)
	if err != nil {
		fmt.Fprintln(errOut, "error: could not lock the Workflo credential vault")
		return AuthenticationError
	}
	defer unlock()
	store := auth.NewKeyringStore()
	session, found, err := store.Load()
	if err != nil {
		fmt.Fprintln(errOut, "error: native OS credential vault could not be read")
		return AuthenticationError
	}
	if !found {
		fmt.Fprintln(out, "Not authenticated.")
		return 0
	}

	client, err := auth.NewClient(session.BaseURL, session.AllowInsecure)
	if err != nil {
		fmt.Fprintln(errOut, "error: stored control-plane origin is invalid; local credential cleanup will still be attempted")
		if clearErr := store.Clear(); clearErr != nil {
			fmt.Fprintln(errOut, "error: local credentials could not be removed from the OS vault")
			return AuthenticationError
		}
		return AuthenticationError
	}
	defer client.Close()

	revokeErr := client.RevokeToken(ctx, session.RefreshToken, workfloOAuthClientID)
	clearErr := store.Clear()
	if clearErr != nil {
		fmt.Fprintln(errOut, "error: local credentials could not be removed from the OS vault")
		return AuthenticationError
	}
	if revokeErr != nil {
		fmt.Fprintln(out, "Local credentials removed; server-side revocation could not be confirmed.")
		return AuthenticationError
	}
	fmt.Fprintln(out, "Logged out. Refresh credential revoked and local credentials removed.")
	return 0
}

func openVerificationURL(rawURL string) error {
	var command *exec.Cmd
	switch runtime.GOOS {
	case "windows":
		command = exec.Command("rundll32", "url.dll,FileProtocolHandler", rawURL)
	case "darwin":
		command = exec.Command("open", rawURL)
	case "linux":
		command = exec.Command("xdg-open", rawURL)
	default:
		return errors.New("unsupported platform")
	}
	command.Stdout = io.Discard
	command.Stderr = io.Discard
	if err := command.Start(); err != nil {
		return err
	}
	return command.Process.Release()
}
