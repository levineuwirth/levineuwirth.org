# VPS units

What runs on the VPS, when, and what it touches; the units and scripts here
are the source of truth, installed by hand (each unit's header has its
`scp` lines). `archive-check.*` is the exception: a user unit on the
laptop, linked from this checkout.

All times UTC. `+n` is the timer's `RandomizedDelaySec`.

| Unit | When | Touches |
|---|---|---|
| `anki-sync.service` | always | the Anki sync server, 127.0.0.1:8080 (nginx `anki.`) |
| `levcs-instance.service` | always | the LeVCS instance, 127.0.0.1:7117, reached only through an SSH tunnel; unit and binaries from LeVCS's `deploy/` |
| `couchdb-backup` | daily 03:15 +10m | CouchDB dump → `/root/couchdb-backups`, borg `couchdb-*` |
| `forgejo-backup` | daily 03:30 +20m | Forgejo snapshot + tarball → `/root/forgejo-backups`, borg `forgejo-*` |
| `anki-sync-backup` | daily 03:45 +10m | stops the server, snapshots, restarts → `/root/anki-sync-backups`, borg `anki-*` |
| `vps-config-backup` | daily 04:00 +10m | `/etc` (not `/etc/borg`), the compose directories without their data, `/usr/local`, update state, an inventory of packages, Docker networks and units → `/root/vps-config-backups`, borg `config-*` |
| `anubis-observations-backup` | daily 04:20 +10m | `/root/anubis-observations` whole, holding the collector's lock → borg `anubis-observations-*` only (no local copy), new evidence read back and checked against the store's hashes; kept 30 days, then monthly forever |
| `levcs-instance-backup` | daily 04:15 +10m | stops the LeVCS instance, archives `/var/lib/levcs` with LeVCS's `levcs-backup`, restarts it, restores the archive into a scratch root with `levcs-restore` → `/root/levcs-backups`, borg `levcs-*` |
| `anki-sync-upgrade` | daily 04:30 +15m | the server's venv (PyPI `anki`); restarts the server |
| `forgejo-backup-verify` | Sun 04:30 +20m | restores the newest local Forgejo archive into a scratch container |
| `couchdb-backup-verify` | Sun 04:45 +10m | restores the newest local CouchDB archive into a scratch container on 127.0.0.1:15984 |
| `levcs-instance-backup-verify` | Sun 05:00 +10m | restores the newest local LeVCS archive into a scratch root with `levcs-restore`, every repository verified |
| `forgejo-update` | daily 05:00 +15m | pulls `forgejo:15`; backs up, recreates, checks (state in `/var/lib/forgejo-update/`) |
| `couchdb-update` | daily 05:30 +15m | pulls `couchdb:3`; backs up, copies `couchdb-data` cold, recreates, checks; puts data and image back on failure (state in `/var/lib/couchdb-update/`) |
| `anubis-update` | daily 06:00 +15m | resolves the latest stable 1.x image to a digest; backs up, saves cold challenge state, replaces, checks stability and rolls back on failure (`anubis/README.md`); waits for `forgejo-update`, whose lock it shares |
| `anubis-observe` | every 5 min | private counters/configuration/events; hourly access-log preservation and rolling 72-hour reports in `/root/anubis-observations/live/`; no service restart |
| `forgejo-reconcile` | 15 min after each completed run +30s | explicitly mapped GitHub/Forgejo branches; private config/keys in `/etc/forgejo-reconcile`, agreement state in `/var/lib/forgejo-reconcile`, disposable bare caches in `/var/cache/forgejo-reconcile`; see [reconciliation](../forgejo/RECONCILE.md) |
| `vps-offsite-verify` | 1st 05:00 +1h | `borg check`, then restores the newest archive of every set from the storage box (the observations set, which is no tarball, is read back whole against the store's own records) |
| `vps-input-firewall` | at boot | the host's input filter, `firewall/vps-input.nft` (table `inet vps_input`, only `enp1s0`: ssh, http, https, 2222, WireGuard, DHCP replies, ICMP); not `nftables.service`, whose `flush ruleset` would take Docker's tables; enabled by `tools/vps-install firewall` |

Containers: `forgejo` (127.0.0.1:3000, and :2222 for git over ssh) and
`couchdb` (127.0.0.1:5984), both behind nginx. The forge's HTTPS traffic first
passes through `anubis` (127.0.0.1:8923); its private health/metrics listener
is 127.0.0.1:9091.

The six backups and the monthly verify share one borg repository on the
storage box; every borg call waits for its lock (`BORG_LOCK_WAIT`, default
30 min) rather than failing the job that comes second. `anki-sync-backup`
and `anki-sync-upgrade` share `/run/lock/anki-sync.lock`.

Health: `tools/vps-status` (run from the laptop). A backup set is fresh when
its `offhost` age is under a day: `local` is stamped before the upload,
`offhost` only after the upload has been read back.

## Rebuilding the host

A new VPS needs the repo, the borg repository and the password manager (the
borg passphrase and the storage-box key, neither of which is in any backup).
The newest `config-*` archive holds the rest of the host: restore `/etc/nginx`,
`/etc/letsencrypt`, `/etc/default/*`, `/etc/anki-sync`, the compose
directories and `/usr/local` from it, reinstall the packages in
`inventory/packages.txt`, recreate `proxy-net` before Forgejo's first start
with the command in `forgejo/docker-compose.yml` (check the subnet against
`inventory/docker-networks.json`), then restore each service's data from its
own set (`couchdb/RESTORE.md`, `forgejo/UPGRADE.md`, and for LeVCS
`levcs-restore`, as LeVCS's `deploy/README.md` says).

The config set also holds `/root/anubis-server` including its signing key,
but excludes the temporary `state/` database. Recreate `state/` as UID/GID
1000, mode 0700, and start Anubis before enabling the forge's nginx vhost;
see `anubis/README.md`. Restoring without its temporary challenge database
can make visitors solve the challenge again.

For branch reconciliation, restore `/etc/forgejo-reconcile` and
`/var/lib/forgejo-reconcile` together, recreate the `forge-sync` system user,
and restore their ownership before starting the timer. The agreement state
protects against undoing intentional history rewrites; do not discard it to
make a held job pass. Bare caches can be fetched again. These paths are in
the encrypted `config-*` backup; deploy keys are deliberately repository scoped.

## Installing

`tools/vps-install` (from the laptop) lists every unit, script and library
here that differs on the VPS; `tools/vps-install apply` installs them,
keeping what it replaces under `/root/vps-install/<TS>/backup/`, reloads
systemd and enables any timer new to the VPS. The sections below are the
first installs of each, by hand; their steps still describe what each
needs, and an `/etc/default` file is still made by hand (apply makes only
`anubis-observations-backup`'s, from `vps-config-backup`'s borg settings).

## Installing the LeVCS instance backup (2026-10-31)

The LeVCS instance had no scheduled backup: its one archive was taken by
hand when it was accepted, on 2026-10-10. `levcs-instance-backup` stops it,
archives `/var/lib/levcs` with LeVCS's own `levcs-backup`, starts it again,
and counts the archive only once LeVCS's `levcs-restore` has restored it
into a scratch root, every repository verified. It needs `levcs`,
`levcs-backup` and `levcs-restore` in `/usr/local/bin`, where LeVCS's guide
installs them. Its borg settings are copied from the Anki job's file, so
they are the other sets' exactly:

```bash
scp tools/levcs-instance-backup.sh tools/vps-offsite-verify.sh root@vps:/usr/local/bin/
scp tools/backup-pair.sh tools/borg-offhost.sh root@vps:/usr/local/lib/
scp systemd/levcs-instance-backup{,-verify}.{service,timer} systemd/vps-offsite-verify.service root@vps:/etc/systemd/system/
ssh root@vps 'umask 077; grep -E "^BORG_(REPO|PASSCOMMAND|RSH)=" /etc/default/anki-sync-backup > /etc/default/levcs-instance-backup'
ssh root@vps 'chmod 755 /usr/local/bin/levcs-instance-backup.sh && chmod 644 /usr/local/lib/backup-pair.sh /usr/local/lib/borg-offhost.sh && systemctl daemon-reload'
ssh root@vps 'systemctl start levcs-instance-backup.service && levcs-instance-backup.sh --verify && ls -l /root/levcs-backups/'
ssh root@vps 'systemctl enable --now levcs-instance-backup.timer levcs-instance-backup-verify.timer'
```

The instance is down for the seconds the archive takes; the job's log has
the stop and the start. `tools/vps-status` now lists the two jobs, the
`levcs` set's stamps and the instance, and the monthly verify restores the
`levcs` set from the storage box, so it fails from the first run after this
install if no `levcs-*` archive has reached the box.

## Installing the configuration backup (audit Y13)

```bash
scp tools/vps-config-backup.sh tools/vps-offsite-verify.sh root@vps:/usr/local/bin/
scp systemd/vps-config-backup.{service,timer} systemd/vps-offsite-verify.service root@vps:/etc/systemd/system/
scp systemd/vps-config-backup.env.example root@vps:/etc/default/vps-config-backup
ssh root@vps 'chmod 600 /etc/default/vps-config-backup && chmod 755 /usr/local/bin/vps-config-backup.sh && systemctl daemon-reload'
ssh root@vps 'systemctl start vps-config-backup.service && vps-config-backup.sh --verify && ls -l /root/vps-config-backups/'
ssh root@vps 'systemctl enable --now vps-config-backup.timer'
ssh root@vps "docker network inspect proxy-net -f '{{json .IPAM.Config}}'"   # 172.18.0.0/16 via 172.18.0.1, as the compose file says
```

`tools/vps-status` (run from the laptop) now lists the job and the `config`
set's stamps, and the monthly verify restores the set.

## Installing the 2026-10-05 forgejo-backup change

`forgejo-backup.sh` copies off-host with borg only: its rsync and rclone
paths, never configured here, are gone, and an `OFFHOST_TOOL` naming either
is refused. `/etc/default/forgejo-backup` already sets `OFFHOST_TOOL=borg`
(checked 2026-10-05), so nothing there changes; an `OFFHOST_VERIFY` or
`RSYNC_RSH` line in it, if any, is now unused.

```bash
scp tools/forgejo-backup.sh root@vps:/usr/local/bin/
ssh root@vps 'chmod 755 /usr/local/bin/forgejo-backup.sh && bash -n /usr/local/bin/forgejo-backup.sh'
```

The next nightly run is the check: its log ends with borg's readback and
`last-offhost-success` is stamped, as before. To check at once,
`systemctl start forgejo-backup.service` and read its journal.

## Installing the 2026-10-04 cleanup changes

The four backup scripts now source `tools/backup-pair.sh` for the
archive-and-checksum steps and retention they each used to copy; only
forgejo-backup's copy swept the temporaries a killed run leaves, so the
others could keep a multi-gigabyte `.partial` forever. `couchdb-update.sh`
gains forgejo-update's stability window and a health check on runs with
nothing to apply, and `forgejo-update.sh` takes a lock as the other
updaters do. Install the library before the scripts, in one go, so no
nightly run finds one without the other:

```bash
scp tools/backup-pair.sh root@vps:/usr/local/lib/
scp tools/{forgejo-backup,couchdb-backup,anki-sync-backup,vps-config-backup,couchdb-update,forgejo-update}.sh root@vps:/usr/local/bin/
ssh root@vps 'chmod 644 /usr/local/lib/backup-pair.sh && chmod 755 /usr/local/bin/*.sh && bash -n /usr/local/lib/backup-pair.sh'
```

Then run one backup by hand and verify it, e.g.
`systemctl start vps-config-backup.service && vps-config-backup.sh --verify`;
its log ends with the retention lines from `pair_prune`. The updaters need
no hand run; their next timer runs use the new checks.

## Installing the 2026-10-02 changes (audit phase 4)

Everything below is committed and was rehearsed locally (real borg 1.4.5,
stubbed docker/pip/systemctl); none of it is on the VPS until these steps
run. From the checkout:

```bash
scp tools/borg-offhost.sh root@vps:/usr/local/lib/
scp tools/{forgejo-backup,anki-sync-backup,couchdb-backup,vps-offsite-verify,forgejo-update,anki-sync-upgrade}.sh root@vps:/usr/local/bin/
scp systemd/{forgejo-backup,anki-sync-backup,couchdb-backup,vps-offsite-verify}.service \
    systemd/{forgejo-update,anki-sync-upgrade,forgejo-backup-verify}.service \
    systemd/{anki-sync-backup,couchdb-backup-verify}.timer root@vps:/etc/systemd/system/
ssh root@vps 'chmod 755 /usr/local/bin/*.sh && systemctl daemon-reload'
```

Then, in each `/etc/default/{forgejo,anki-sync,couchdb}-backup` that sets
`BORG_RSH`, add the keepalive the examples now carry
(`-o ServerAliveInterval=30 -o ServerAliveCountMax=4`). Leave `OFFHOST_PRUNE`
unset when it is absent, so the new default applies. If it is already set,
add `--keep-within 7d` while retaining the existing daily, weekly and monthly
rules; an explicit old value overrides the new default. Check:

```bash
ssh root@vps 'systemd-analyze verify /etc/systemd/system/{forgejo,anki-sync,couchdb}-backup.service; systemctl list-timers --all | grep -E "backup|verify|update|upgrade"'
ssh root@vps 'systemctl start couchdb-backup.service && ls -l /root/couchdb-backups/last-offhost-success'
tools/vps-status
```

The first nightly runs write `last-offhost-success` for the other two sets;
until then `vps-status` shows `offhost=none` for them.

## Installing the CouchDB changes (audit phase 2)

Committed and rehearsed locally against real `couchdb:3.4.2` and
`couchdb:3` (3.5.2.1) images: a backup/verify/restore round trip, a rebuild
from an archive alone, an update 3.4.2 → 3.5.2, and rollbacks from an
image that never starts and from one that starts and wipes the data. In
this order, because the new compose file mounts `instance.ini` and moves to
`couchdb:3`:

```bash
# 1. the new backup script, and a backup that carries _security, accounts and identity
scp tools/couchdb-backup.sh tools/couchdb-update.sh root@vps:/usr/local/bin/
ssh root@vps 'chmod 755 /usr/local/bin/couchdb-{backup,update}.sh && systemctl start couchdb-backup.service && couchdb-backup.sh --verify'
# 2. pin the identity BEFORE the compose mount. Let systemd read its own
#    EnvironmentFile syntax (unquoted spaces are valid there, not in bash).
#    The identity contains the cookie secret: never print it to the terminal.
ssh root@vps "bash -c 'set -e; umask 077; t=\$(mktemp /root/couchdb-server/.instance-XXXXXX); systemd-run --quiet --wait --pipe -p EnvironmentFile=/etc/default/couchdb-backup /usr/local/bin/couchdb-backup.sh --instance-ini > \"\$t\"; test -s \"\$t\"; mv \"\$t\" /root/couchdb-server/instance.ini'"
# 3. install the sync proxy's maintenance guard before enabling updates
scp nginx/couchdb-sync.conf root@vps:/etc/nginx/sites-available/couchdb-sync.conf
ssh root@vps 'nginx -t && systemctl reload nginx'
# 4. the compose file — do NOT `docker compose up` it by hand: that would
#    pull couchdb:3 and recreate without a backup, a cold copy or any check
scp couchdb/docker-compose.yml root@vps:/root/couchdb-server/
# 5. the first update, supervised: 3.4.2 -> 3.5.x through the script's own safety
ssh root@vps couchdb-update.sh
# 6. the timer
scp systemd/couchdb-update.{service,timer} root@vps:/etc/systemd/system/
ssh root@vps 'systemctl daemon-reload && systemctl enable --now couchdb-update.timer'
```

Then check what the script already checks, by hand once: `curl -su admin
http://127.0.0.1:5984/` shows 3.5.x and the uuid in `instance.ini`; a
foreign `Origin` gets no `Access-Control-Allow-Origin`; desktop and iPad
sync (still owed for W02). `couchdb/RESTORE.md` is the procedure for
everything this does not cover.

The proxy returns 503 during candidate validation and rollback, so clients
cannot receive a successful write that a rollback would discard. Interrupted
updates retain `needs-operator`, `hold`, and `maintenance` in
`/var/lib/couchdb-update/`; the recovery marker names the previous image and
cold copy. Check those files and the journal before recovering. Remove
`needs-operator` and `maintenance` only after checking the recovered server's
version, counts, uuid, auth secret and effective CORS. Keep `hold` until the
failed candidate is understood. See `couchdb/RESTORE.md`.

## The VPS's storage-box key (audit Y02; done 2026-12-09, audit 2026-12-08 Y04)

The VPS logs in to a sub-account of the storage box whose base directory is
`backup/vps`, so its borg repository is the sub-account's home:
`BORG_REPO=ssh://storagebox/./` (and `OFFHOST_DEST` for `forgejo-backup`).
The VPS's `storagebox` ssh alias names the sub-account (`<box>-sub1`), and
its key (`vps-borg`) is no longer on the main account. A root compromise of
the VPS reaches its own backups only, not the laptop's
(`backup/thissystem`). Until then the key logged in to the main account.

How it was done, for a rebuilt VPS: create the sub-account in the Hetzner
console (base directory `backup/vps`, SSH and external reachability on),
then

```bash
ssh -t vps 'cat /root/.ssh/id_storagebox.pub | ssh -p23 <box>-sub1@<box>-sub1.your-storagebox.de install-ssh-key'
```

point the alias's `User` and `HostName` at the sub-account, set every
`/etc/default/*-backup` to `ssh://storagebox/./`, and accept the
repository's new address once (`BORG_RELOCATED_REPO_ACCESS_IS_OK=yes borg
list ssh://storagebox/./`; borg remembers it). Then
`ssh vps 'ssh -n storagebox ls ../thissystem'` must fail. The box stores each
key twice in `.ssh/authorized_keys`, as an OpenSSH line and as an RFC 4716
block (`---- BEGIN SSH2 PUBLIC KEY ----` … `---- END …`): removing a key from
the main account means removing both.

Whether the box honours a `command="borg serve --append-only"` restriction
on a key is unverified; if it does, add it to the sub-account's key and
run `borg prune`/`compact` for the VPS repository from the laptop instead.
Automatic snapshots of the storage box, which a sub-account cannot delete,
would guard against a deleted or encrypted repository.

