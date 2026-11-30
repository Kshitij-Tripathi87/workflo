// Package apperr classifies CLI failures.
//
// Every failure the CLI reports carries a Kind (what went wrong) and a Code
// (the process exit status from package exitcode). The taxonomy deliberately
// keeps execution, QA and trust outcomes separate: a failing test is a QA
// finding, not an infrastructure failure, and an unverified receipt is never
// reported as a successful run.
package apperr

import (
	"context"
	"errors"
	"fmt"

	"github.com/kshitij-tripathi87/workflo/apps/workflo-cli-go/internal/exitcode"
)

// Kind is the failure family used for human output and future structured logs.
type Kind string

const (
	KindUsage          Kind = "USAGE"
	KindConfiguration  Kind = "CONFIGURATION"
	KindAuthentication Kind = "AUTHENTICATION"
	KindAuthorization  Kind = "AUTHORIZATION"
	KindPolicy         Kind = "POLICY"
	KindAdmission      Kind = "ADMISSION"
	KindExecution      Kind = "EXECUTION"
	KindQA             Kind = "QA"
	KindTrust          Kind = "TRUST"
	KindInfrastructure Kind = "INFRASTRUCTURE"
	KindCanceled       Kind = "CANCELED"
)

// Error is a classified CLI failure. It never carries credentials: callers
// must not put secrets in Message or Hint.
type Error struct {
	Kind    Kind
	Code    exitcode.Code
	Message string
	Hint    string
	cause   error
}

func (e *Error) Error() string {
	if e == nil {
		return ""
	}
	if e.Hint == "" {
		return fmt.Sprintf("%s: %s", e.Kind, e.Message)
	}
	return fmt.Sprintf("%s: %s (%s)", e.Kind, e.Message, e.Hint)
}

// Unwrap exposes the underlying cause, if any.
func (e *Error) Unwrap() error { return e.cause }

// WithHint returns a copy carrying an actionable hint.
func (e *Error) WithHint(hint string) *Error {
	c := *e
	c.Hint = hint
	return &c
}

// New builds a classified error with an explicit exit code.
func New(kind Kind, code exitcode.Code, message string) *Error {
	return &Error{Kind: kind, Code: code, Message: message}
}

// Wrap builds a classified error that keeps err as its cause.
func Wrap(err error, kind Kind, code exitcode.Code, message string) *Error {
	return &Error{Kind: kind, Code: code, Message: message, cause: err}
}

// Usagef reports invalid flags or arguments.
func Usagef(format string, args ...any) *Error {
	return New(KindUsage, exitcode.ConfigurationError, fmt.Sprintf(format, args...))
}

// Configf reports unusable project or global configuration.
func Configf(format string, args ...any) *Error {
	return New(KindConfiguration, exitcode.ConfigurationError, fmt.Sprintf(format, args...))
}

// Authn reports missing or rejected credentials.
func Authn(format string, args ...any) *Error {
	return New(KindAuthentication, exitcode.ConfigurationError, fmt.Sprintf(format, args...))
}

// Authz reports an authenticated principal without permission.
func Authz(format string, args ...any) *Error {
	return New(KindAuthorization, exitcode.ConfigurationError, fmt.Sprintf(format, args...))
}

// Policyf reports a policy decision that blocked the requested work.
func Policyf(format string, args ...any) *Error {
	return New(KindPolicy, exitcode.PolicyBlocked, fmt.Sprintf(format, args...))
}

// Infraf reports host or dependency failure. The run cannot produce a receipt.
func Infraf(format string, args ...any) *Error {
	return New(KindInfrastructure, exitcode.InfrastructureError, fmt.Sprintf(format, args...))
}

// Executionf reports that execution failed before a trustworthy receipt existed.
func Executionf(format string, args ...any) *Error {
	return New(KindExecution, exitcode.ExecutionFailed, fmt.Sprintf(format, args...))
}

// Trustf reports that receipt or evidence verification failed.
func Trustf(format string, args ...any) *Error {
	return New(KindTrust, exitcode.VerificationFailed, fmt.Sprintf(format, args...))
}

// QAf reports that the run completed and its checks failed. A receipt exists.
func QAf(format string, args ...any) *Error {
	return New(KindQA, exitcode.VerifiedWithFindings, fmt.Sprintf(format, args...))
}

// Canceledf reports user cancellation.
func Canceledf(format string, args ...any) *Error {
	return New(KindCanceled, exitcode.Canceled, fmt.Sprintf(format, args...))
}

// ExitCode maps any error to the process exit status. Unclassified errors are
// infrastructure failures: the CLI must not claim a QA or trust verdict it did
// not establish.
func ExitCode(err error) exitcode.Code {
	if err == nil {
		return exitcode.Verified
	}
	var classified *Error
	if errors.As(err, &classified) {
		return classified.Code
	}
	if errors.Is(err, context.Canceled) {
		return exitcode.Canceled
	}
	if errors.Is(err, context.DeadlineExceeded) {
		return exitcode.InfrastructureError
	}
	return exitcode.InfrastructureError
}
