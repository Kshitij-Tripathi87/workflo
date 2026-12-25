"""Launcher refusal checks never start a server or use developer data."""

import socket
import subprocess
import sys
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

    def test_separate_local_assignment_key(self):
        first = app.initialize()
        self.assertEqual(first, app.initialize())
        self.assertEqual(len(bytes.fromhex(first["assignment"]["key"])), 32)
        self.assertNotIn(first["assignment"]["key"], first.values())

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


class MissionRuntime(unittest.TestCase):
    def test_launcher_imports_registry_from_checkout(self):
        env = dict(app.ENV)
        env["PYTHONNOUSERSITE"] = "1"
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "from workflo_worker.mission.registry import build_builtin_registry; "
                    "from uuid import uuid4; assert build_builtin_registry(str(uuid4())).digest()"
                ),
            ],
            cwd=app.CP,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
