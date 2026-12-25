# shellcheck shell=bash
# vps-install.remote.sh — the VPS's half of `tools/vps-install apply`.
#
# Sent to `bash -s -- <TS>` as root; reads /root/vps-install/<TS>/list
# ("NEW|CHANGED <path> <mode>" per line) and files/<path>. Every file it
# replaces is kept under backup/<path>; anything it moves out of the way,
# under retired/. VPS_ROOT prefixes every path, for the tests' scratch tree.
set -euo pipefail
umask 022

R=${VPS_ROOT:-}
TS=$1
B="$R/root/vps-install/$TS"
log() { echo "vps-install[$HOSTNAME]: $*"; }
die() { echo "vps-install[$HOSTNAME]: $*" >&2; exit 1; }
[ -f "$B/list" ] || die "$B/list is missing"

backup() {   # keep <path> (file or link) under backup/, once
    local path=$1
    if [ -e "$R$path" ] || [ -L "$R$path" ]; then
        [ -e "$B/backup$path" ] || [ -L "$B/backup$path" ] || {
            mkdir -p "$(dirname "$B/backup$path")"
            cp -a "$R$path" "$B/backup$path"
        }
    fi
}

restore() {  # put every backed-up path under <prefix> back, and remove new ones
    local prefix=$1 kind path mode
    while read -r kind path mode; do
        case $path in "$prefix"*) ;; *) continue ;; esac
        if [ -e "$B/backup$path" ] || [ -L "$B/backup$path" ]; then
            rm -f "$R$path"; cp -a "$B/backup$path" "$R$path"
        elif [ "$kind" = NEW ]; then
            rm -f "$R$path"
        fi
    done < "$B/list"
}

nginx_touched=0 units_touched=0 resolved_touched=0
new_timers=()
while read -r kind path mode; do
    [ -n "$kind" ] || continue
    backup "$path"
    install -D -m "$mode" "$B/files$path" "$R$path"
    log "$kind $path"
    case $path in
        /etc/nginx/*) nginx_touched=1 ;;
        /etc/systemd/system/*)
            units_touched=1
            if [ "$kind" = NEW ] && [[ $path == *.timer ]]; then new_timers+=("$(basename "$path")"); fi ;;
        /etc/systemd/resolved.conf.d/*) resolved_touched=1 ;;
    esac
done < "$B/list"

# --- nginx: the site's server block is a link, the leftovers go, test, reload
enabled="$R/etc/nginx/sites-enabled/levineuwirth.org"
retired=()
if [ -f "$enabled" ] && [ ! -L "$enabled" ]; then
    backup /etc/nginx/sites-enabled/levineuwirth.org
    ln -sfn /etc/nginx/sites-available/levineuwirth.org "$enabled"
    log "sites-enabled/levineuwirth.org is now a link to sites-available/levineuwirth.org"
    nginx_touched=1
fi
while IFS= read -r -d '' stray; do
    retired+=("$stray")
done < <(find "$R/etc/nginx" \( -name '*~' -o -name 'phase1-backup-*' \) -prune -print0)
for stray in "${retired[@]}"; do
    mkdir -p "$B/retired$(dirname "${stray#"$R"}")"
    mv "$stray" "$B/retired${stray#"$R"}"
    log "retired ${stray#"$R"}"
    nginx_touched=1
done
if [ "$nginx_touched" = 1 ]; then
    if ! nginx -t 2>"$B/nginx-t.log"; then
        cat "$B/nginx-t.log" >&2
        restore /etc/nginx/
        if [ -e "$B/backup/etc/nginx/sites-enabled/levineuwirth.org" ]; then
            rm -f "$enabled"; cp -a "$B/backup/etc/nginx/sites-enabled/levineuwirth.org" "$enabled"
        fi
        for stray in "${retired[@]}"; do mv "$B/retired${stray#"$R"}" "$stray"; done
        die "nginx -t failed; /etc/nginx is as it was and nginx was not reloaded"
    fi
    systemctl reload nginx
    log "nginx tested and reloaded"
fi

# --- root's own: /root and /root/.ssh 0700, and what was left in them and
# beside the tools moved out of the way (audit 2026-12-08, Y11): copies of
# authorized_keys, the retired anubis-reversal units, old copies of scripts.
for dir in /root /root/.ssh; do
    if [ -d "$R$dir" ] && [ "$(stat -c %a "$R$dir")" != 700 ]; then
        chmod 700 "$R$dir"
        log "$dir is now 0700"
    fi
done
leftovers=()
for path in "$R"/root/.ssh/authorized_keys~ "$R"/root/.ssh/authorized_keys.bak-* \
            "$R"/usr/local/bin/*.bak-* "$R"/usr/local/lib/*.bak-* "$R"/etc/systemd/system/anubis-reversal.*; do
    [ -e "$path" ] || [ -L "$path" ] || continue
    leftovers+=("$path")
done
for path in "${leftovers[@]}"; do
    case $path in
        */anubis-reversal.*)
            systemctl disable --now anubis-reversal.timer >/dev/null 2>&1 || true
            units_touched=1 ;;
    esac
    mkdir -p "$B/retired$(dirname "${path#"$R"}")"
    mv "$path" "$B/retired${path#"$R"}"
    log "retired ${path#"$R"}"
done

# --- systemd
if [ "$units_touched" = 1 ]; then
    systemctl daemon-reload
    log "units reloaded"
fi
env_file="$R/etc/default/anubis-observations-backup"
if [ ! -f "$env_file" ] && [ -f "$R/etc/default/vps-config-backup" ]; then
    { echo "# Made by tools/vps-install $TS from vps-config-backup's borg settings;"
      echo "# see systemd/anubis-observations-backup.env.example."
      grep -E '^BORG_(REPO|PASSCOMMAND|RSH)=' "$R/etc/default/vps-config-backup"
    } > "$env_file"
    chmod 600 "$env_file"
    log "made /etc/default/anubis-observations-backup"
fi
for timer in "${new_timers[@]}"; do
    systemctl enable --now "$timer"
    log "enabled $timer"
done

# --- resolved: LLMNR and mDNS off, and names still resolve
if [ "$resolved_touched" = 1 ]; then
    systemctl restart systemd-resolved
    sleep 1
    if ! resolvectl query --legend=no levineuwirth.org >/dev/null 2>&1; then
        restore /etc/systemd/resolved.conf.d/
        systemctl restart systemd-resolved
        die "names stopped resolving with LLMNR and mDNS off; resolved is as it was"
    fi
    log "systemd-resolved restarted: $(resolvectl status | grep -m1 -o '[-+]LLMNR [-+]mDNS')"
fi
log "done; backup in /root/vps-install/$TS"
