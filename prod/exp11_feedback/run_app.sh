#!/bin/bash
# Experiment 11 (b, c): loads through the real app on the TP setup (S3 of run_ablation.sh, still running).
# Run on the Mac (VPN on) after run_ablation.sh:   bash prod/exp11_feedback/run_app.sh
# 1. GPU path for the app: a NodePort Service in front of the serve pod and tcpfwd.py on the login node
#    (127.0.0.1:18431/18432 -> node ports), so the Mac's existing SSH tunnel loop is used unchanged and no
#    kubectl port-forward sits in the path (it exits on the first broken connection under load, Experiment 10).
# 2. App settings for the run only: demo logins on (load_test.py signs in as analyst@ / analyst2@), at most
#    10 checks per user (20 at once = 10 each), autoscaler at most 8 workers; backend stays auto.
# 3. b) B13 x 20 at once, 3 runs;  c) mixed briefs x 20 at once, 2 runs, and x 5 at once, 3 runs.
# 4. Settings restored from the saved .env (run_restore.sh does the rest: normal servers, port-forward).
set -u
cd "$(dirname "$0")"
EXP=$PWD; APP=../prototype
L="hind-almarzooqi@10.127.7.242"; K="-i $HOME/.ssh/nawat_cluster"
log() { echo "$(date -u +%H:%M:%S) $*" | tee -a "$EXP/results/app.log"; }

# a separate call: a pkill pattern must not appear in the same remote command line (it would kill that shell)
ssh $K $L 'pkill -u $(id -u) -f "[t]cpfwd.py"' || true
scp -O -q $K tcpfwd.py $APP/deploy/kai/serve_svc.yaml "$L:serve/"
ROUTE=$(ssh $K $L 'kubectl apply -f ~/serve/serve_svc.yaml > /dev/null &&
  N=$(kubectl get pod -l app=nawat-serve -o jsonpath="{.items[0].status.hostIP}") &&
  P1=$(kubectl get svc nawat-serve -o jsonpath="{.spec.ports[0].nodePort}") &&
  P2=$(kubectl get svc nawat-serve -o jsonpath="{.spec.ports[1].nodePort}") &&
  pkill -u $(id -u) -f "kubectl [p]ort-forward job(\.batch)?/nawat-serve";
  nohup python3 ~/serve/tcpfwd.py 18431=$N:$P1 18432=$N:$P2 > ~/serve/fwd.log 2>&1 < /dev/null & sleep 2; cat ~/serve/fwd.log')
log "GPU path: $ROUTE"
until curl -sf -m 10 -H "Authorization: Bearer $(cat ~/.nawat/gpu_key)" localhost:18432/v1/models > /dev/null; do sleep 5; done
log "GPU answers through the Mac tunnel"

cd $APP
SAVE=${TMPDIR:-/tmp}/nawat_env.before_app_runs   # outside the repo
cp .env "$SAVE"   # restored below
{ echo "NAWAT_DEMO_LOGINS=1"; echo "NAWAT_MAX_PER_USER=10"; echo "NAWAT_WORKERS_MAX=8"; } >> .env
docker compose up -d api worker web > /dev/null 2>&1; sleep 20
docker compose exec -T api python -c "from nawat.config import settings as s; print('backend', s.backend, 'demo_logins', s.demo_logins, 'per_user', s.max_per_user, 'workers_max', s.workers_max, 'max_active', s.max_active)" | tee -a "$EXP/results/app.log"
PW=$(grep '^NAWAT_DEMO_PASSWORD=' .env | cut -d= -f2-)
run() { NAWAT_DEMO_PASSWORD=$PW python3 tools/load_test.py "$@" --out "$EXP" 2>&1 | grep --line-buffered -v '^saved' | tee -a "$EXP/results/app.log"; }
run --n 1 --tag warm_app1                         # warm-up (servers idle since the ablation)
run --n 20 --repeat 3 --tag app20                 # b) NFR2, B13
run --briefs mixed --n 20 --repeat 2 --tag mixed20   # c) NFR2, different briefs
run --briefs mixed --n 5 --repeat 3 --tag mixed5     # c) NFR1, target 90 s

cp "$SAVE" .env && rm "$SAVE"
docker compose up -d api worker web > /dev/null 2>&1; sleep 20
docker compose exec -T api python -c "from nawat.config import settings as s; print('restored: backend', s.backend, 'demo_logins', s.demo_logins, 'per_user', s.max_per_user, 'workers_max', s.workers_max)" | tee -a "$EXP/results/app.log"
log "app runs done"
