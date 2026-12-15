"""Exercise the desktop controller without interacting with a real operator."""

import sys
import unittest
from unittest.mock import patch

import desktop


class DesktopTests(unittest.TestCase):
    def invoke(self, running=False, git="git", folder="Work flo", choice=2):
        with (
            patch.object(sys, "argv", ["Workflo"]),
            patch.object(desktop.preview, "healthy", return_value=running),
            patch.object(desktop.shutil, "which", return_value=git),
            patch.object(desktop, "choose", return_value=folder),
            patch.object(desktop, "dialog", return_value=choice),
            patch.object(desktop.preview, "main") as main,
        ):
            desktop.launch()
            return sys.argv[1:] if main.called else None

    def test_first_open(self):
        self.assertEqual(self.invoke(), ["start", "--repo", "Work flo"])

    def test_cancel(self):
        self.assertIsNone(self.invoke(folder=""))
        self.assertIsNone(self.invoke(running=True))

    def test_missing_git(self):
        with self.assertRaisesRegex(SystemExit, "Install Git"):
            self.invoke(git=None)

    def test_reopen(self):
        self.assertEqual(self.invoke(running=True, choice=6), ["start"])

    def test_stop(self):
        self.assertEqual(self.invoke(running=True, choice=7), ["stop"])


if __name__ == "__main__":
    unittest.main()
