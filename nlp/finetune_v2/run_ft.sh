#!/bin/bash
# Fine-tune v2 step 2 (QLoRA) and compare with today's v2 on the training folds, on gpu-02. From /data/nawat:
#   SMOKE=1 nohup bash ft/run_ft.sh > ft_smoke.log 2>&1 &     # ~20-30 min: setup, 3 training steps, adapter loads in vLLM
#   GPUS="5 6 7" nohup bash ft/run_ft.sh > ft.log 2>&1 &      # full: one fold per GPU in parallel (2 GPUs: F1+F2, then F3; 1 GPU: one after another)
#   EPOCHS=1 halves the training time
#   UTIL=0.85 for the eval server on a 40 GB card (gpu-01); 0.60 is for 80 GB cards
# Only GPUs with nothing running on them are used. Training and serving never share a GPU with anyone else.
set -u
cd /data/nawat
export GPUS=${GPUS:-7} SMOKE=${SMOKE:-0} EPOCHS=${EPOCHS:-2}
export P2=${P2:-18432}
export NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
export HF_HOME=/data/nawat/hf
export VLLM_KEY=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')
VPY=/data/nawat/venv/bin/python; VLLM=/data/nawat/venv/bin/vllm
FPY=/data/nawat/venv_ft/bin/python
E=/data/nawat/ft; R=$E/results; A=$E/adapters
mkdir -p $R $A

for g in $GPUS; do
  used=$(nvidia-smi -i $g --query-gpu=memory.used --format=csv,noheader,nounits)
  if [ "$used" -gt 2000 ]; then echo "GPU $g already has $used MiB in use by someone else. Stopping; nothing was started."; exit 1; fi
done
if ss -ltn | grep -q ":$P2 "; then echo "port $P2 in use. Stopping."; exit 1; fi
G0=$(echo $GPUS | cut -d' ' -f1)

echo "== setup $(date)"
if [ ! -x $FPY ]; then
  $VPY -m venv /data/nawat/venv_ft || exit 1
  # reuse torch/transformers from the vLLM venv; only peft/bitsandbytes/accelerate are installed into venv_ft
  SP=$($VPY -c "import site; print(site.getsitepackages()[0])")
  echo "$SP" > $($FPY -c "import site; print(site.getsitepackages()[0])")/vllm_venv.pth
  $FPY -m pip install -q peft bitsandbytes accelerate || exit 1
fi
$FPY -c "import torch, transformers, peft, bitsandbytes; print('torch', torch.__version__, 'transformers', transformers.__version__, 'peft', peft.__version__, 'bnb', bitsandbytes.__version__)" || exit 1
HF_HUB_OFFLINE=0 $VPY -c "
from huggingface_hub import snapshot_download as s
for m in ('Qwen/Qwen3-30B-A3B', 'Qwen/Qwen3-30B-A3B-GPTQ-Int4'): print(m, s(m))" || exit 1
export HF_HUB_OFFLINE=1

train() {  # $1 fold, $2 gpu, $3 extra args
  CUDA_VISIBLE_DEVICES=$2 $FPY $E/train_lora.py --data $E/data/train_$1.jsonl --out $A/$1 --epochs $EPOCHS $3 > $R/train_$1.log 2>&1
  echo "train $1 on GPU $2 exit $? $(tail -n 1 $R/train_$1.log)"
}
serve() {  # $1 = lora modules string, $2 = phase
  CUDA_VISIBLE_DEVICES=$G0 VLLM_BATCH_INVARIANT=1 $VLLM serve Qwen/Qwen3-30B-A3B-GPTQ-Int4 --served-model-name step2 \
    --enable-lora --max-lora-rank 16 --max-loras 3 --lora-modules $1 \
    --max-model-len 8192 --gpu-memory-utilization ${UTIL:-0.60} --port $P2 --api-key $VLLM_KEY --attention-backend FLASH_ATTN \
    > $R/server_$2.log 2>&1 &
  echo $! > $E/s.pid
  for i in $(seq 1 180); do
    curl -sf -H "Authorization: Bearer $VLLM_KEY" 127.0.0.1:$P2/v1/models > /dev/null && { echo "server up ($2)"; return 0; }
    kill -0 $(cat $E/s.pid) 2>/dev/null || { echo "server crashed ($2):"; grep -iE "error|lora" $R/server_$2.log | tail -20; return 1; }
    sleep 5
  done; return 1
}
stop() { kill $(cat $E/s.pid) 2>/dev/null; sleep 20; }
cleanup() {
  [ -f $E/s.pid ] && kill $(cat $E/s.pid) 2>/dev/null
  cd /data/nawat && tar czf ft_results.tgz ft/results ft/adapters ft_*.log 2>/dev/null
  echo "results + adapters in /data/nawat/ft_results.tgz"
}
trap cleanup EXIT

if [ "$SMOKE" = "1" ]; then
  echo "== smoke $(date)"
  train F1 $G0 "--max_steps 3 --accum 2"
  serve "ftF1=$A/F1" smoke || exit 1
  head -n 5 $E/data/eval_F1.jsonl > $E/data/eval_SMOKE.jsonl
  CUDA_VISIBLE_DEVICES=$G0 $VPY $E/eval_client.py --fold SMOKE --model ftF1 --tag smoke_ft
  $VPY $E/eval_client.py --fold SMOKE --model step2 --tag smoke_ctl
  stop
  grep -E "start:|step |saved" $R/train_F1.log | tail -5
  echo "SMOKE_DONE $(date)"; exit 0
fi

echo "== training $(date)"
set -- $GPUS
if [ $# -ge 3 ]; then
  train F1 $1 "" & train F2 $2 "" & train F3 $3 "" & wait
elif [ $# -eq 2 ]; then
  train F1 $1 "" & train F2 $2 "" & wait
  train F3 $1 ""
else
  for F in F1 F2 F3; do train $F $G0 ""; done
fi
for F in F1 F2 F3; do [ -f $A/$F/adapter_config.json ] || { echo "adapter $F missing; stopping"; exit 1; }; done

echo "== evaluation $(date)"
serve "ftF1=$A/F1 ftF2=$A/F2 ftF3=$A/F3" eval || exit 1
for F in F1 F2 F3; do
  $VPY $E/eval_client.py --fold $F --model step2 --tag ctl_$F
  $VPY $E/eval_client.py --fold $F --model ft$F --tag ft_$F
done
stop
rm -rf $E/data
echo "FT_DONE $(date)"
