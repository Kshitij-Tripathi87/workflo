// Package output renders CLI results in human-readable or JSON form.
//
// Rules: results go to stdout, diagnostics and errors go to stderr, and every
// string that leaves the CLI passes through Redact so a token pasted into an
// error path cannot be echoed back.
package output

import (
	"encoding/json"
	"fmt"
	"io"
	"regexp"
	"strings"
)

// Printer writes command output. JSON mode must emit exactly one JSON document
// on stdout per invocation so callers can pipe `workflo ... --json` into jq.
type Printer struct {
	Out  io.Writer
	Err  io.Writer
	JSON bool
}

// New builds a Printer.
func New(out, errOut io.Writer, jsonMode bool) *Printer {
	return &Printer{Out: out, Err: errOut, JSON: jsonMode}
}

// Printf writes human-readable text to stdout.
func (p *Printer) Printf(format string, args ...any) {
	fmt.Fprintf(p.Out, format, args...)
}

// Println writes a human-readable line to stdout.
func (p *Printer) Println(args ...any) {
	fmt.Fprintln(p.Out, args...)
}

// Emit writes v as indented JSON to stdout.
func (p *Printer) Emit(v any) error {
	enc := json.NewEncoder(p.Out)
	enc.SetIndent("", "  ")
	enc.SetEscapeHTML(false)
	return enc.Encode(v)
}

// Diagnostic writes a redacted line to stderr.
func (p *Printer) Diagnostic(format string, args ...any) {
	fmt.Fprintln(p.Err, Redact(fmt.Sprintf(format, args...)))
}

// Failure writes a redacted error to stderr.
func (p *Printer) Failure(err error) {
	if err == nil {
		return
	}
	fmt.Fprintln(p.Err, Redact(err.Error()))
}

var secretPatterns = []*regexp.Regexp{
	regexp.MustCompile(`(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{8,}`),
	regexp.MustCompile(`\b(gh[pousr]_)[A-Za-z0-9]{16,}`),
	regexp.MustCompile(`\b(sk-)[A-Za-z0-9_-]{16,}`),
	regexp.MustCompile(`\b(AKIA)[0-9A-Z]{12,}`),
	regexp.MustCompile(`(?i)((?:api[_-]?key|token|secret|password)=)[^\s&"']+`),
}

// Redact masks credential-shaped substrings. It is best-effort defence in
// depth: the CLI must never place a secret in a message in the first place.
func Redact(s string) string {
	for _, re := range secretPatterns {
		s = re.ReplaceAllStringFunc(s, func(match string) string {
			loc := re.FindStringSubmatchIndex(match)
			if len(loc) < 4 || loc[2] < 0 {
				return "[REDACTED]"
			}
			prefix := match[loc[2]:loc[3]]
			return prefix + "[REDACTED]"
		})
	}
	return strings.TrimRight(s, "\r\n")
}
