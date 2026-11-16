#!/bin/bash
# Experiment 10: tensor parallelism, worker autoscaling and Mac overflow on gpu-01 (KAI, Hind's own account).
# Runs on the Mac (VPN on), from anywhere:   bash prod/exp10_scale/run.sh            (all phases, ~80 min)
#                                            bash prod/exp10_scale/run.sh C D        (only some phases)
# Needs: the portal stack's .env (NAWAT_DEMO_PASSWORD, NAWAT_GPU_KEY), ~/.nawat/gpu_key, the cluster SSH key,
# the PVC set up as in deploy/kai/README.md, and the Mac model server on :18500 (overflow and fallback).
#
# A  both models on ONE 40 GB card, 4 workers           = the submitted setup (Experiment 9), re-run the same day
# B  one model per card (2 cards), autoscaler max 8
# C  step 2 split over 2 cards (tensor parallelism), step 1 on the first; autoscaler max 4, 8, 12
# D  C + speculative decoding (n-gram, 4 draft tokens): measurement only, for the "why not" paragraph
# Every phase: B13 alone x3 (answers compared between setups), then 5/10/20/40 at once, with vLLM's own
# prefill/decode counters before and after each run. The borrowed GPUs go back after each phase (stop.sh).
set -u
cd "$(dirname "$0")/../prototype"
OUT=../exp10_scale/results; mkdir -p "$OUT"
PHASES=${*:-A B C D}
L="hind-almarzooqi@10.127.7.242"; K="-i $HOME/.ssh/nawat_cluster"
PW=$(grep '^NAWAT_DEMO_PASSWORD=' .env | cut -d= -f2-)
log() { echo "$(date -u +%H:%M:%S) $*" | tee -a "$OUT/run.log"; }

# ACCESS=nodeport (start.sh + serve_svc.yaml): tunnel straight to the node's ports, no kubectl port-forward to die
tunnel_up() {
  if [ "${ACCESS:-}" = nodeport ]; then
    read -r N P1 P2 < <(ssh $K $L 'cat ~/serve/route.txt')
    ssh -f -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 \
      -L "18431:$N:$P1" -L "18432:$N:$P2" $K $L
  else
    ssh -f -N -o ExitOnForwardFailure=yes -L 18431:localhost:18431 -L 18432:localhost:18432 $K $L
  fi
}
tunnel_down() { pkill -f "ExitOnForwardFailure=yes -L 18431:" || true; }
key() { cat ~/.nawat/gpu_key; }
up() { curl -sf -H "Authorization: Bearer $(key)" "localhost:$1/v1/models" > /dev/null; }
pf_keep() {  # kubectl port-forward exits on the first refused connection (vLLM still loading): restart ours if gone
  [ "${ACCESS:-}" = nodeport ] && return 0
  ssh $K $L 'pgrep -u $(id -u) -f "kubectl [p]ort-forward job(\.batch)?/nawat-serve" > /dev/null || for J in $(kubectl get jobs -l app=nawat-serve -o name); do
    P=$(kubectl get $J -o jsonpath="{.spec.template.spec.containers[0].ports[*].containerPort}")
    nohup kubectl port-forward $J $(for p in $P; do printf "%s:%s " $p $p; done) >> ~/serve/pf_${J#job.batch/}.log 2>&1 &
    echo restarted; done; sleep 1' 2> /dev/null
}
PFK=""
pf_keeper() {  # while the servers are up: it also dies under load (one refused connection is enough)
  while :; do
    [ -n "$(pf_keep)" ] && log "port-forward restarted"
    if [ "${ACCESS:-}" = nodeport ] && ! up 18431; then  # the Mac's SSH tunnel itself can drop (Phase E, 16 Nov)
      sleep 2; up 18431 || { tunnel_down; tunnel_up && log "SSH tunnel restarted"; }
    fi
    sleep 5
  done
}
wait_servers() {  # up to 20 min (cold start was 4-5 min; TP adds NCCL set-up)
  for _ in $(seq 120); do up 18431 && up 18432 && return 0; pf_keep > /dev/null; sleep 10; done; return 1
}
TRACE=""
quota_ok() {  # the serve pod requests 20Gi RAM + 2 GPUs (limit 64Gi); the namespace quota (user-limits) caps requests at 150Gi in all
  local free
  free=$(ssh $K $L 'kubectl get resourcequota user-limits -o jsonpath="{.status.hard.requests\.memory} {.status.used.requests\.memory}"' \
    | python3 -c 'import sys
u = {"Ki": 2**-20, "Mi": 2**-10, "Gi": 1, "Ti": 1024}
def gi(x):
    for k, v in u.items():
        if x.endswith(k): return float(x[:-2]) * v
    return float(x) / 2**30
h, d = sys.stdin.read().split()
print(int(gi(h) - gi(d)))' 2>/dev/null)
  [ -z "$free" ] && return 0  # quota not readable: let KAI decide
  log "namespace memory free for requests: ${free}Gi (need 20Gi)"
  [ "$free" -ge 20 ]
}
serve() {  # $1 tag, $2 manifest, $3 extra Job env ("K=V K=V")
  log "phase $1: starting $2 ${3:+($3)}${SERVE_ENV:+ [SERVE_ENV $SERVE_ENV]}"
  quota_ok || { log "not enough memory quota left (other Jobs of this account hold it); stopping the run"; exit 1; }
  (cd deploy/kai && EXTRA_ENV="$3${SERVE_ENV:+ $SERVE_ENV}" ./start.sh "$2") > "$OUT/start_$1.log" 2>&1 || { log "start.sh failed (see start_$1.log)"; return 1; }
  tunnel_up
  if ! wait_servers; then log "servers not answering after 20 min"; info "$1"; return 1; fi
  info "$1"
  POD=$(ssh $K $L 'kubectl get pod -l app=nawat-serve -o name | head -1')
  ssh $K $L "kubectl exec $POD -- nvidia-smi --query-gpu=timestamp,index,utilization.gpu,memory.used --format=csv,noheader -l 5" \
    > "$OUT/gpu_$1.csv" 2>/dev/null &
  TRACE=$!
  pf_keeper & PFK=$!
  log "phase $1: servers up"
}
info() {  # what actually ran (cards, mode, KV cache size); never the lines that carry the API key
  ssh $K $L 'kubectl logs -l app=nawat-serve --tail=-1' 2>&1 | grep -v -i 'api_key\|api-key' \
    | grep -E 'clean GPUs|tensor parallelism|batch-invariant|step 1:|KV cache|Maximum concurrency|MiB|crashed|exited|Error' \
    > "$OUT/serverinfo_$1.txt"
  grep -E 'clean GPUs|tensor parallelism|KV cache size' "$OUT/serverinfo_$1.txt" | tee -a "$OUT/run.log"
}
unserve() {
  [ -n "$TRACE" ] && kill "$TRACE" 2>/dev/null; TRACE=""
  [ -n "$PFK" ] && kill "$PFK" 2>/dev/null; PFK=""
  tunnel_down
  (cd deploy/kai && ./stop.sh) >> "$OUT/stop.log" 2>&1
  log "GPUs returned"; sleep 20
}
app() {  # $1 = most workers
  NAWAT_BACKEND=${EXP_BACKEND:-auto} NAWAT_WORKERS_MAX=$1 NAWAT_MAX_ACTIVE=60 NAWAT_MAX_PER_USER=30 \
    docker compose up -d --build api worker web > /dev/null 2>&1
  sleep 15; log "app: backend ${EXP_BACKEND:-auto}, autoscaler max $1 workers"
}
load() {  # $1 tag, $2 checks at once, $3 runs one after another (default 1)
  python3 ../exp10_scale/vllm_metrics.py snap http://localhost:18432 "$OUT/m_$1_before.json" 2>/dev/null
  NAWAT_DEMO_PASSWORD=$PW python3 tools/load_test.py --n "$2" --repeat "${3:-1}" --tag "$1" --out "$OUT" 2>&1 | grep -v '^saved' | tee -a "$OUT/run.log"
  python3 ../exp10_scale/vllm_metrics.py snap http://localhost:18432 "$OUT/m_$1_after.json" 2>/dev/null
}
trap 'unserve; log "stopped"; exit 1' INT TERM

[ -s ~/.nawat/gpu_key ] || { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n' > ~/.nawat/gpu_key; chmod 600 ~/.nawat/gpu_key; }
export NAWAT_GPU_KEY="$(key)"   # vllm_metrics.py sends it; never printed
curl -sf localhost:18500/v1/models > /dev/null || log "WARNING: Mac model server on :18500 not answering; overflow and fallback cannot work"
log "Experiment 10 phases: $PHASES"
for P in $PHASES; do
  case $P in
  A)
    serve A serve_2gpu.yaml "ONE_CARD=1" || { unserve; continue; }
    app 4; load A_single 1 3; load A_load5 5; load A_load10 10; load A_load20 20
    unserve ;;
  B)
    serve B serve_2gpu.yaml "" || { unserve; continue; }
    app 8; load B_single 1 3; load B_load20 20; load B_load40 40
    unserve ;;
  C)
    T=C
    if ! serve C serve_tp.yaml ""; then  # batch-invariant mode may refuse tensor parallelism: try once without it
      unserve; T=Cnbi; serve Cnbi serve_tp.yaml "BATCH_INVARIANT=0" || { unserve; continue; }
    fi
    app 4; load ${T}4_load20 20; load ${T}4_load40 40   # same 4 workers as the submitted setup; 40 = overflow case
    app 8; load ${T}8_single 1 3; load ${T}8_load5 5; load ${T}8_load10 10; load ${T}8_load20 20; load ${T}8_load40 40
    app 12; load ${T}12_load40 40
    unserve ;;
  E)  # rerun of C's concurrent loads with ACCESS=nodeport (C's port-forward dropped rows): 8 workers, 20 and 40 at once
    serve E serve_tp.yaml "TP_UTIL=0.55" || { unserve; continue; }
    app 8; load E8_load20 20; load E8_load40 40
    unserve ;;
  D)
    serve D serve_tp.yaml "SPEC_NGRAM=4" || { unserve; serve Dnbi serve_tp.yaml "SPEC_NGRAM=4 BATCH_INVARIANT=0" || { unserve; continue; }; }
    app 8; load D_single 1 3; load D_load20 20
    unserve ;;
  esac
done
NAWAT_BACKEND=mac docker compose up -d api worker web > /dev/null 2>&1
log "done; app back on the Mac. Next: python3 prod/exp10_scale/report.py"
