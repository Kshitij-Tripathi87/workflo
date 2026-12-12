"""Native launch and lifecycle controls for the bundled local pilot."""

import os
from pathlib import Path
import shutil
import subprocess
import sys

import preview


def dialog(message, question=False):
    if os.name == "nt":
        import ctypes

        return ctypes.windll.user32.MessageBoxW(
            None, message, "Workflo Pilot", 35 if question else 16
        )
    options = ('buttons {"Cancel", "Stop", "Open"} default button "Open"'
               if question else 'buttons {"OK"}')
    result = subprocess.run(
        ["/usr/bin/osascript", "-e", "on run argv", "-e",
         f'display dialog (item 1 of argv) with title "Workflo Pilot" {options}',
         "-e", "return button returned of result", "-e", "end run", message],
        capture_output=True, text=True,
    )
    return {"Open": 6, "Stop": 7}.get(result.stdout.strip(), 2)


def choose():
    if os.name == "nt":
        command = [
            str(Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"),
            "-NoProfile", "-STA", "-Command",
            "Add-Type -AssemblyName System.Windows.Forms; "
            "$f=New-Object System.Windows.Forms.FolderBrowserDialog; "
            "$f.Description='Choose a trusted Git checkout for manifest verification'; "
            "$f.ShowNewFolderButton=$false; "
            "if ($f.ShowDialog() -eq 'OK') {"
            "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
            "[Console]::Write($f.SelectedPath)}",
        ]
    else:
        command = ["/usr/bin/osascript", "-e",
                   'POSIX path of (choose folder with prompt "Choose a trusted Git checkout for manifest verification")']
    result = subprocess.run(command, capture_output=True, encoding="utf8",
                            creationflags=0x08000000 if os.name == "nt" else 0)
    if result.returncode and "-128" not in result.stderr:
        raise SystemExit("Cannot open the folder chooser.")
    return result.stdout.rstrip("\r\n")


def launch():
    if preview.healthy():
        choice = dialog("Workflo is running. Open the dashboard (Yes) or stop the service (No)?", True)
        if choice not in (6, 7):
            return
        sys.argv.append("start" if choice == 6 else "stop")
    else:
        if not shutil.which("git"):
            raise SystemExit("Install Git and reopen Workflo.")
        root = choose()
        if not root:
            return
        sys.argv.extend(["start", "--repo", root])
    preview.main()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        preview.main()
    else:
        try:
            launch()
        except (OSError, ValueError, SystemExit) as error:
            dialog(str(error))
            raise SystemExit(1) from None
