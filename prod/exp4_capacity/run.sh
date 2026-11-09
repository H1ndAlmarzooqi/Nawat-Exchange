#!/bin/bash
# Experiment 4 (capacity) on ONE A100 80 GB of gpu-02. NOT RUN YET: needs Hind's go (shared node).
# Same models, prompts, step-1 cutoff 0.50 and batch-invariant mode as the shipped run-3 setup, so answers should not change.
# A: run-3 servers + new client (separate connection pools)    -> load 5, 10, 20 on B13
# B: step-2 server with --max-num-seqs 512 (run 3 hit the 256 cap at ~45% KV use) -> load 20, 40 + B13 twice (same answers?)
# Uses the exp3 package (exp3_pkg.tgz unpacked into /data/nawat/exp3) plus this folder's client.py copied to /data/nawat/exp3/client4.py. Run: nohup bash exp4/run.sh > exp4.log 2>&1 &
set -u
cd /data/nawat
export GPU=${GPU:-7}
# ports 8000/8001 are taken by another user's container on gpu-02, so use unusual ones
export P1=${P1:-18431} P2=${P2:-18432}
export NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
export HF_HOME=/data/nawat/hf HF_HUB_OFFLINE=1
export VLLM_KEY=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')
PY=/data/nawat/venv/bin/python
VLLM=/data/nawat/venv/bin/vllm
E=/data/nawat/exp3
R=$E/results
rm -rf $R; mkdir -p $R  # fresh results each run

used=$(nvidia-smi -i $GPU --query-gpu=memory.used --format=csv,noheader,nounits)
if [ "$used" -gt 2000 ]; then echo "GPU $GPU already has $used MiB in use by someone else. Stopping; nothing was started."; exit 1; fi
for p in $P1 $P2; do
  if ss -ltn | grep -q ":$p "; then echo "port $p is already in use by someone else. Stopping; nothing was started."; exit 1; fi
done

nvidia-smi -i $GPU --query-gpu=timestamp,utilization.gpu,memory.used --format=csv -l 2 > $R/gpu_trace.csv &
TRACE=$!
RANK=$($PY -c "import json; print(json.load(open('$E/step1-adapter/adapter_config.json'))['r'])")
MAXR=8; for x in 8 16 32 64 128 256; do if [ $x -ge $RANK ]; then MAXR=$x; break; fi; done

cleanup() {
  for p in 1 2; do [ -f $E/s$p.pid ] && kill $(cat $E/s$p.pid) 2>/dev/null; done
  kill $TRACE 2>/dev/null
  rm -rf $E/step1-adapter $E/data
  cd /data/nawat && tar czf exp4_results.tgz exp3/results exp4.log 2>/dev/null
  echo "private files deleted; results in /data/nawat/exp4_results.tgz"
}
trap cleanup EXIT

start1() {  # $1 = phase name, $2.. = extra flags
  local ph=$1; shift
  CUDA_VISIBLE_DEVICES=$GPU $VLLM serve Qwen/Qwen3-4B --served-model-name base4b \
    --enable-lora --lora-modules step1=$E/step1-adapter --max-lora-rank $MAXR \
    --max-model-len 8192 --gpu-memory-utilization 0.20 --port $P1 --api-key $VLLM_KEY "$@" \
    > $R/server1_$ph.log 2>&1 &
  echo $! > $E/s1.pid
}
start2() {  # $1 = phase name, $2.. = extra flags
  local ph=$1; shift
  CUDA_VISIBLE_DEVICES=$GPU $VLLM serve Qwen/Qwen3-30B-A3B-GPTQ-Int4 --served-model-name step2 \
    --max-model-len 8192 --gpu-memory-utilization 0.45 --port $P2 --api-key $VLLM_KEY "$@" \
    > $R/server2_$ph.log 2>&1 &
  echo $! > $E/s2.pid
}
wait_up() {  # $1 port, $2 label, $3 server number: waits up to 15 min, logs the cold-start time
  local t0=$(date +%s) pid=$(cat $E/s$3.pid)
  for i in $(seq 1 180); do
    # ready = OUR server answers with OUR key (another service on the port would not know the key)
    if curl -sf -H "Authorization: Bearer $VLLM_KEY" 127.0.0.1:$1/v1/models > /dev/null; then
      echo "$2 $(( $(date +%s) - t0 ))" >> $R/startup_seconds.txt; echo "$2 ready after $(( $(date +%s) - t0 )) s"; return 0; fi
    if ! kill -0 $pid 2>/dev/null; then echo "server $2 crashed while starting; last lines of its log:"; tail -n 25 $R/server$3_*.log | grep -v '^\s*\^' | tail -25; return 1; fi
    sleep 5
  done
  echo "server $2 on port $1 did not start; see its log in $R"; return 1
}
stop() {  # $1 = 1 or 2
  local p=$(cat $E/s$1.pid); kill $p 2>/dev/null
  for i in $(seq 1 60); do kill -0 $p 2>/dev/null || break; sleep 2; done
  rm -f $E/s$1.pid; sleep 5
}
C="$PY $E/client4.py"   # this folder's client.py, copied next to the exp3 data as client4.py
export VLLM_BATCH_INVARIANT=1
$PY - <<P
import json; p='$E/data/meta.json'; m=json.load(open(p)); m.setdefault('mac_threshold', m['threshold']); m['threshold']=0.5; json.dump(m, open(p,'w'), indent=1)
P

echo "== A: run-3 servers, new client $(date)"
start1 A --attention-backend FLASH_ATTN; wait_up $P1 step1_A 1 || exit 1
start2 A --attention-backend FLASH_ATTN; wait_up $P2 step2_A 2 || exit 1
$C --set b13 --mode batch --tag A_one --reps 2
$C --set b13 --mode batch --copies 5 --tag A_load5
$C --set b13 --mode batch --copies 10 --tag A_load10
$C --set b13 --mode batch --copies 20 --tag A_load20
stop 2

echo "== B: step 2 with max-num-seqs 512 $(date)"
start2 B --attention-backend FLASH_ATTN --max-num-seqs 512; wait_up $P2 step2_B 2 || exit 1
export S2_CONN=512
$C --set b13 --mode batch --tag B_one --reps 2
$C --set b13 --mode batch --copies 20 --tag B_load20
$C --set b13 --mode batch --copies 40 --tag B_load40
stop 2; stop 1
echo "EXP4_DONE $(date)"
