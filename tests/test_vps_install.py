"""tools/vps-install: its manifest covers what the VPS runs, and its remote
half installs, backs up and puts back as it says, run here against a
scratch root with nginx, systemctl and resolvectl stubbed (audit
2026-12-08, W03 and Y06)."""

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests._helpers import SITE_ROOT, script_env, stub_bin

MANIFEST = SITE_ROOT / "tools" / "vps-files.txt"
REMOTE = SITE_ROOT / "tools" / "vps-install.remote.sh"
# Units that run on the laptop, not the VPS.
LAPTOP_UNITS = {"archive-check.service", "archive-check.timer"}


def entries():
    return [line.split() for line in MANIFEST.read_text().splitlines() if line and not line.startswith("#")]


class Manifest(unittest.TestCase):
    def test_every_listed_file_exists_once(self):
        sources = [src for src, _, _ in entries()]
        dests = [dest for _, dest, _ in entries()]
        for src in sources:
            self.assertTrue((SITE_ROOT / src).is_file(), src)
        self.assertEqual(len(dests), len(set(dests)))

    def test_every_vps_unit_and_the_tools_they_run_are_listed(self):
        listed = {src for src, _, _ in entries()}
        units = {p.name for p in (SITE_ROOT / "systemd").iterdir() if p.suffix in (".service", ".timer")}
        self.assertEqual({u for u in units - LAPTOP_UNITS if f"systemd/{u}" not in listed}, set())
        self.assertFalse(any(f"systemd/{u}" in listed for u in LAPTOP_UNITS))
        named = set()
        for unit in units - LAPTOP_UNITS:
            named |= set(re.findall(r"/usr/local/(?:bin|lib)/([\w.-]+)", (SITE_ROOT / "systemd" / unit).read_text()))
        self.assertEqual({n for n in named if f"tools/{n}" not in listed}, set())


class Remote(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "vps"
        self.calls = Path(tmp.name) / "calls"
        self.bin = stub_bin(Path(tmp.name) / "bin", ["nginx", "systemctl", "resolvectl"],
                            '#!/bin/sh\necho "$(basename "$0") $*" >> "$CALLS"\n'
                            'case "$(basename "$0") $1" in\n'
                            '  "nginx -t") [ -z "$NGINX_FAILS" ] ;;\n'
                            '  "resolvectl query") [ -z "$RESOLVE_FAILS" ] ;;\n'
                            '  "resolvectl status") echo "Protocols: -LLMNR -mDNS" ;;\n'
                            'esac\n')
        self.ts = "20261209T120000Z"
        self.base = self.root / "root/vps-install" / self.ts
        # The VPS as the audit found it.
        self.put("etc/nginx/sites-available/levineuwirth.org", "april\n")
        self.put("etc/nginx/sites-enabled/levineuwirth.org", "live, by hand\n")
        self.put("etc/nginx/snippets/static-assets.conf", "old\n")
        self.put("etc/nginx/snippets/static-assets.conf~", "older\n")
        self.put("etc/nginx/phase1-backup-2026-10-02-x/nginx.conf", "october\n")
        self.put("etc/default/vps-config-backup",
                 "#DEST=/x\nBORG_REPO=ssh://box/./repo\nBORG_PASSCOMMAND=cat /k\nBORG_RSH=ssh -i /k\nKEEP=3\n")
        self.list = []

    def put(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def ship(self, kind, path, text, mode="0644"):
        self.put(f"root/vps-install/{self.ts}/files{path}", text)
        self.list.append(f"{kind} {path} {mode}")

    def run_remote(self, **env):
        (self.base / "list").write_text("\n".join(self.list) + "\n")
        return subprocess.run(["bash", "-s", "--", self.ts], input=REMOTE.read_text(), capture_output=True, text=True,
                              env=script_env(self.bin, VPS_ROOT=str(self.root), CALLS=str(self.calls), **env))

    def calls_made(self):
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def test_install_link_retire_reload_and_enable(self):
        self.ship("CHANGED", "/etc/nginx/sites-available/levineuwirth.org", "repo\n")
        self.ship("CHANGED", "/etc/nginx/snippets/static-assets.conf", "new\n")
        self.ship("NEW", "/usr/local/bin/tool.sh", "#!/bin/sh\n", "0755")
        self.ship("NEW", "/etc/systemd/system/anubis-observations-backup.timer", "[Timer]\n")
        done = self.run_remote()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        enabled = self.root / "etc/nginx/sites-enabled/levineuwirth.org"
        self.assertTrue(enabled.is_symlink())
        self.assertEqual(os.readlink(enabled), "/etc/nginx/sites-available/levineuwirth.org")
        self.assertEqual((self.root / "etc/nginx/sites-available/levineuwirth.org").read_text(), "repo\n")
        self.assertEqual((self.base / "backup/etc/nginx/sites-enabled/levineuwirth.org").read_text(), "live, by hand\n")
        self.assertEqual((self.base / "backup/etc/nginx/sites-available/levineuwirth.org").read_text(), "april\n")
        self.assertFalse((self.root / "etc/nginx/snippets/static-assets.conf~").exists())
        self.assertTrue((self.base / "retired/etc/nginx/phase1-backup-2026-10-02-x/nginx.conf").exists())
        self.assertEqual(oct((self.root / "usr/local/bin/tool.sh").stat().st_mode & 0o777), "0o755")
        env = self.root / "etc/default/anubis-observations-backup"
        self.assertEqual(oct(env.stat().st_mode & 0o777), "0o600")
        self.assertEqual([l for l in env.read_text().splitlines() if not l.startswith("#")],
                         ["BORG_REPO=ssh://box/./repo", "BORG_PASSCOMMAND=cat /k", "BORG_RSH=ssh -i /k"])
        calls = self.calls_made()
        self.assertIn("nginx -t", calls)
        self.assertIn("systemctl reload nginx", calls)
        self.assertIn("systemctl daemon-reload", calls)
        self.assertIn("systemctl enable --now anubis-observations-backup.timer", calls)

    def test_root_s_leftovers_are_retired_and_its_directories_closed(self):
        # Y11.
        self.put("root/.ssh/authorized_keys", "key\n")
        self.put("root/.ssh/authorized_keys~", "old\n")
        self.put("root/.ssh/authorized_keys.bak-20261203-pq", "older\n")
        self.put("usr/local/bin/forgejo-backup.sh.bak-20260915", "#!/bin/sh\n")
        self.put("usr/local/bin/forgejo-backup.sh", "#!/bin/sh\n")
        self.put("etc/systemd/system/anubis-reversal.timer", "[Timer]\n")
        (self.root / "root").chmod(0o755)
        (self.root / "root/.ssh").chmod(0o755)
        self.base.mkdir(parents=True, exist_ok=True)   # nothing shipped this time
        done = self.run_remote()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(sorted(p.name for p in (self.root / "root/.ssh").iterdir()), ["authorized_keys"])
        self.assertEqual((self.base / "retired/root/.ssh/authorized_keys.bak-20261203-pq").read_text(), "older\n")
        self.assertTrue((self.base / "retired/root/.ssh/authorized_keys~").exists())
        self.assertTrue((self.root / "usr/local/bin/forgejo-backup.sh").exists())
        self.assertFalse((self.root / "usr/local/bin/forgejo-backup.sh.bak-20260915").exists())
        self.assertFalse((self.root / "etc/systemd/system/anubis-reversal.timer").exists())
        self.assertTrue((self.base / "retired/etc/systemd/system/anubis-reversal.timer").exists())
        for d in ("root", "root/.ssh"):
            self.assertEqual(oct((self.root / d).stat().st_mode & 0o777), "0o700", d)
        calls = self.calls_made()
        self.assertIn("systemctl disable --now anubis-reversal.timer", calls)
        self.assertIn("systemctl daemon-reload", calls)

    def test_a_failed_nginx_test_puts_everything_back(self):
        self.ship("CHANGED", "/etc/nginx/snippets/static-assets.conf", "broken\n")
        self.ship("NEW", "/etc/nginx/snippets/new.conf", "new\n")
        done = self.run_remote(NGINX_FAILS="1")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("as it was", done.stderr)
        self.assertEqual((self.root / "etc/nginx/snippets/static-assets.conf").read_text(), "old\n")
        self.assertFalse((self.root / "etc/nginx/snippets/new.conf").exists())
        enabled = self.root / "etc/nginx/sites-enabled/levineuwirth.org"
        self.assertFalse(enabled.is_symlink())
        self.assertEqual(enabled.read_text(), "live, by hand\n")
        self.assertEqual((self.root / "etc/nginx/snippets/static-assets.conf~").read_text(), "older\n")
        self.assertTrue((self.root / "etc/nginx/phase1-backup-2026-10-02-x/nginx.conf").exists())
        self.assertNotIn("systemctl reload nginx", self.calls_made())

    def test_resolved_is_put_back_if_names_stop_resolving(self):
        self.ship("NEW", "/etc/systemd/resolved.conf.d/10-no-llmnr.conf", "[Resolve]\nLLMNR=no\n")
        done = self.run_remote(RESOLVE_FAILS="1")
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse((self.root / "etc/systemd/resolved.conf.d/10-no-llmnr.conf").exists())
        self.assertEqual(self.calls_made().count("systemctl restart systemd-resolved"), 2)

    def test_resolved_with_llmnr_off(self):
        self.ship("NEW", "/etc/systemd/resolved.conf.d/10-no-llmnr.conf", "[Resolve]\nLLMNR=no\n")
        done = self.run_remote()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("-LLMNR -mDNS", done.stdout)
        self.assertTrue((self.root / "etc/systemd/resolved.conf.d/10-no-llmnr.conf").exists())


if __name__ == "__main__":
    unittest.main()
