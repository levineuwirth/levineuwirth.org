"""tools/anki-sync-backup.sh stops the sync server for the snapshot, whatever it was doing.

The job copies media.db and the media files as they are, on the stated
ground that the server is down. It stopped the server only if `systemctl
is-active --quiet` succeeded, which is false for a server waiting out its
RestartSec ("activating"): that one came up during the copies (audit
2026-12-24, S-3). levcs-instance-backup.sh already stopped anything not
inactive or failed.

Run against a scratch SYNC_BASE with a stub systemctl that keeps the
server's state in a file. No user has a collection, so the job ends at
"nothing to back up", after the stop and with the restart every exit path
owes: the snapshot itself needs the server's own venv and is not run here.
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
  start) echo active > "$STATE" ;;
  *) exit 1 ;;
esac
'''


class AnkiSyncBackup(unittest.TestCase):
    def run_job(self, state):
        tmp = Path(tempfile.mkdtemp(prefix='anki-backup-'))
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / 'sync/reader').mkdir(parents=True)      # a user who has not synced yet
        (tmp / 'scratch').mkdir()
        stub_bin(tmp / 'bin', ['systemctl'], SYSTEMCTL)
        (tmp / 'state').write_text(state + '\n')
        env = script_env(tmp / 'bin', SYNC_BASE=str(tmp / 'sync'), DEST=str(tmp / 'dest'),
                         TMPDIR=str(tmp / 'scratch'), STATE=str(tmp / 'state'), CALLS=str(tmp / 'calls'),
                         BACKUP_PAIR_LIB=str(TOOLS / 'backup-pair.sh'))
        done = subprocess.run(['bash', str(SCRIPT)], env=env, text=True, capture_output=True, timeout=60)
        calls = (tmp / 'calls').read_text().splitlines() if (tmp / 'calls').exists() else []
        return done, [c for c in calls if not c.startswith('is-active')], (tmp / 'state').read_text().strip()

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
