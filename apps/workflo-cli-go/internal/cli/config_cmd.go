package cli

import (
	"context"
	"path/filepath"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/apperr"
	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/config"
)

func (a *App) runConfig(_ context.Context, args []string) error {
	sub, rest, err := requireSubcommand("config", args, "validate", "show")
	if err != nil {
		return err
	}
	switch sub {
	case "validate":
		return a.runConfigValidate(rest)
	default:
		return a.runConfigShow(rest)
	}
}

func (a *App) runConfigValidate(args []string) error {
	fs := newFlagSet("config validate")
	path := fs.String("path", ".", "project root")
	jsonOut := fs.Bool("json", false, "machine-readable output")
	if help, err := parseFlags(fs, args); err != nil {
		return err
	} else if help {
		a.printer(false).Printf("%s", commandHelp["config"])
		return nil
	}

	cfgPath, cfg, warnings, err := a.loadProjectConfig(*path)
	if err != nil {
		return err
	}

	p := a.printer(*jsonOut)
	if *jsonOut {
		return p.Emit(struct {
			Path     string   `json:"path"`
			Valid    bool     `json:"valid"`
			Warnings []string `json:"warnings,omitempty"`
			Schema   int      `json:"schema_version"`
		}{Path: cfgPath, Valid: true, Warnings: warnings, Schema: cfg.Version})
	}

	p.Println("Config valid: " + cfgPath)
	p.Println("  schema:   v1")
	p.Println("  test:     " + cfg.Project.TestCommand)
	p.Println("  security: " + cfg.Security.Mode)
	if len(warnings) > 0 {
		p.Println("")
		for _, w := range warnings {
			p.Println("  ! " + w)
		}
	}
	return nil
}

func (a *App) runConfigShow(args []string) error {
	fs := newFlagSet("config show")
	path := fs.String("path", ".", "project root")
	jsonOut := fs.Bool("json", false, "machine-readable output")
	if help, err := parseFlags(fs, args); err != nil {
		return err
	} else if help {
		a.printer(false).Printf("%s", commandHelp["config"])
		return nil
	}

	_, cfg, _, err := a.loadProjectConfig(*path)
	if err != nil {
		return err
	}
	rendered, err := config.Marshal(cfg)
	if err != nil {
		return err
	}
	p := a.printer(*jsonOut)
	if *jsonOut {
		return p.Emit(cfg)
	}
	p.Printf("%s", rendered)
	return nil
}

func (a *App) loadProjectConfig(path string) (string, *config.Config, []string, error) {
	root, err := filepath.Abs(path)
	if err != nil {
		return "", nil, nil, apperr.Usagef("invalid --path %q: %v", path, err)
	}
	cfgPath := config.Path(root)
	cfg, warnings, err := config.Load(cfgPath)
	if err != nil {
		return cfgPath, nil, warnings, err
	}
	return cfgPath, cfg, warnings, nil
}
