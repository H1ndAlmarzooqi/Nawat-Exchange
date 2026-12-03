#!/bin/sh
# Scheduled PostgreSQL backup (runs in the "backup" compose service).
# Every NAWAT_BACKUP_EVERY seconds: pg_dump in custom format to /backups, checked with
# pg_restore --list, written under a temporary name and renamed only when complete, then
# recorded in the backup_log table (monitoring alerts when the newest is too old).
# Keeps the newest NAWAT_BACKUP_KEEP files.
#
# Off-host copy (Initial Implementation feedback point 6): when NAWAT_OFFHOST=user@host:path is
# set, each new dump is also streamed over SSH to that directory (created with mode 700), written
# under a temporary name, renamed only when its SHA-256 matches the local file, and the newest
# NAWAT_OFFHOST_KEEP (default 48) copies are kept there. The key is NAWAT_OFFHOST_KEY (default
# /run/secrets/offhost_key). A failed copy is logged and does not stop the local backups.
#
#   docker compose exec backup /backup/backup.sh once     take one backup now
set -eu

EVERY="${NAWAT_BACKUP_EVERY:-3600}"
KEEP="${NAWAT_BACKUP_KEEP:-48}"
DIR=/backups
export PGHOST=db PGUSER=nawat PGDATABASE=nawat PGPASSWORD="$NAWAT_DB_PASSWORD"

OFFHOST="${NAWAT_OFFHOST:-}"
OFFKEEP="${NAWAT_OFFHOST_KEEP:-48}"
OFFKEY="${NAWAT_OFFHOST_KEY:-/run/secrets/offhost_key}"

log() { echo "{\"time\": \"$(date -u +%FT%TZ)\", \"logger\": \"nawat.backup\", \"message\": \"$*\"}"; }

offhost() {
  file="$1"
  host="${OFFHOST%%:*}"
  path="${OFFHOST#*:}"
  [ "$host" != "$OFFHOST" ] && [ -n "$path" ] || { log "offhost copy FAILED: NAWAT_OFFHOST must be user@host:path"; return 1; }
  start=$(date +%s)
  want=$(sha256sum "$DIR/$file" | cut -d' ' -f1)
  # the remote side checks the checksum itself and only then renames and prunes
  if ssh -i "$OFFKEY" -o BatchMode=yes -o ConnectTimeout=20 \
      -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile="$DIR/.offhost_known_hosts" "$host" \
      "set -e; umask 077; mkdir -p $path; chmod 700 $path; cd $path
       cat > $file.part
       [ \"\$(sha256sum $file.part | cut -d' ' -f1)\" = $want ] || { rm -f $file.part; echo checksum mismatch >&2; exit 3; }
       mv $file.part $file
       ls -1t nawat_*.dump | tail -n +$((OFFKEEP + 1)) | xargs -r rm -f" < "$DIR/$file"; then
    log "offhost copy $file ok to $host, sha256 matches, in $(( $(date +%s) - start ))s"
  else
    log "offhost copy $file FAILED"
    return 1
  fi
}

one() {
  name="nawat_$(date -u +%Y%m%dT%H%M%SZ).dump"
  start=$(date +%s)
  if pg_dump -Fc -f "$DIR/$name.part" && pg_restore --list "$DIR/$name.part" > /dev/null; then
    mv "$DIR/$name.part" "$DIR/$name"
    bytes=$(wc -c < "$DIR/$name")
    secs=$(( $(date +%s) - start ))
    psql -q -v ON_ERROR_STOP=1 -c "INSERT INTO backup_log (file, bytes, seconds) VALUES ('$name', $bytes, $secs)"
    log "backup $name ok, $bytes bytes in ${secs}s"
    # keep the newest $KEEP
    ls -1t "$DIR"/nawat_*.dump | tail -n +"$((KEEP + 1))" | xargs -r rm -f
    if [ -n "$OFFHOST" ]; then offhost "$name" || true; fi
  else
    rm -f "$DIR/$name.part"
    log "backup FAILED"
    return 1
  fi
}

if [ "${1:-}" = "once" ]; then one; exit; fi

until pg_isready -q; do sleep 2; done
# the API creates the tables at start; wait for them
until [ "$(psql -tAc "SELECT to_regclass('backup_log') IS NOT NULL" 2>/dev/null)" = "t" ]; do sleep 2; done
while true; do
  one || true   # a failed backup is logged and alerted on (backup age); try again next round
  sleep "$EVERY"
done
