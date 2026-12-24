"""tools/anubis-observations-backup.sh against a real borg repository in a
scratch directory: the crawl evidence goes off the VPS whole, is read back
out of the repository and checked against the store's own hashes before
anything is stamped, and never while the collector is writing
(audit 2026-12-08, Y07)."""

import fcntl
import gzip
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests._helpers import SITE_ROOT, script_env

SCRIPT = SITE_ROOT / "tools" / "anubis-observations-backup.sh"
spec = importlib.util.spec_from_file_location("anubis_observe", SITE_ROOT / "tools" / "anubis-observe.py")
observe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(observe)


@unittest.skipUnless(shutil.which("borg"), "needs borg")
class ObservationsBackup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.source = self.dir / "anubis-observations"
        self.live = self.source / "live"
        for name in ("nginx", "events", "samples"):
            (self.live / name).mkdir(parents=True)
        (self.source / "20261014T201402Z").mkdir()
        (self.source / "20261014T201402Z" / "snapshot.txt").write_text("october\n")
        self.repo = self.dir / "repo"
        self.env = script_env(BORG_REPO=str(self.repo), BORG_PASSPHRASE="", BORG_LOCK_WAIT="5",
                              BORG_BASE_DIR=str(self.dir / "borg-home"),
                              BORG_UNKNOWN_UNENCRYPTED_REPO_ACCESS_IS_OK="yes",
                              SOURCE=str(self.source), STAMP_DIR=str(self.dir / "stamps"),
                              COLLECTOR_LOCK_WAIT="1", TMPDIR=str(self.dir))
        subprocess.run(["borg", "init", "--encryption=none", str(self.repo)], env=self.env,
                       check=True, capture_output=True)
        self.manifest = {"schema": 1, "archives": {}, "cache": {}}
        self.log = self.dir / "site.access.json.log"

    def capture(self, text):
        """A log line preserved as anubis-observe.py preserves it."""
        with self.log.open("a") as stream:
            stream.write(json.dumps({"time": "2026-12-01T00:00:00+00:00", "request_id": text}) + "\n")
        observe.archive_file(self.log, self.live, self.manifest, "site")
        (self.live / "manifest.json").write_text(json.dumps(self.manifest))

    def event(self, name, text):
        with gzip.open(self.live / "events" / name, "wb") as stream:
            stream.write(text.encode())

    def run_backup(self):
        return subprocess.run(["bash", str(SCRIPT)], env=self.env, capture_output=True, text=True)

    def archives(self):
        out = subprocess.run(["borg", "list", "--short", str(self.repo)], env=self.env,
                             check=True, capture_output=True, text=True).stdout
        return out.split()

    def test_the_store_goes_off_host_whole_and_is_read_back(self):
        self.capture("one")
        self.event("20261201T000001.000001Z.jsonl.gz", "e1\n")
        self.event("20261201T000501.000001Z.jsonl.gz", "e2\n")
        observe.roll_events(self.live, "2026-12-02")
        done = self.run_backup()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("read back 1 evidence archive(s) and 1 day(s) of events", done.stdout)
        self.assertTrue((self.dir / "stamps" / "last-success").exists())
        [name] = self.archives()
        self.assertTrue(name.startswith("anubis-observations-"))
        paths = subprocess.run(["borg", "list", "--format", "{path}{NL}", f"{self.repo}::{name}"],
                               env=self.env, check=True, capture_output=True, text=True).stdout.split()
        root = str(self.source).lstrip("/")
        self.assertIn(f"{root}/20261014T201402Z/snapshot.txt", paths)
        self.assertIn(f"{root}/live/events/daily/2026-12-01.jsonl.gz", paths)
        self.assertNotIn(f"{root}/live/lock", paths)

    def test_a_later_run_reads_back_only_what_is_new(self):
        self.capture("one")
        self.assertEqual(self.run_backup().returncode, 0)
        done = self.run_backup()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("read back 0 evidence archive(s)", done.stdout)
        self.capture("two")
        done = self.run_backup()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("read back 1 evidence archive(s)", done.stdout)
        self.assertEqual(len(set(self.archives())), 3)

    def test_evidence_that_does_not_match_its_record_is_not_stamped(self):
        self.capture("one")
        entry = next(iter(self.manifest["archives"].values()))
        entry["raw_sha256"] = "0" * 64
        (self.live / "manifest.json").write_text(json.dumps(self.manifest))
        done = self.run_backup()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("not what manifest.json records", done.stderr)
        self.assertFalse((self.dir / "stamps" / "last-success").exists())

    def test_verify_reads_the_whole_of_an_archive_and_takes_nothing(self):
        """The nightly run reads back what is new; --verify, all of it."""
        self.capture("one")
        self.event("20261201T000001.000001Z.jsonl.gz", "e1\n")
        observe.roll_events(self.live, "2026-12-02")
        self.assertEqual(self.run_backup().returncode, 0)
        self.capture("two")
        self.assertEqual(self.run_backup().returncode, 0)
        stamp = (self.dir / "stamps" / "last-success").read_text()
        newest = self.archives()[-1]
        for args in ([], [newest]):
            with self.subTest(args=args):
                done = subprocess.run(["bash", str(SCRIPT), "--verify", *args], env=self.env,
                                      capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                held = len(self.manifest["archives"])
                self.assertIn(f"read back {held} evidence archive(s) and 1 day(s) of events", done.stdout)
                self.assertIn(f"::{newest} reads back whole", done.stdout)
        self.assertEqual(len(self.archives()), 2)
        self.assertEqual((self.dir / "stamps" / "last-success").read_text(), stamp)

    def test_verify_finds_old_evidence_that_no_longer_matches_its_record(self):
        # Captured before the last success, so the nightly read-back passes it by.
        self.capture("one")
        self.assertEqual(self.run_backup().returncode, 0)
        entry = next(iter(self.manifest["archives"].values()))
        entry["raw_sha256"] = "0" * 64
        (self.live / "manifest.json").write_text(json.dumps(self.manifest))
        done = self.run_backup()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("read back 0 evidence archive(s)", done.stdout)
        done = subprocess.run(["bash", str(SCRIPT), "--verify"], env=self.env, capture_output=True, text=True)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("not what manifest.json records", done.stderr)

    def test_the_monthly_off_site_verify_covers_the_set(self):
        self.capture("one")
        self.assertEqual(self.run_backup().returncode, 0)
        env = dict(self.env, OFFSITE_PREFIXES="anubis-observations", VERIFY_BIN_DIR=str(SCRIPT.parent))
        done = subprocess.run(["bash", str(SCRIPT.parent / "vps-offsite-verify.sh")], env=env,
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("reads back whole", done.stdout)
        self.assertIn("vps-offsite-verify: ok", done.stdout)
        # The default list names it: every set, as systemd/README.md says.
        listed = re.search(r"^PREFIXES=\$\{OFFSITE_PREFIXES:-([^}]*)\}", (SCRIPT.parent / "vps-offsite-verify.sh").read_text(), re.M)
        self.assertIn("anubis-observations", listed.group(1).split())

    def test_nothing_is_taken_while_the_collector_holds_its_lock(self):
        self.capture("one")
        with (self.live / "lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            done = self.run_backup()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("collector held its lock", done.stderr)
        self.assertEqual(self.archives(), [])

    def test_an_unset_repository_is_refused(self):
        self.env.pop("BORG_REPO")
        done = self.run_backup()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("BORG_REPO is unset", done.stderr)


if __name__ == "__main__":
    unittest.main()
