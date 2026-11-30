// Package cli implements the workflo command tree.
//
// This build is the DS-02 foundation: version, doctor, init, config and auth
// status/logout. Run submission, verify and runner management are deliberately
// absent and help says so rather than printing commands that do not work.
package cli

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"time"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/apperr"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/credstore"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/output"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/version"
)

// Env holds the process dependencies a command may use. Tests replace them;
// production passes zero values and gets the real process.
type Env struct {
	Stdout  io.Writer
	Stderr  io.Writer
	Stdin   io.Reader
	Getenv  func(string) string
	Getwd   func() (string, error)
	Version version.Info

	// The fields below are process seams. Tests replace them; production
	// leaves them nil and gets the real clock, HTTP client and browser.
	HTTPClient  *http.Client
	Now         func() time.Time
	Sleep       func(ctx context.Context, d time.Duration) error
	OpenBrowser func(url string) error
}

func (e Env) getenv(key string) string {
	if e.Getenv == nil {
		return ""
	}
	return e.Getenv(key)
}

func (e Env) getwd() (string, error) {
	if e.Getwd == nil {
		return os.Getwd()
	}
	return e.Getwd()
}

func (e Env) now() time.Time {
	if e.Now == nil {
		return time.Now()
	}
	return e.Now()
}

func (a *App) openBrowser(url string) error {
	if a.env.OpenBrowser != nil {
		return a.env.OpenBrowser(url)
	}
	return openBrowser(url)
}

// App is the CLI. It is safe to construct more than once in one process.
type App struct {
	env Env
}

// New builds an App, defaulting unset dependencies to the real process.
func New(env Env) *App {
	if env.Stdout == nil {
		env.Stdout = os.Stdout
	}
	if env.Stderr == nil {
		env.Stderr = os.Stderr
	}
	if env.Stdin == nil {
		env.Stdin = os.Stdin
	}
	if env.Getenv == nil {
		env.Getenv = os.Getenv
	}
	if env.Version.Version == "" {
		env.Version = version.Current()
	}
	return &App{env: env}
}

// Run executes one CLI invocation and returns the process exit status.
func (a *App) Run(ctx context.Context, args []string) int {
	err := a.dispatch(ctx, args)
	if err != nil {
		a.printer(false).Failure(err)
	}
	return int(apperr.ExitCode(err))
}

func (a *App) printer(jsonMode bool) *output.Printer {
	return output.New(a.env.Stdout, a.env.Stderr, jsonMode)
}

func (a *App) dispatch(ctx context.Context, args []string) error {
	if len(args) == 0 {
		a.printRootHelp()
		return nil
	}
	switch args[0] {
	case "-h", "--help", "help":
		return a.runHelp(args[1:])
	case "-v", "--version", "version":
		return a.runVersion(args[1:])
	case "doctor":
		return a.runDoctor(ctx, args[1:])
	case "init":
		return a.runInit(ctx, args[1:])
	case "config":
		return a.runConfig(ctx, args[1:])
	case "auth":
		return a.runAuth(ctx, args[1:])
	case "run":
		if len(args) > 1 && args[1] == "status" {
			return a.runStatus(ctx, args[2:])
		}
		return a.runRun(ctx, args[1:])
	default:
		return apperr.Usagef("unknown command %q", args[0]).WithHint("run `workflo --help`")
	}
}

func (a *App) printRootHelp() {
	fmt.Fprint(a.env.Stdout, rootHelp)
}

func (a *App) runHelp(args []string) error {
	if len(args) == 0 {
		a.printRootHelp()
		return nil
	}
	text, ok := commandHelp[args[0]]
	if !ok {
		return apperr.Usagef("unknown command %q", args[0]).WithHint("run `workflo --help`")
	}
	fmt.Fprint(a.env.Stdout, text)
	return nil
}

func (a *App) runVersion(args []string) error {
	fs := newFlagSet("version")
	jsonOut := fs.Bool("json", false, "print machine-readable build metadata")
	if help, err := parseFlags(fs, args); err != nil {
		return err
	} else if help {
		fmt.Fprint(a.env.Stdout, commandHelp["version"])
		return nil
	}
	p := a.printer(*jsonOut)
	if *jsonOut {
		return p.Emit(a.env.Version)
	}
	p.Println(a.env.Version.String())
	return nil
}

// newFlagSet builds a quiet flag set: the CLI prints its own help and errors.
func newFlagSet(name string) *flag.FlagSet {
	fs := flag.NewFlagSet(name, flag.ContinueOnError)
	fs.SetOutput(io.Discard)
	return fs
}

// parseFlags reports whether help was requested and classifies parse errors.
func parseFlags(fs *flag.FlagSet, args []string) (bool, error) {
	if err := fs.Parse(args); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			return true, nil
		}
		return false, apperr.Usagef("%v", err)
	}
	if fs.NArg() > 0 {
		return false, apperr.Usagef("unexpected argument %q", fs.Arg(0))
	}
	return false, nil
}

// requireSubcommand validates a command group invocation.
func requireSubcommand(group string, args []string, allowed ...string) (string, []string, error) {
	if len(args) == 0 {
		return "", nil, apperr.Usagef("%s requires a subcommand", group).
			WithHint("one of: " + strings.Join(allowed, ", "))
	}
	sub := args[0]
	for _, candidate := range allowed {
		if sub == candidate {
			return sub, args[1:], nil
		}
	}
	return "", nil, apperr.Usagef("unknown %s subcommand %q", group, sub).
		WithHint("one of: " + strings.Join(allowed, ", "))
}

// openStore returns the credential store, classified as a config failure when
// the machine cannot provide one.
func (a *App) openStore() (credstore.Store, error) {
	path, err := credstore.DefaultPath(a.env.getenv)
	if err != nil {
		return nil, apperr.Configf("%v", err)
	}
	store, err := credstore.OpenFile(path)
	if err != nil {
		return nil, apperr.Configf("%v", err)
	}
	return store, nil
}
