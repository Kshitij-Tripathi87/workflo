// Command workflo is the native Workflo CLI (ADR-0024).
//
// It is a self-contained Go binary: no Python, Node or model runtime is
// required to run it.
package main

import (
	"context"
	"os"
	"os/signal"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/cli"
)

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	code := cli.New(cli.Env{}).Run(ctx, os.Args[1:])
	stop()
	os.Exit(code)
}
