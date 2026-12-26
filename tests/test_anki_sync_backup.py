"""tools/anki-sync-backup.sh stops the sync server for the snapshot, whatever it was doing.

The job copies media.db and the media files as they are, on the stated
ground that the server is down. It stopped the server only if `systemctl
is-active --quiet` succeeded, which is false for a server waiting out its
RestartSec ("activating"): that one came up during the copies (audit
2026-12-24, S-3). levcs-instance-backup.sh already stopped anything not
inactive or failed.

Run against a scratch SYNC_BASE with a stub systemctl that keeps the
server's state in a file. With no collection the job ends at "nothing to
back up", after the stop and with the restart every exit path owes.

With a collection the whole job runs, over stubs for sqlite3 and the
server's Python (the snapshot's own soundness is theirs to say and is not
tested here): the tarball is read back before it counts as a backup, as
Forgejo's is, and the server is started before that read so the stop is
no longer for it (audit 2026-12-24, S-6).
"""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tests._helpers import script_env, stub_bin

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
SCRIPT = TOOLS / 'anki-sync-backup.sh'
SERVICE = 'anki-sync.service'

SYSTEMCTL = '''#!/bin/sh
echo "$*" >> "$CALLS"
case "$1" in
  is-active) [ "$2" = --quiet ] || cat "$STATE"; [ "$(cat "$STATE")" = active ] ;;
  stop) echo inactive > "$STATE" ;;
  start) [ -z "${START_FAILS:-}" ] || exit 1; echo active > "$STATE" ;;
  *) exit 1 ;;
esac
'''
# `.backup 'path'` copies the database; anything else is a count.
SQLITE3 = '''#!/bin/sh
case "$2" in
  .backup*) dest=${2#.backup \\'}; cp "$1" "${dest%\\'}" ;;
  *) echo 3 ;;
esac
'''
ANKI_PY = '#!/bin/sh\ncat > /dev/null\necho ok\n'
# The real tar, but its read-back is recorded among systemctl's calls, and
# fails when the test says the archive is cut short.
TAR = '''#!/bin/sh
case "$1" in
  tzf) echo "read back" >> "$CALLS"; [ -z "${READBACK_FAILS:-}" ] || exit 2 ;;
esac
exec "$REAL_TAR" "$@"
'''


class AnkiSyncBackup(unittest.TestCase):
    def run_job(self, state, collection=False, **more):
        tmp = self.tmp = Path(tempfile.mkdtemp(prefix='anki-backup-'))
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / 'sync/reader').mkdir(parents=True)      # a user who has not synced yet
        if collection:
            (tmp / 'sync/reader/collection.anki2').write_text('a collection')
            (tmp / 'sync/reader/media').mkdir()
            (tmp / 'sync/reader/media/card.jpg').write_text('a picture')
        (tmp / 'scratch').mkdir()
        stub_bin(tmp / 'bin', ['systemctl'], SYSTEMCTL)
        stub_bin(tmp / 'bin', ['sqlite3'], SQLITE3)
        stub_bin(tmp / 'bin', ['anki-python'], ANKI_PY)
        stub_bin(tmp / 'bin', ['tar'], TAR)
        (tmp / 'state').write_text(state + '\n')
        env = script_env(tmp / 'bin', SYNC_BASE=str(tmp / 'sync'), DEST=str(tmp / 'dest'),
                         TMPDIR=str(tmp / 'scratch'), STATE=str(tmp / 'state'), CALLS=str(tmp / 'calls'),
                         BACKUP_PAIR_LIB=str(TOOLS / 'backup-pair.sh'), ANKI_PY=str(tmp / 'bin/anki-python'),
                         REAL_TAR=shutil.which('tar'), **more)
        env.pop('BORG_REPO', None)
        done = subprocess.run(['bash', str(SCRIPT)], env=env, text=True, capture_output=True, timeout=60)
        calls = (tmp / 'calls').read_text().splitlines() if (tmp / 'calls').exists() else []
        return done, [c for c in calls if not c.startswith('is-active')], (tmp / 'state').read_text().strip()

    def archives(self):
        return sorted(p.name for p in (self.tmp / 'dest').glob('*') if not p.name.startswith('.'))

    def test_the_tarball_is_read_back_with_the_server_already_up(self):
        done, calls, after = self.run_job('active', collection=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(calls, [f'stop {SERVICE}', f'start {SERVICE}', 'read back'])
        self.assertEqual(after, 'active')
        names = self.archives()
        self.assertEqual(len(names), 4, names)   # the pair, LATEST, last-success
        archive = next(n for n in names if n.endswith('.tar.gz'))
        listing = subprocess.run(['tar', 'tzf', str(self.tmp / 'dest' / archive)], text=True, capture_output=True)
        self.assertIn('./reader/collection.anki2', listing.stdout)
        self.assertIn('./reader/media/card.jpg', listing.stdout)

    def test_a_tarball_that_does_not_read_back_is_no_backup(self):
        done, calls, after = self.run_job('active', collection=True, READBACK_FAILS='1')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('does not read back', done.stderr)
        self.assertEqual(calls, [f'stop {SERVICE}', f'start {SERVICE}', 'read back'])
        self.assertEqual(after, 'active')
        # Nothing published, and no partial left for the next run to trip on.
        self.assertEqual([p.name for p in (self.tmp / 'dest').iterdir() if p.name != '.backup.lock'], [])

    def test_a_server_that_does_not_start_fails_the_job_with_its_backup_written(self):
        # The start is tried again as the job exits; the backup stands.
        done, calls, _ = self.run_job('active', collection=True, START_FAILS='1')
        self.assertNotEqual(done.returncode, 0)
        self.assertIn('did NOT start again', done.stderr)
        self.assertEqual(calls, [f'stop {SERVICE}', f'start {SERVICE}', 'read back', f'start {SERVICE}'])
        self.assertEqual(len(self.archives()), 4)

    def test_a_running_or_restarting_server_is_stopped_and_started_again(self):
        for state in ('active', 'activating', 'deactivating', 'reloading'):
            with self.subTest(state=state):
                done, calls, after = self.run_job(state)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(calls, [f'stop {SERVICE}', f'start {SERVICE}'])
                self.assertEqual(after, 'active')

    def test_a_stopped_or_failed_server_is_left_as_it_was(self):
        for state in ('inactive', 'failed'):
            with self.subTest(state=state):
                done, calls, after = self.run_job(state)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(calls, [])
                self.assertEqual(after, state)
                self.assertIn(f'anki-sync is {state}', done.stdout + done.stderr)


if __name__ == '__main__':
    unittest.main()
