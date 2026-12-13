"""Launcher refusal checks never start a server or use developer data."""

import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import local_workflo as app


class LocalSafety(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.home = Path(work.name)
        (self.home / ".next").mkdir()
        (self.home / ".next/BUILD_ID").touch()
        self.state = self.home / "state"
        self.state.mkdir(mode=0o700)
        self.enterContext(
            patch.multiple(app, STATE=self.state, CP=self.home, DASH=self.home)
        )
        self.enterContext(patch.object(app.os, "umask"))
        self.enterContext(
            patch.object(
                app, "database", side_effect=AssertionError("unexpected database start")
            )
        )

    def test_missing_key(self):
        (self.state / "cluster").mkdir()
        with self.assertRaisesRegex(RuntimeError, "Missing local keys"):
            app.initialize()
        self.assertFalse((self.state / "keys.json").exists())

    def test_missing_cluster(self):
        app.initialize()
        (self.state / "owner.json").touch()
        with self.assertRaisesRegex(RuntimeError, "Missing local cluster"):
            app.initialize()

    def test_environment(self):
        (self.home / ".env.local").touch()
        with self.assertRaisesRegex(RuntimeError, "env files"):
            app.main(False)

    def test_permissions(self):
        self.state.chmod(0o755)
        with self.assertRaisesRegex(RuntimeError, "private"):
            app.main(False)

    def test_port_in_use(self):
        with (
            patch.object(socket.socket, "bind", side_effect=OSError("occupied")),
            self.assertRaisesRegex(OSError, "occupied"),
        ):
            app.main(False)
        self.assertFalse((self.state / "keys.json").exists())
