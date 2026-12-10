"""tools/anki-sync-upgrade.sh, run against a stub venv, curl and systemctl:
an unchanged version is still asked whether the server answers, restarted
once if it does not, and the run fails if that does not bring it back
(audit 2026-12-08, Y12)."""

import subprocess
import tempfile
import unittest
from pathlib import Path

from tests._helpers import SITE_ROOT, script_env, stub_bin

SCRIPT = SITE_ROOT / "tools" / "anki-sync-upgrade.sh"

# The venv's python: anki imports, its version is fixed, pip changes nothing.
PYTHON = """#!/bin/sh
case "$*" in
  *buildinfo*) echo 25.09 ;;
esac
exit 0
"""
# curl answers when the server is up: always with UP set, or once restarted
# with RESTART_FIXES set.
CURL = """#!/bin/sh
[ -n "$UP" ] && exit 0
[ -n "$RESTART_FIXES" ] && [ -e "$STATE/restarted" ] && exit 0
exit 7
"""
SYSTEMCTL = """#!/bin/sh
echo "systemctl $*" >> "$STATE/calls"
[ "$1" = restart ] && touch "$STATE/restarted"
exit 0
"""


class UnchangedRuns(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name)
        self.venv = self.state / "venv"
        stub_bin(self.venv / "bin", ["python"], PYTHON)
        self.bin = stub_bin(self.state / "stubs", ["curl"], CURL)
        stub_bin(self.bin, ["systemctl"], SYSTEMCTL)

    def run_upgrade(self, **env):
        return subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True,
                              env=script_env(self.bin, VENV=str(self.venv), PROBE_SECS="1",
                                             STATE=str(self.state), **env))

    def calls(self):
        path = self.state / "calls"
        return path.read_text().splitlines() if path.exists() else []

    def test_an_answering_server_is_left_alone(self):
        done = self.run_upgrade(UP="1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("unchanged, answering", done.stdout)
        self.assertEqual(self.calls(), [])

    def test_a_silent_server_is_restarted_once(self):
        done = self.run_upgrade(RESTART_FIXES="1")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("answering after a restart", done.stdout)
        self.assertEqual(self.calls(), ["systemctl restart anki-sync"])

    def test_a_server_a_restart_does_not_bring_back_fails_the_run(self):
        done = self.run_upgrade()
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertIn("does not answer after a restart", done.stdout)
        self.assertEqual(self.calls(), ["systemctl restart anki-sync"])


if __name__ == "__main__":
    unittest.main()
