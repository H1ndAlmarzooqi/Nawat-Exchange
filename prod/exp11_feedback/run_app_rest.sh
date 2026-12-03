#!/bin/bash
# Experiment 11 (c), the part left after a second VPN drop (13:18-13:33 UTC) spoiled mixed20's second run:
# one more mixed run of 20 (tag mixed20b), then mixed x5 three times; then the app settings are restored.
set -u
cd "$(dirname "$0")"; EXP=$PWD; cd ../prototype
SAVE=${TMPDIR:-/tmp}/nawat_env.before_app_runs
PW=$(grep '^NAWAT_DEMO_PASSWORD=' .env | cut -d= -f2-)
run() { NAWAT_DEMO_PASSWORD=$PW python3 tools/load_test.py "$@" --out "$EXP" 2>&1 | grep --line-buffered -v '^saved' | tee -a "$EXP/results/app.log"; }
echo "--- $(date -u +%H:%M:%S) mixed20 run 1 lost the GPU in a VPN drop (13:18-13:33): discarded, 9 checks cancelled; rerun as mixed20b ---" >> "$EXP/results/app.log"
run --briefs mixed --n 20 --repeat 1 --tag mixed20b
run --briefs mixed --n 5 --repeat 3 --tag mixed5
cp "$SAVE" .env && rm "$SAVE"
docker compose up -d api worker web > /dev/null 2>&1; sleep 20
docker compose exec -T api python -c "from nawat.config import settings as s; print('restored: backend', s.backend, 'demo_logins', s.demo_logins, 'per_user', s.max_per_user, 'workers_max', s.workers_max)" | tee -a "$EXP/results/app.log"
echo "$(date -u +%H:%M:%S) app runs done" >> "$EXP/results/app.log"
