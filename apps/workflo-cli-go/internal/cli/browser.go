package cli

import (
	"fmt"
	"os/exec"
	"runtime"
)

// openBrowser opens a verification URL with the platform's default handler.
// The flow never depends on it: the CLI always prints the URL and user code,
// so a headless or failed launch still lets the user approve the device.
func openBrowser(url string) error {
	var cmd *exec.Cmd
	switch runtime.GOOS {
	case "windows":
		// rundll32 opens the default handler without a shell, so URL
		// metacharacters cannot be interpreted as commands.
		cmd = exec.Command("rundll32", "url.dll,FileProtocolHandler", url)
	case "darwin":
		cmd = exec.Command("open", url)
	default:
		cmd = exec.Command("xdg-open", url)
	}
	if err := cmd.Start(); err != nil {
		return fmt.Errorf("cannot launch a browser: %w", err)
	}
	// Do not wait: the user may take minutes to approve.
	go func() { _ = cmd.Wait() }()
	return nil
}
