#!/usr/bin/env bash
#
# anubis-observations-backup.sh — the crawl evidence, off the VPS.
#
# /root/anubis-observations is the only copy of the evidence behind the
# crawler chronicles: every nginx log anubis-observe.py preserved, Anubis's
# events and counters, and the October snapshots beside them. No backup
# held it (audit 2026-12-08, Y07), and the store is never pruned, by the
# author's decision of 2026-12-09: it is kept whole, and kept here too.
#
# Installed at /usr/local/bin/anubis-observations-backup.sh and run daily
# by anubis-observations-backup.service. It
#
#   1. holds the collector's lock (live/lock) while borg reads the store,
#      so the manifest and the files it names are one moment's; a
#      collection due meanwhile is skipped, and the next one's Docker log
#      window reaches back over it, so no event is lost;
#   2. creates ::anubis-observations-<TS> in the VPS's borg repository,
#      beside the other sets (borg-offhost.sh); <TS> is the moment the lock
#      was taken, to the microsecond, so two runs in one second do not
#      both claim one name (borg refuses the second; CI, 2026-12-13);
#   3. reads back, out of the repository, every evidence archive captured
#      since the last success (all of them the first time) and every day of
#      events rolled since, and checks each against the hashes the store
#      records for it (manifest.json's raw_sha256, the day's index): what is
#      verified is the bytes that arrived;
#   4. only then stamps $STAMP_DIR/last-success, which vps-status reads, and
#      prunes its own prefix. The stamp is the moment the collector's lock
#      was taken, to the microsecond, not the end of the run: what the
#      collector captured after it let go (during the read-back) is in the
#      next archive, and is new to the next run. Stamped at the end, it was
#      older than the stamp and never read back; and to the second, a
#      capture just before the run counted again as new (CI, 2026-12-10).
#
# The store only grows, so the newest archive always holds all of it; the
# older ones guard against a deletion or corruption on the VPS going
# unnoticed for a while. Hence the retention: everything for 30 days, then
# one a month, forever.
#
#   anubis-observations-backup.sh                  # run
#   anubis-observations-backup.sh --verify [NAME]  # read a whole archive back (the newest)
#
# Environment (/etc/default/anubis-observations-backup, KEY=value):
#   BORG_REPO, BORG_PASSCOMMAND, BORG_RSH, BORG_LOCK_WAIT — as for the
#                       other sets (systemd/README.md)
#   OFFHOST_PRUNE       default --keep-within 30d --keep-monthly -1
#   SOURCE              default /root/anubis-observations
#   STAMP_DIR           default /var/lib/anubis-observations-backup
#   COLLECTOR_LOCK_WAIT seconds to wait for a collection to finish (600)
set -euo pipefail
export TMPDIR=${TMPDIR:-/var/tmp}
umask 077

SOURCE=${SOURCE:-/root/anubis-observations}
STAMP_DIR=${STAMP_DIR:-/var/lib/anubis-observations-backup}
OFFHOST_PRUNE=${OFFHOST_PRUNE:---keep-within 30d --keep-monthly -1}
BORG_LOCK_WAIT=${BORG_LOCK_WAIT:-1800}
PREFIX=anubis-observations

log() { echo "anubis-observations-backup: $*"; }
die() { echo "anubis-observations-backup: $*" >&2; exit 1; }

# read_back NAME SINCE: read ::NAME back out of the repository and check it
# against the hashes the store records: every evidence archive captured
# since SINCE and every day of events rolled since, or with SINCE empty
# the whole of it.
read_back() {
    python3 - "$1" "${SOURCE#/}" "$2" <<'PY'
import datetime as dt, gzip, hashlib, json, os, subprocess, sys

name, root, since = sys.argv[1], sys.argv[2], sys.argv[3]
wait = os.environ.get('BORG_LOCK_WAIT', '1800')
since = dt.datetime.fromisoformat(since.replace('Z', '+00:00')) if since else None


def extract(path):
    return subprocess.run(['borg', 'extract', '--lock-wait', wait, '--stdout', f'::{name}', f'{root}/{path}'],
                          check=True, capture_output=True).stdout


def fresh(stamp):
    return since is None or stamp is None or dt.datetime.fromisoformat(stamp.replace('Z', '+00:00')) >= since


checked = 0
manifest = json.loads(extract('live/manifest.json'))
for entry in manifest['archives'].values():
    if not fresh(entry.get('captured_at')):
        continue
    raw = gzip.decompress(extract(f"live/nginx/{entry['file']}"))
    if len(raw) != entry['raw_bytes'] or hashlib.sha256(raw).hexdigest() != entry['raw_sha256']:
        sys.exit(f"live/nginx/{entry['file']}: the copy in the repository is not what manifest.json records")
    checked += 1

listing = subprocess.run(['borg', 'list', '--lock-wait', wait, '--format', '{mtime:%s} {path}{NL}',
                          f'::{name}', f'{root}/live/events/daily'],
                         check=True, capture_output=True, text=True).stdout.split('\n')
days = 0
for line in filter(None, listing):
    mtime, path = line.split(' ', 1)
    if not path.endswith('.index.json'):
        continue
    # borg lists whole seconds: a day written in the stamp's own second is
    # read again rather than missed.
    if since is not None and int(mtime) < int(since.timestamp()):
        continue
    relative = path[len(root) + 1:]
    index = json.loads(extract(relative))
    data = extract(relative.replace('.index.json', '.jsonl.gz'))
    for entry in index['files']:
        part = data[entry['offset']:entry['offset'] + entry['length']]
        if hashlib.sha256(part).hexdigest() != entry['sha256']:
            sys.exit(f"{relative}: {entry['name']} in the repository is not what the index records")
    days += 1
print(f'anubis-observations-backup: read back {checked} evidence archive(s) and {days} day(s) of events')
PY
}

command -v borg >/dev/null 2>&1 || die "borg is not installed"
[ -n "${BORG_REPO:-}" ] || die "BORG_REPO is unset (/etc/default/anubis-observations-backup)"

# --verify [NAME]: the whole of an archive (the newest if none is named)
# read back against the store's records, and nothing else: no lock on the
# collector, no new archive, no stamp, no prune. The nightly run reads back
# only what is new, so an archive's older evidence was never read again;
# vps-offsite-verify.sh asks this of the newest once a month (audit
# 2026-12-24, S-4).
case "${1:-}" in
    --verify)
        name=${2:-$(borg list --lock-wait "$BORG_LOCK_WAIT" --glob-archives "$PREFIX-*" --short --last 1)}
        [ -n "$name" ] || die "--verify: no $PREFIX-* archive in the repository"
        read_back "$name" "" || die "--verify: ::$name does not read back"
        log "--verify: ::$name reads back whole"
        exit 0 ;;
    "") ;;
    *) die "unknown argument: $1" ;;
esac
[ -d "$SOURCE/live" ] || die "$SOURCE/live does not exist"
mkdir -p "$STAMP_DIR"
chmod 700 "$STAMP_DIR"
exec 8>"$STAMP_DIR/.lock" || die "cannot open $STAMP_DIR/.lock"
flock -n 8 || die "another backup is running; not starting a second"

since=$(cat "$STAMP_DIR/last-success" 2>/dev/null || echo "")

# The collector's own lock: it gives up at once when held (flock -n), and a
# collection in progress is waited for here.
exec 9>>"$SOURCE/live/lock" || die "cannot open $SOURCE/live/lock"
flock -w "${COLLECTOR_LOCK_WAIT:-600}" 9 || die "the collector held its lock for ${COLLECTOR_LOCK_WAIT:-600} s; not backing up a store mid-write"
snapshot=$(date -u +%Y-%m-%dT%H:%M:%S.%6NZ)
name="$PREFIX-${snapshot//[-:]/}"
log "borg create ::$name"
borg create --lock-wait "$BORG_LOCK_WAIT" --compression zstd,3 --stats --show-rc \
    --exclude "$SOURCE/live/lock" --exclude "sh:$SOURCE/**/*.new" --exclude "sh:$SOURCE/**/.capture-*" \
    "::$name" "$SOURCE" \
    || die "borg create failed; nothing was stamped or pruned"
exec 9>&-

# Read back what is new since the last success, out of the repository.
read_back "$name" "$since" || die "read-back of ::$name failed; nothing was stamped or pruned"

printf '%s\n' "$snapshot" > "$STAMP_DIR/last-success"
log "verified ::$name"

# shellcheck disable=SC2086
borg prune --lock-wait "$BORG_LOCK_WAIT" --glob-archives "$PREFIX-*" $OFFHOST_PRUNE --show-rc \
    || die "borg prune failed (the archive is safe; retention was not applied)"
borg compact --lock-wait "$BORG_LOCK_WAIT" --show-rc || log "borg compact failed; space is reclaimed at the next success"
log "pruned to '$OFFHOST_PRUNE' for $PREFIX-*"
