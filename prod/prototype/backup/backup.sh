#!/bin/sh
# Scheduled PostgreSQL backup (runs in the "backup" compose service).
# Every NAWAT_BACKUP_EVERY seconds: pg_dump in custom format to /backups, checked with
# pg_restore --list, written under a temporary name and renamed only when complete, then
# recorded in the backup_log table (monitoring alerts when the newest is too old).
# Keeps the newest NAWAT_BACKUP_KEEP files.
#
#   docker compose exec backup /backup/backup.sh once     take one backup now
set -eu

EVERY="${NAWAT_BACKUP_EVERY:-3600}"
KEEP="${NAWAT_BACKUP_KEEP:-48}"
DIR=/backups
export PGHOST=db PGUSER=nawat PGDATABASE=nawat PGPASSWORD="$NAWAT_DB_PASSWORD"

log() { echo "{\"time\": \"$(date -u +%FT%TZ)\", \"logger\": \"nawat.backup\", \"message\": \"$*\"}"; }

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
