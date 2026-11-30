// Package version exposes CLI build metadata and protocol versions.
//
// Version, Commit and BuildDate are injected at release time:
//
//	go build -ldflags "-X .../internal/version.Version=1.0.0 -X ...Commit=<sha> -X ...BuildDate=<rfc3339>"
package version

import (
	"fmt"
	"runtime"
)

// Injected build metadata. The defaults identify an unreleased local build.
var (
	Version   = "0.1.0-dev"
	Commit    = "unknown"
	BuildDate = "unknown"
)

// Protocol and schema identities the CLI speaks. Keeping them here means the
// version command, request headers and diagnostics cannot drift apart.
const (
	// RunnerProtocol is the M1 runner protocol version (see API-CONTRACT-FREEZE-M1.md).
	RunnerProtocol = "m1-runner-v1"
	// CLIAPI is the M1 CLI API surface version (additive to legacy /v1).
	CLIAPI = "m1-cli-v2"
	// ConfigSchema is the .workflo/config.yaml schema version this CLI reads.
	ConfigSchema = 1
)

// Info is the full build identity. The JSON tags are a stable output contract
// for `workflo version --json` and diagnostics.
type Info struct {
	Version        string `json:"version"`
	Commit         string `json:"commit"`
	BuildDate      string `json:"build_date"`
	GoVersion      string `json:"go_version"`
	OS             string `json:"os"`
	Arch           string `json:"arch"`
	RunnerProtocol string `json:"runner_protocol"`
	CLIAPI         string `json:"cli_api"`
	ConfigSchema   int    `json:"config_schema"`
}

// Current reports the running build's identity.
func Current() Info {
	return Info{
		Version:        Version,
		Commit:         Commit,
		BuildDate:      BuildDate,
		GoVersion:      runtime.Version(),
		OS:             runtime.GOOS,
		Arch:           runtime.GOARCH,
		RunnerProtocol: RunnerProtocol,
		CLIAPI:         CLIAPI,
		ConfigSchema:   ConfigSchema,
	}
}

// Platform returns the "<os>/<arch>" pair used in release artifacts.
func (i Info) Platform() string {
	return i.OS + "/" + i.Arch
}

// String renders the multi-line `workflo version` output.
func (i Info) String() string {
	return fmt.Sprintf(
		"workflo %s\ncommit: %s\nbuilt: %s\ngo: %s\nplatform: %s\nprotocols: cli-api=%s runner=%s config-schema=%d",
		i.Version, i.Commit, i.BuildDate, i.GoVersion, i.Platform(),
		i.CLIAPI, i.RunnerProtocol, i.ConfigSchema,
	)
}
