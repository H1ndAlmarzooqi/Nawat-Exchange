#!/bin/bash
# Experiment 11 (a): the ablation A-E on 2 borrowed A100 40 GB cards on gpu-01. Run on the Mac (VPN on):
#     bash prod/exp11_feedback/run_ablation.sh            all three server starts (~1.5 h)
#     bash prod/exp11_feedback/run_ablation.sh S2         only some
# S1  serve_2gpu.yaml, PREFIX_CACHE=0   (step 2 on a card of its own, no prefix cache)  -> setups A, B
# S2  serve_2gpu.yaml                   (same, prefix cache on)                          -> setups C, D
# S3  serve_tp.yaml, TP_UTIL=0.55       (step 2 over both cards, the deployed setup)     -> setup E
# For each: stop.sh, start.sh, stop the port-forward so the app's users cannot reach these servers during the
# measurement (the app falls back to the Mac), copy the bundle into the pod, run ablation.py there, fetch results.
# The servers of the last start are left running (the app runs, 3b and 3c, use S3).
set -u
cd "$(dirname "$0")"
L="hind-almarzooqi@10.127.7.242"; K="-i $HOME/.ssh/nawat_cluster"
OUT=results/ablation; mkdir -p "$OUT"
STARTS=${*:-S1 S2 S3}
# GPUS=3: ask KAI for 3 cards. On 3 Dec it kept handing us gpu-01's card with ~33.7 GB in use outside the scheduler
# as one of 2; serve_kai.sh uses only clean cards, so with 3 the pod still gets 2 clean ones (the third stays idle).
GPUS=${GPUS:-2}
man() {  # the manifest, or a copy with nvidia.com/gpu: $GPUS (same file name, so start.sh applies it the same way)
  [ "$GPUS" = 2 ] && { echo "$1"; return; }
  local d; d=$(mktemp -d); sed "s/nvidia.com\/gpu: 2/nvidia.com\/gpu: $GPUS/" "$P/deploy/kai/$1" > "$d/$1"; echo "$d/$1"
}
log() { echo "$(date -u +%H:%M:%S) $*" | tee -a "$OUT/mac.log"; }

B=$(mktemp -d); P=../prototype
cp -r $P/api $P/data "$B/" && rm -rf "$B/api/tests" "$B/data/replay" && find "$B" -name __pycache__ -prune -exec rm -rf {} +
cp ablation.py ../exp10_scale/incluster/replay_load.py ../exp10_scale/incluster/b13_rows.json ../exp10_scale/vllm_metrics.py "$B/"
TGZ=$(mktemp -d)/abl.tgz; COPYFILE_DISABLE=1 tar --no-xattrs -czf "$TGZ" -C "$B" . && rm -rf "$B"
ssh $K $L 'mkdir -p ~/abl' && scp -O -q $K "$TGZ" "$L:abl/abl.tgz"

for S in $STARTS; do
  case $S in
    S1) M=serve_2gpu.yaml; ENV="PREFIX_CACHE=0"; SETUPS="A B"; DESC="pick (one model per clean card), prefix caching off" ;;
    S2) M=serve_2gpu.yaml; ENV=""; SETUPS="C D"; DESC="pick (one model per clean card), prefix caching on" ;;
    S3) M=serve_tp.yaml; ENV="TP_UTIL=0.55"; SETUPS="E"; DESC="tp (step 2 over 2 cards), prefix caching on" ;;
  esac
  if [ "${RESUME:-0}" = 1 ]; then  # the pod of this start is already running ablation.py: only follow and fetch
    RESUME=0; POD=$(ssh $K $L 'kubectl get pod -l app=nawat-serve -o name | head -1 | cut -d/ -f2'); log "$S: following $POD"
  else
  log "$S: stopping the current servers, starting $M ${ENV:+($ENV)}, $GPUS cards requested"
  (cd $P/deploy/kai && ./stop.sh) >> "$OUT/stop.log" 2>&1
  sleep 20
  MF=$(man $M); (cd $P/deploy/kai && EXTRA_ENV="$ENV" ./start.sh "$MF") > "$OUT/start_$S.log" 2>&1 || { log "$S: start.sh failed"; continue; }
  ssh $K $L 'pkill -u $(id -u) -f "kubectl [p]ort-forward job(\.batch)?/nawat-serve"' || true
  POD=$(ssh $K $L 'kubectl get pod -l app=nawat-serve -o name | head -1 | cut -d/ -f2')
  log "$S: pod $POD; copying the bundle and starting ablation.py $SETUPS"
  ssh $K $L "kubectl exec $POD -- bash -c 'rm -rf /tmp/abl && mkdir -p /tmp/abl' && kubectl cp ~/abl/abl.tgz $POD:/tmp/abl/b.tgz \
    && kubectl exec $POD -- bash -c 'cd /tmp/abl && tar xzf b.tgz && rm b.tgz && { nohup /work/venv_vllm/bin/python ablation.py --out /tmp/abl/results --reps 3 --server \"$S: $DESC\" $SETUPS > /tmp/abl/out.log 2>&1 < /dev/null & }' < /dev/null > /dev/null 2>&1"
  fi
  for _ in $(seq 360); do  # up to 2 h
    sleep 20
    L1=$(ssh $K $L "kubectl exec $POD -- tail -1 /tmp/abl/results/ablation.log" 2>/dev/null)
    [ -n "$L1" ] && [ "$L1" != "${LAST:-}" ] && { log "$S: $L1"; LAST=$L1; }
    echo "$L1" | grep -qE ' done$| stopping$' && break
    ssh $K $L "kubectl get pod $POD" > /dev/null 2>&1 || { log "$S: pod gone (preempted?)"; break; }
  done
  ssh $K $L "kubectl logs $POD --tail=-1 2>&1 | grep -v -i 'api_key\|api-key' | grep -E 'clean GPUs|tensor parallelism|batch-invariant|step 1:|KV cache size|Maximum concurrency|NVIDIA A100|crashed|exited'" > "$OUT/serverinfo_$S.txt"
  mkdir -p "$OUT/$S"
  ssh $K $L "kubectl exec $POD -- bash -c 'cd /tmp/abl && tar czf - results out.log'" | tar xzf - -C "$OUT/$S" 2>/dev/null
  log "$S: results in $OUT/$S"
done
ssh $K $L 'rm -rf ~/abl'
log "ablation done"
