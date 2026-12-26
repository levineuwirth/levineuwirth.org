"""tools/backup-pair.sh: the archive-and-checksum steps the five VPS backup
scripts share — finalizing a pair, retention over complete pairs only, the
sweep of what a killed run leaves (cleanup pass, 2026-10-04), the archive a
verify reads and the off-host copy (audit 2026-12-24, S-7)."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parents[1] / "tools" / "backup-pair.sh"


def bash(script: str, cwd: Path) -> subprocess.CompletedProcess:
    prelude = f'set -euo pipefail\nlog() {{ echo "log: $*"; }}\ndie() {{ echo "die: $*" >&2; exit 1; }}\n. "{LIB}"\n'
    return subprocess.run(["bash", "-c", prelude + script], cwd=cwd, capture_output=True, text=True, timeout=30)


@unittest.skipUnless(shutil.which("sha256sum"), "sha256sum not installed")
class BackupPairTests(unittest.TestCase):
    def setUp(self):
        self.dest = Path(tempfile.mkdtemp(prefix="backup-pair-"))
        self.addCleanup(shutil.rmtree, self.dest)

    def touch(self, *names):
        for n in names:
            (self.dest / n).write_text(n)

    def test_finalize_writes_a_verifiable_pair_and_announces_nothing(self):
        self.touch(".couchdb-T1.tar.gz.partial")
        done = bash(f'pair_finalize "{self.dest}/.couchdb-T1.tar.gz.partial" '
                    f'"{self.dest}/.couchdb-T1.tar.gz.sha256.partial" "{self.dest}/couchdb-T1.tar.gz"', self.dest)
        self.assertEqual(done.returncode, 0, done.stderr)
        # No LATEST or last-success yet: a script that verifies further
        # publishes only once its check passes.
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()),
                         ["couchdb-T1.tar.gz", "couchdb-T1.tar.gz.sha256"])
        check = subprocess.run(["sha256sum", "-c", "couchdb-T1.tar.gz.sha256"], cwd=self.dest, capture_output=True)
        self.assertEqual(check.returncode, 0)

    def test_publish_points_latest_and_stamps_success(self):
        self.touch("couchdb-T1.tar.gz")
        done = bash(f'pair_publish "{self.dest}/couchdb-T1.tar.gz"', self.dest)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.dest / "LATEST").resolve(), (self.dest / "couchdb-T1.tar.gz").resolve())
        self.assertTrue((self.dest / "last-success").read_text().strip())

    def test_lock_refuses_a_second_run(self):
        import fcntl
        with open(self.dest / ".backup.lock", "w") as held:
            fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
            done = bash(f'pair_lock "{self.dest}"; echo got-it', self.dest)
        self.assertNotEqual(done.returncode, 0)
        self.assertNotIn("got-it", done.stdout)
        self.assertIn("another backup", done.stderr)
        free = bash(f'pair_lock "{self.dest}"; echo got-it', self.dest)
        self.assertIn("got-it", free.stdout)

    def test_lock_makes_the_destination_its_owner_s_alone(self):
        # The archives hold hashes, tokens and keys. A directory that was
        # there before the script ran kept its mode (audit 2026-12-24, S-8).
        there = self.dest / "made-by-hand"
        there.mkdir(mode=0o755)
        there.chmod(0o755)
        for dest in (there, self.dest / "new"):
            done = bash(f'pair_lock "{dest}"', self.dest)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(dest.stat().st_mode & 0o777, 0o700, dest.name)

    def test_readback_refuses_a_tarball_cut_short(self):
        # Before it may count as a backup (audit 2026-12-24, S-6).
        (self.dest / "stage").mkdir()
        (self.dest / "stage/data").write_bytes(os.urandom(200_000))
        whole = self.dest / ".x.tar.gz.partial"
        subprocess.run(["tar", "czf", str(whole), "-C", str(self.dest / "stage"), "."], check=True)
        done = bash(f'pair_readback "{whole}"; echo "went on"', self.dest)
        self.assertEqual((done.returncode, done.stdout), (0, "went on\n"), done.stderr)
        cut = self.dest / ".y.tar.gz.partial"
        cut.write_bytes(whole.read_bytes()[:100_000])
        done = bash(f'pair_readback "{cut}"; echo "went on"', self.dest)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("does not read back", done.stderr)
        self.assertNotIn("went on", done.stdout)

    def test_prune_keeps_the_newest_complete_pairs_and_sweeps_debris(self):
        self.touch("anki-20261001.tar.gz", "anki-20261001.tar.gz.sha256",
                   "anki-20261002.tar.gz", "anki-20261002.tar.gz.sha256",
                   "anki-20261003.tar.gz", "anki-20261003.tar.gz.sha256",
                   "anki-20261004.tar.gz",                                  # incomplete: left alone
                   ".anki-20261005.tar.gz.partial", ".anki-20261005.sha256.partial",  # a killed run
                   "anki-20260930.tar.gz.sha256",                           # orphan checksum
                   "couchdb-20261001.tar.gz", ".couchdb-x.partial")         # another set: untouched
        done = bash(f'pair_prune "{self.dest}" anki 2', self.dest)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(p.name for p in self.dest.iterdir()), [
            ".couchdb-x.partial",
            "anki-20261002.tar.gz", "anki-20261002.tar.gz.sha256",
            "anki-20261003.tar.gz", "anki-20261003.tar.gz.sha256",
            "anki-20261004.tar.gz",
            "couchdb-20261001.tar.gz"])
        self.assertIn("anki-20261004.tar.gz has no .sha256", done.stdout)

    def pair(self, name: str, text: str = "an archive") -> Path:
        """A finished pair in dest: the archive and its checksum."""
        (self.dest / name).write_text(text)
        subprocess.run(f"sha256sum {name} > {name}.sha256", shell=True, cwd=self.dest, check=True)
        return self.dest / name

    def test_resolve_takes_the_archive_named_or_the_one_latest_points_at(self):
        archive = self.pair("config-T1.tar.gz")
        named = bash(f'pair_resolve "{self.dest}" "{archive}"; echo "is $PAIR_ARCHIVE"', self.dest)
        self.assertEqual((named.returncode, named.stdout), (0, f"is {archive}\n"), named.stderr)
        (self.dest / "LATEST").symlink_to(archive)
        latest = bash(f'pair_resolve "{self.dest}"; echo "is $PAIR_ARCHIVE"', self.dest)
        self.assertEqual((latest.returncode, latest.stdout), (0, f"is {archive}\n"), latest.stderr)

    def test_resolve_says_which_part_of_a_backup_is_missing(self):
        # Each script had these checks, and three of them reported a missing
        # archive as a missing checksum; none could say LATEST was missing,
        # because readlink -f succeeds when only the last component is.
        def refused(script: str) -> str:
            done = bash(script + '; echo "went on"', self.dest)
            self.assertNotEqual(done.returncode, 0, done.stdout)
            self.assertNotIn("went on", done.stdout)
            return done.stderr

        self.assertIn("LATEST is missing", refused(f'pair_resolve "{self.dest}"'))
        (self.dest / "LATEST").symlink_to(self.dest / "config-T0.tar.gz")
        self.assertIn("config-T0.tar.gz does not exist", refused(f'pair_resolve "{self.dest}"'))
        self.assertIn("config-T9.tar.gz does not exist", refused(f'pair_resolve "{self.dest}" "{self.dest}/config-T9.tar.gz"'))
        self.touch("config-T2.tar.gz")
        self.assertIn("has no .sha256 companion", refused(f'pair_resolve "{self.dest}" "{self.dest}/config-T2.tar.gz"'))
        archive = self.pair("config-T3.tar.gz")
        archive.write_text("another archive")
        self.assertIn("checksum mismatch", refused(f'pair_resolve "{self.dest}" "{archive}"'))

    def test_resolve_prints_nothing_of_its_own(self):
        # couchdb-backup.sh --instance-ini prints an ini file on stdout
        # after opening an archive.
        archive = self.pair("couchdb-T1.tar.gz")
        done = bash(f'pair_resolve "{self.dest}" "{archive}"', self.dest)
        self.assertEqual((done.returncode, done.stdout), (0, ""), done.stderr)

    def test_offhost_copies_when_a_repository_is_named_and_says_so_when_not(self):
        archive = self.pair("anki-T1.tar.gz")
        lib = self.dest / "offhost-stub.sh"
        lib.write_text('borg_offhost_copy() { echo "copy: $*"; }\n')
        unset = bash(f'unset BORG_REPO; BORG_OFFHOST_LIB="{lib}" pair_offhost anki "{archive}"', self.dest)
        self.assertEqual(unset.returncode, 0, unset.stderr)
        self.assertIn("BORG_REPO is unset", unset.stdout)
        self.assertNotIn("copy:", unset.stdout)
        done = bash(f'export BORG_REPO=ssh://box/./ BORG_OFFHOST_LIB="{lib}"; pair_offhost anki "{archive}"', self.dest)
        self.assertEqual((done.returncode, done.stdout), (0, f"copy: anki {archive} {archive}.sha256\n"), done.stderr)
        absent = bash(f'export BORG_REPO=ssh://box/./ BORG_OFFHOST_LIB="{self.dest}/absent.sh"; '
                      f'pair_offhost anki "{archive}"; echo "went on"', self.dest)
        self.assertNotEqual(absent.returncode, 0)
        self.assertIn("borg-offhost.sh is missing", absent.stderr)
        self.assertNotIn("went on", absent.stdout)

    def test_every_backup_script_sources_the_library(self):
        tools = LIB.parent
        for name in ("forgejo-backup.sh", "couchdb-backup.sh", "anki-sync-backup.sh", "vps-config-backup.sh",
                     "levcs-instance-backup.sh"):
            src = (tools / name).read_text()
            with self.subTest(script=name):
                self.assertIn("backup-pair.sh", src)
                for fn in ("pair_lock", "pair_finalize", "pair_publish", "pair_prune"):
                    self.assertIn(fn, src)
                # The destination's mode is the lock step's (S-8), and every
                # tarball is read before it is announced (S-6): by the
                # shared step, by Forgejo's own listing, or by the script's
                # whole verify, as the configuration's and LeVCS's are.
                self.assertNotIn('chmod 700 "$DEST"', src, "the lock step sets the destination's mode")
                self.assertRegex(
                    src[:src.rindex("pair_publish")],
                    r'\npair_readback "\$TMP_ARCHIVE"|tar tzf "\$TMP_ARCHIVE"|\nverify_archive "\$ARCHIVE"',
                    "the tarball is announced unread")
                self.assertNotIn('mv "$TMP_SUM"', src, "a copy of the finalize steps is back")
                # The archive a verify reads, and the off-host copy (audit
                # 2026-12-24, S-7). Forgejo's copy is its own: it knows
                # rsync too, and OFFHOST_DEST switches it.
                self.assertIn("pair_resolve", src)
                self.assertNotIn('readlink -f "$DEST/LATEST"', src, "a copy of the resolve steps is back")
                if name != "forgejo-backup.sh":
                    self.assertIn("pair_offhost", src)
                    self.assertNotIn("borg_offhost_copy", src, "a copy of the off-host steps is back")


if __name__ == "__main__":
    unittest.main()
