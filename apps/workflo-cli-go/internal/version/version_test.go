package version

import (
	"strings"
	"testing"
)

func TestCurrentReportsCompleteIdentity(t *testing.T) {
	info := Current()
	if info.Version == "" || info.Commit == "" || info.GoVersion == "" {
		t.Fatalf("incomplete identity: %+v", info)
	}
	if info.OS == "" || info.Arch == "" {
		t.Fatalf("missing platform: %+v", info)
	}
	if info.Platform() != info.OS+"/"+info.Arch {
		t.Fatalf("Platform() = %q", info.Platform())
	}
	if info.ConfigSchema != ConfigSchema {
		t.Fatalf("ConfigSchema = %d", info.ConfigSchema)
	}
}

func TestStringIncludesProtocols(t *testing.T) {
	info := Current()
	s := info.String()
	for _, want := range []string{Version, info.Platform(), CLIAPI, RunnerProtocol, "config-schema=1"} {
		if !strings.Contains(s, want) {
			t.Errorf("version output missing %q:\n%s", want, s)
		}
	}
}

func TestProtocolConstants(t *testing.T) {
	if RunnerProtocol != "m1-runner-v1" {
		t.Fatalf("RunnerProtocol = %q", RunnerProtocol)
	}
	if CLIAPI != "m1-cli-v2" {
		t.Fatalf("CLIAPI = %q", CLIAPI)
	}
}
