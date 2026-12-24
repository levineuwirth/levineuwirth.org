"""CouchDB recovery decisions without touching Docker or a real database."""

from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tests._helpers import interrupt_when, script_env, stub_bin

SCRIPT = Path(__file__).resolve().parents[1] / "tools/couchdb-update.sh"
# The stub is installed as `cp` in front of PATH, so when it passes a copy
# through it cannot find the real one by name: it would find itself. The real
# one is looked up here, before any stub is on PATH, and handed over in
# STUB_REAL_CP; a fixed /usr/bin/cp does not exist on every system (NixOS).
REAL_CP = shutil.which("cp")
STUB = r'''#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
root = Path(os.environ['STUB_ROOT'])
args = sys.argv[1:]
mode = os.environ['STUB_MODE']
tag = root / 'tag'
applied = root / 'applied'
name = Path(sys.argv[0]).name
if name == 'curl':
    if '--write-out' in args:
        print('503' if mode != 'unguarded' and (root / 'state/maintenance').exists() else '200')
        sys.exit(0)
    sys.stdin.read()
    path = args[-1].split(':5984')[-1]
    if mode == 'bad-count' and path == '/one':
        sys.exit(22)
    if mode == 'no-count' and path == '/one':
        print(json.dumps({'error': 'not_found', 'reason': 'Database does not exist.'}))
        sys.exit(0)
    if path == '/':
        print(json.dumps({'version': '3.5.2' if applied.exists() else '3.4.2', 'uuid': 'identity'}))
    elif path == '/_up':
        if mode == 'down':
            sys.exit(7)
        print('{"status":"ok"}')
    elif path.endswith('/cors/origins'):
        print(json.dumps('app://obsidian.md,capacitor://localhost,http://localhost'))
    elif path.endswith('/chttpd_auth/secret'):
        print(json.dumps('wrong' if mode in ('bad-secret', 'rollback-stop-error') and applied.exists() else 'cookie-secret'))
    else:
        print(json.dumps({'doc_count': 0 if mode == 'data-loss' and applied.exists() else 321}))
elif name == 'cp':
    if mode == 'copy-failure':
        sys.exit(1)
    os.execv(os.environ['STUB_REAL_CP'], ['cp', *args])
elif args[0] == 'inspect' and 'RestartCount' in args[2]:
    # The container's state; in crashloop mode the candidate restarts on
    # every look, while the previous image (after a rollback) is steady.
    if mode == 'crashloop' and applied.exists():
        n = root / 'restarts'
        count = int(n.read_text()) + 1 if n.exists() else 1
        n.write_text(str(count))
        print(f'running false {count} 2026-10-04T05:00:{count:02d}Z')
    else:
        print('running false 0 2026-10-04T05:00:00Z')
elif args[0] == 'inspect':
    print('sha256:new' if applied.exists() else 'sha256:old')
elif args[:2] == ['image', 'inspect']:
    if '.Id' in args[3]:
        print(tag.read_text())
    else:
        print('COUCHDB_VERSION=3.4.2' if args[-1] == 'sha256:old' else 'COUCHDB_VERSION=3.5.2.1')
elif args[0] == 'tag':
    if args[2].endswith('-rollback:previous'):
        (root / 'rollback').write_text(args[1])
    else:
        # STUB_PRUNED: another updater's `docker image prune -f` has run
        # meanwhile, and an image that no tag names is gone.
        if (os.environ.get('STUB_PRUNED') and args[1] == 'sha256:old' and tag.read_text() != 'sha256:old'
                and not (root / 'rollback').exists()):
            sys.stderr.write('Error response from daemon: No such image: sha256:old\n')
            sys.exit(1)
        tag.write_text(args[1])
elif args[:2] == ['compose', 'stop']:
    if mode == 'rollback-stop-error' and applied.exists():
        sys.exit(1)
    (root / 'stopped').touch()
elif args[:2] == ['compose', 'start']:
    (root / 'stopped').unlink(missing_ok=True)
elif args[:2] == ['compose', 'up']:
    if tag.read_text() == 'sha256:old':
        applied.unlink(missing_ok=True)
    else:
        applied.touch()
        if mode == 'interrupt':
            time.sleep(60)
'''


class CouchDBUpdateRecovery(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(REAL_CP, 'no cp on PATH for the stub to pass copies to')
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        bin_dir = stub_bin(self.root / 'bin', ('docker', 'curl', 'cp'), STUB)
        (self.root / 'docker-compose.yml').write_text('image: couchdb:3\n')
        (self.root / 'server.env').write_text('COUCHDB_USER=admin\nCOUCHDB_PASSWORD=test-secret\n')
        (self.root / 'instance.ini').write_text('[couchdb]\nuuid = identity\n\n[chttpd_auth]\nsecret = cookie-secret\n')
        (self.root / 'local.ini').write_text('[cors]\norigins = app://obsidian.md,capacitor://localhost,http://localhost\n')
        (self.root / 'couchdb-data').mkdir()
        (self.root / 'couchdb-data/data').write_text('original documents')
        (self.root / 'tag').write_text('sha256:new')
        self.state = self.root / 'state'
        self.env = script_env(bin_dir, STUB_ROOT=str(self.root), STUB_REAL_CP=REAL_CP,
                        DIR=str(self.root), STATE=str(self.state),
                        BACKUP='true', DBS='one two', WAIT='1', PULL='0',
                        STABLE='2', CHECK_EVERY='1')

    def run_update(self, mode='success'):
        return subprocess.run(['bash', str(SCRIPT)], env=dict(self.env, STUB_MODE=mode),
                              capture_output=True, text=True, timeout=15)

    def test_interruption_leaves_recovery_details_and_blocks_retry(self):
        self.assertTrue(interrupt_when(['bash', str(SCRIPT)], dict(self.env, STUB_MODE='interrupt'),
                                       self.root / 'applied'))
        self.assertTrue((self.state / 'needs-operator').exists())
        self.assertIn('sha256:old', (self.state / 'needs-operator').read_text())
        self.assertTrue((self.state / 'maintenance').exists())
        self.assertNotEqual(self.run_update().returncode, 0)

    def assert_count_refused(self, mode):
        # Refused before anything stops, and without a Python traceback in
        # the journal.
        result = self.run_update(mode)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('could not count documents; not updating', result.stdout)
        self.assertNotIn('Traceback', result.stdout + result.stderr)
        self.assertFalse((self.root / 'stopped').exists(), result.stdout + result.stderr)
        self.assertFalse((self.state / 'maintenance').exists())

    def test_count_failure_refuses_before_stopping(self):
        self.assert_count_refused('bad-count')

    def test_an_answer_without_a_count_is_refused(self):
        self.assert_count_refused('no-count')

    def test_verified_success_clears_markers(self):
        result = self.run_update()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse((self.state / 'needs-operator').exists())
        self.assertFalse((self.state / 'hold').exists())
        self.assertFalse((self.state / 'maintenance').exists())

    def test_missing_proxy_guard_refuses_before_stopping(self):
        result = self.run_update('unguarded')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('sync proxy did not return maintenance 503', result.stdout)
        self.assertFalse((self.root / 'stopped').exists())
        self.assertFalse((self.state / 'maintenance').exists())

    def test_failed_cold_copy_resumes_verified_old_server(self):
        result = self.run_update('copy-failure')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('could not copy the data directory; not updating', result.stdout)
        self.assertFalse((self.root / 'stopped').exists())
        self.assertFalse((self.state / 'maintenance').exists())
        self.assertFalse((self.state / 'needs-operator').exists())

    def test_failed_candidate_stop_never_moves_live_data(self):
        result = self.run_update('rollback-stop-error')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('could not stop candidate; operator needed', result.stdout)
        self.assertTrue((self.state / 'needs-operator').exists())
        self.assertTrue((self.state / 'maintenance').exists())
        self.assertFalse(list(self.root.glob('couchdb-data.failed-*')))

    def test_data_loss_rolls_back_and_holds_image(self):
        self.check_rollback('data-loss')

    def test_changed_auth_secret_rolls_back_and_holds_image(self):
        self.check_rollback('bad-secret')

    def test_a_rollback_survives_another_updater_s_prune(self):
        """Its previous image had no tag once the candidate was up, and the
        Forgejo updater's prune, run meanwhile, removed it (audit
        2026-12-24, S-1). It is kept under a tag of its own."""
        self.env['STUB_PRUNED'] = '1'
        self.check_rollback('bad-secret')
        self.assertEqual((self.root / 'rollback').read_text(), 'sha256:old')

    def check_rollback(self, mode):
        result = self.run_update(mode)
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.state / 'hold').read_text().strip(), 'sha256:new')
        self.assertEqual((self.root / 'tag').read_text(), 'sha256:old')
        self.assertEqual((self.root / 'couchdb-data/data').read_text(), 'original documents')
        self.assertFalse((self.state / 'needs-operator').exists())
        self.assertFalse((self.state / 'maintenance').exists())

    def test_empty_identity_refuses_before_stopping(self):
        (self.root / 'instance.ini').write_text('; incomplete file\n')
        result = self.run_update()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('instance.ini or local.ini is incomplete; refusing', result.stdout)
        self.assertFalse((self.root / 'stopped').exists())

    def test_a_release_that_answers_then_crash_loops_is_rolled_back(self):
        result = self.run_update('crashloop')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('restarted or stopped', result.stdout)
        self.assertIn('rolled back', result.stdout)
        self.assertEqual((self.root / 'tag').read_text(), 'sha256:old')
        self.assertEqual((self.state / 'hold').read_text().strip(), 'sha256:new')
        self.assertFalse((self.state / 'needs-operator').exists(), result.stdout + result.stderr)
        self.assertEqual((self.root / 'couchdb-data/data').read_text(), 'original documents')

    def test_nothing_to_apply_fails_when_couchdb_is_not_answering(self):
        (self.root / 'tag').write_text('sha256:old')
        result = self.run_update('down')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('not answering', result.stdout)

    def test_nothing_to_apply_passes_when_couchdb_is_healthy(self):
        (self.root / 'tag').write_text('sha256:old')
        result = self.run_update('success')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('unchanged', result.stdout)


class UpdaterCopiesAgree(unittest.TestCase):
    """The updaters stand alone on the VPS, so container_state is copied
    rather than shared; the copies must not drift."""

    def test_container_state_is_the_same_in_both_updaters(self):
        import re
        def body(path):
            src = path.read_text()
            return re.search(r"^container_state\(\) \{\n(.*?)^\}", src, re.M | re.S).group(1)
        self.assertEqual(body(SCRIPT), body(SCRIPT.with_name('forgejo-update.sh')))


if __name__ == "__main__":
    unittest.main()
