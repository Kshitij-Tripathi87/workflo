// Package cli implements the Workflo command tree.
package cli

import (
	"context"
	"io"
)

// Run is a compatibility entrypoint for callers that used the earlier
// package-level runner. New production code should construct App with New
// so it can inject process dependencies and test seams.
func Run(args []string, out, errOut io.Writer) int {
	return New(Env{Stdout: out, Stderr: errOut}).Run(context.Background(), args)
}
