#!/bin/bash
# Experiment 10, phase I: the TP=2 load test run INSIDE the cluster (replay_load.py in the serve pod, next to vLLM),
# because every concurrent run through a path from the Mac (kubectl port-forward, then an SSH tunnel to a NodePort)
# lost rows under load. Run on the Mac with the VPN on:   bash prod/exp10_scale/incluster/run_incluster.sh
# The Mac is needed only to start it: a driver on the login node runs the loads, copies the results to
# ~/inc/results and returns the GPUs itself (Job, Service, key secret, vLLM logs deleted), even if the Mac sleeps.
# Then this script fetches the results (or run it again with FETCH=1 later).
set -u
cd "$(dirname "$0")"
L="hind-almarzooqi@10.127.7.242"; K="-i $HOME/.ssh/nawat_cluster"
RUNS=${RUNS:-"1x1 4x20 8x20 8x40"}
OUT=../results/incluster; mkdir -p "$OUT"
log() { echo "$(date -u +%H:%M:%S) $*" | tee -a "$OUT/mac.log"; }

fetch() {
  scp -O $K -r "$L:inc/results/*" "$OUT/" && scp -O $K "$L:inc/driver.log" "$OUT/" && log "results in $OUT"
}
if [ "${FETCH:-0}" = 1 ]; then fetch; exit; fi

# 1. bundle: the app's own code, prompts and tokenizers (no tests, no replay answers), B13's 100 rows, the harness
B=$(mktemp -d); P=../../prototype
cp -r $P/api $P/data "$B/" && rm -rf "$B/api/tests" "$B/data/replay" && find "$B" -name __pycache__ -prune -exec rm -rf {} +
cp replay_load.py b13_rows.json ../vllm_metrics.py "$B/"
tar -czf /tmp/nawat_inc.tgz -C "$B" . && rm -rf "$B"

# 2. the servers: TP=2, same settings as phase C/E
log "starting serve_tp.yaml (TP_UTIL=0.55)"
(cd ../../prototype/deploy/kai && ACCESS=nodeport EXTRA_ENV="TP_UTIL=0.55" ./start.sh serve_tp.yaml) > "$OUT/start.log" 2>&1 \
  || { log "start.sh failed (see start.log); returning the GPUs"; (cd ../../prototype/deploy/kai && ./stop.sh) >> "$OUT/stop.log" 2>&1; exit 1; }

# 3. the driver on the login node (nohup: keeps going without the Mac)
ssh $K $L 'rm -rf ~/inc && mkdir -p ~/inc/results'
scp -O $K /tmp/nawat_inc.tgz "$L:inc/" && rm -f /tmp/nawat_inc.tgz
ssh $K $L "cat > ~/inc/driver.sh" << EOF
#!/bin/bash
log() { echo "\$(date -u +%H:%M:%S) \$*"; }
cleanup() {
  log "returning the GPUs"
  kubectl delete job -l app=nawat-serve --ignore-not-found; kubectl delete svc nawat-serve --ignore-not-found
  rm -f ~/serve/route.txt; kubectl delete secret nawat-serve-key --ignore-not-found
  kubectl exec files -- rm -rf /work/serve/logs; kubectl get pods; log "cleaned up"
}
trap cleanup EXIT
POD=\$(kubectl get pod -l app=nawat-serve -o name | head -1 | cut -d/ -f2)
log "pod \$POD"
kubectl exec \$POD -- bash -c 'mkdir -p /tmp/inc' && kubectl cp ~/inc/nawat_inc.tgz \$POD:/tmp/inc/b.tgz \
  && kubectl exec \$POD -- bash -c 'cd /tmp/inc && tar xzf b.tgz && rm b.tgz' || { log "copy into the pod failed"; exit 1; }
kubectl exec \$POD -- bash -c 'cd /tmp/inc && nohup /work/venv_vllm/bin/python replay_load.py --out /tmp/inc/results $RUNS > /tmp/inc/out.log 2>&1 &'
log "load test started: $RUNS"
for i in \$(seq 540); do  # up to 90 min
  sleep 10
  kubectl exec \$POD -- bash -c 'grep -qE " done\$| stopping\$" /tmp/inc/results/incluster.log 2>/dev/null' && break
  kubectl get pod \$POD > /dev/null 2>&1 || { log "pod gone (preempted?)"; break; }
done
kubectl exec \$POD -- bash -c 'cd /tmp/inc && tar czf - results out.log' > ~/inc/r.tgz && tar xzf ~/inc/r.tgz -C ~/inc && mv ~/inc/out.log ~/inc/results/ 2>/dev/null
kubectl exec \$POD -- nvidia-smi --query-gpu=index,memory.used --format=csv,noheader >> ~/inc/results/gpu_end.txt 2>/dev/null
log "results copied"
EOF
ssh $K $L 'chmod +x ~/inc/driver.sh && nohup ~/inc/driver.sh > ~/inc/driver.log 2>&1 < /dev/null & sleep 2; cat ~/inc/driver.log'
log "driver running on the login node; waiting for it (the GPUs are returned by the driver)"

# 4. wait and fetch (safe to interrupt: FETCH=1 later)
for _ in $(seq 120); do
  sleep 60
  ssh $K $L 'grep -q "cleaned up" ~/inc/driver.log' 2> /dev/null && break
done
fetch
grep -h "I[0-9]*_" "$OUT/incluster.log" 2> /dev/null | tee -a "$OUT/mac.log"
ssh $K $L 'kubectl get jobs,svc,secret 2>/dev/null | grep -i nawat-serve || echo "cluster clean (no nawat-serve Job, Service or secret)"' | tee -a "$OUT/mac.log"
