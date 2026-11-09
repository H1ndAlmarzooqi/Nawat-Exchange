#!/bin/sh
# Restore a backup made by backup.sh, from the host:
#
#   backup/restore.sh                         newest file in ./backups
#   backup/restore.sh backups/nawat_....dump  a chosen file
#
# Stops the API and workers, replaces the database with the backup, then moves every ID
# counter forward by NAWAT_RESTORE_ID_GAP (default 10000). Without that step the IDs handed out
# after the backup was taken (and lost with the failure) would be given again to new
# assessments, so an old link or audit entry would point at the wrong assessment (found in the
# restore drill, Experiment 7). Records the restore in the audit log and starts everything again.
set -eu
cd "$(dirname "$0")/.."

FILE="${1:-$(ls -1t backups/nawat_*.dump 2>/dev/null | head -1)}"
GAP="${NAWAT_RESTORE_ID_GAP:-10000}"
[ -n "$FILE" ] && [ -f "$FILE" ] || { echo "No backup file found (looked in ./backups)."; exit 1; }
echo "Restoring $FILE (ID counters move forward by $GAP)"

t0=$(date +%s)
trap 'echo "Restore FAILED: the API and workers are stopped. Fix the error above and run this again; the backup file is unchanged."' EXIT
docker compose stop api worker
docker compose exec -T db sh -c 'dropdb -U nawat --if-exists --force nawat && createdb -U nawat nawat'
docker compose exec -T db pg_restore -U nawat -d nawat --no-owner --exit-on-error < "$FILE"
docker compose exec -T db psql -U nawat -d nawat -v ON_ERROR_STOP=1 -q <<SQL
DO \$\$
DECLARE s record; top bigint;
BEGIN
  FOR s IN SELECT seq.relname AS seq, tab.relname AS tab, att.attname AS col
           FROM pg_class seq JOIN pg_depend d ON d.objid = seq.oid AND d.deptype = 'a'
           JOIN pg_class tab ON tab.oid = d.refobjid
           JOIN pg_attribute att ON att.attrelid = tab.oid AND att.attnum = d.refobjsubid
           WHERE seq.relkind = 'S' LOOP
    EXECUTE format('SELECT coalesce(max(%I), 0) FROM %I', s.col, s.tab) INTO top;
    PERFORM setval(quote_ident(s.seq)::regclass, top + $GAP);
  END LOOP;
END \$\$;
INSERT INTO audit_log (actor, action, object, detail)
VALUES ('restore.sh', 'restore', 'database', jsonb_build_object('file', '$(basename "$FILE")', 'id_gap', $GAP));
SQL
trap - EXIT
docker compose start api worker
for i in $(seq 1 60); do
  if docker compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/v1/health')" 2>/dev/null; then
    echo "Restored and healthy in $(( $(date +%s) - t0 )) s"; exit 0
  fi
  sleep 1
done
echo "Restored, but the API did not report healthy within 60 s: check 'docker compose logs api'"; exit 1
