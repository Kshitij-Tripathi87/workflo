package main

import (
	"os"

	"github.com/Kshitij-Tripathi87/workflo/apps/workflo-cli-go/internal/cli"
)

func main() {
	os.Exit(cli.Run(os.Args[1:], os.Stdout, os.Stderr))
}
