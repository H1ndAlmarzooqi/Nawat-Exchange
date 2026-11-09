#!/bin/bash
# Runs inside the nawat-serve-1 / nawat-serve-2 KAI Jobs (serve.yaml). One vLLM server per pod, same flags as
# Experiment 3 run 3 (the shipping configuration): batch-invariant mode, FLASH_ATTN, max-model-len 8192.
#   WHICH=1: Qwen3-4B (served as base4b = v1 model) + step-1 LoRA adapter (served as step1), port 18431
#   WHICH=2: Qwen3-30B-A3B-GPTQ-Int4 (served as step2 = v2 step 2), port 18432
# VLLM_KEY comes from the Kubernetes secret nawat-serve-key (never written to a file).
set -u
# keep a copy of the output on the PVC: a crashed pod's logs disappear when the Job gives up
mkdir -p /work/serve/logs; LOG=/work/serve/logs/server${WHICH}_$(date -u +%Y%m%dT%H%M%S).log
exec > >(tee -a "$LOG") 2>&1
export HF_HOME=/work/hf HF_HUB_OFFLINE=1 NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
export VLLM_BATCH_INVARIANT=1 CUDA_DEVICE_ORDER=PCI_BUS_ID
# gpu-01's driver (535) is older than CUDA 12.8 in vLLM's PyTorch: use the forward-compat library (as in ~/ft2/kai/run_kai.sh)
DRV=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader -i 0 | cut -d. -f1)
if [ "${DRV:-999}" -lt 570 ] && [ -d /usr/local/cuda/compat/lib ]; then
  export LD_LIBRARY_PATH=/usr/local/cuda/compat/lib:${LD_LIBRARY_PATH:-}; echo "driver $DRV: using CUDA forward-compat library"
fi
nvidia-smi --query-gpu=index,uuid,name,driver_version,memory.used,memory.total --format=csv
VLLM=/work/venv_vllm/bin/vllm
UTIL=${UTIL:-0.85}
s1() { $VLLM serve Qwen/Qwen3-4B --served-model-name base4b \
    --enable-lora --lora-modules step1=/work/serve/step1-adapter --max-lora-rank 8 \
    --max-model-len 8192 --gpu-memory-utilization $1 --port 18431 --api-key "$VLLM_KEY" \
    --attention-backend FLASH_ATTN; }
s2() { $VLLM serve Qwen/Qwen3-30B-A3B-GPTQ-Int4 --served-model-name step2 \
    --max-model-len 8192 --gpu-memory-utilization $1 --port 18432 --api-key "$VLLM_KEY" \
    --attention-backend FLASH_ATTN; }
if [ "$WHICH" = pick ]; then
  # Pod holds 2 GPUs. On 9 Nov one card KAI hands out already had ~34 GB used outside the scheduler.
  # Use only cards with < 2 GB in use: two clean cards -> one server each (0.85); one clean card -> both on it.
  CLEAN=$(nvidia-smi --query-gpu=index,memory.used --format=csv,noheader,nounits | awk -F', ' '$2 < 2000 {print $1}' | tr '\n' ' ')
  set -- $CLEAN; echo "clean GPUs: ${CLEAN:-none}"
  [ $# -ge 1 ] || { echo "no clean GPU; stopping"; sleep 600; exit 1; }
  if [ $# -ge 2 ]; then
    CUDA_VISIBLE_DEVICES=$2 s2 0.85 & P2=$!; CUDA_VISIBLE_DEVICES=$1 s1 0.85 & P1=$!
  else
    export CUDA_VISIBLE_DEVICES=$1; WHICH=both
  fi
fi
case "$WHICH" in
  pick) wait -n $P1 $P2; echo "a server exited"; kill $P1 $P2 2>/dev/null; exit 1 ;;
  1) s1 $UTIL ;;
  2) s2 $UTIL ;;
  both)  # one 40 GB card: step 2 first (0.55), then step 1 (0.35) once step 2 has taken its memory
    s2 ${UTIL2:-0.55} & P2=$!
    until curl -sf -H "Authorization: Bearer $VLLM_KEY" 127.0.0.1:18432/v1/models > /dev/null; do
      kill -0 $P2 2>/dev/null || { echo "step 2 crashed"; exit 1; }; sleep 5; done
    s1 ${UTIL1:-0.35} & P1=$!
    wait -n $P1 $P2; echo "a server exited"; kill $P1 $P2 2>/dev/null; exit 1 ;;
esac
