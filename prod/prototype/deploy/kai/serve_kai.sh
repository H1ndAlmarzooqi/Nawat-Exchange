#!/bin/bash
# Runs inside the nawat-serve-1 / nawat-serve-2 KAI Jobs (serve.yaml). One vLLM server per pod, same flags as
# Experiment 3 run 3 (the shipping configuration): batch-invariant mode, FLASH_ATTN, max-model-len 8192.
#   WHICH=1: Qwen3-4B (served as base4b = v1 model) + step-1 LoRA adapter (served as step1), port 18431
#   WHICH=2: Qwen3-30B-A3B-GPTQ-Int4 (served as step2 = v2 step 2), port 18432
#   WHICH=tp: pod holds 2 GPUs; step 2 split across both (tensor parallelism, --tensor-parallel-size 2), step 1
#             shares the first card. Needs both cards clean; falls back to `pick` otherwise.
# Model-agnostic: STEP1_MODEL, STEP1_ADAPTER, STEP2_MODEL (and the served names the app calls: base4b, step1, step2)
# can be changed in the Job's env, e.g. to serve a fine-tuned step-2 model without editing this script.
# VLLM_KEY comes from the Kubernetes secret nawat-serve-key (never written to a file).
set -u
# keep a copy of the output on the PVC: a crashed pod's logs disappear when the Job gives up
mkdir -p /work/serve/logs; LOG=/work/serve/logs/server${WHICH}_$(date -u +%Y%m%dT%H%M%S).log
exec > >(tee -a "$LOG") 2>&1
export HF_HOME=/work/hf HF_HUB_OFFLINE=1 NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
export CUDA_DEVICE_ORDER=PCI_BUS_ID
# gpu-01's driver (535) is older than CUDA 12.8 in vLLM's PyTorch: use the forward-compat library (as in ~/ft2/kai/run_kai.sh)
DRV=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader -i 0 | cut -d. -f1)
if [ "${DRV:-999}" -lt 570 ] && [ -d /usr/local/cuda/compat/lib ]; then
  export LD_LIBRARY_PATH=/usr/local/cuda/compat/lib:${LD_LIBRARY_PATH:-}; echo "driver $DRV: using CUDA forward-compat library"
fi
nvidia-smi --query-gpu=index,uuid,name,driver_version,memory.used,memory.total --format=csv
VLLM=/work/venv_vllm/bin/vllm
UTIL=${UTIL:-0.85}
STEP1_MODEL=${STEP1_MODEL:-Qwen/Qwen3-4B}
STEP1_ADAPTER=${STEP1_ADAPTER:-/work/serve/step1-adapter}
STEP2_MODEL=${STEP2_MODEL:-Qwen/Qwen3-30B-A3B-GPTQ-Int4}
# SPEC_NGRAM=k: speculative-decoding probe for step 2 (n-gram prompt lookup, k draft tokens; no extra model).
# Measurement only, not the production setting (see prod/exp10_scale/RESULTS.md).
STEP2_EXTRA=()
[ -n "${SPEC_NGRAM:-}" ] && STEP2_EXTRA=(--speculative-config "{\"method\": \"ngram\", \"num_speculative_tokens\": $SPEC_NGRAM, \"prompt_lookup_max\": 4}")
# PREFIX_CACHE=0: both servers without prefix caching (Experiment 11 ablation only; production keeps it on).
PC=()
[ "${PREFIX_CACHE:-1}" = 0 ] && PC=(--no-enable-prefix-caching)
# batch-invariant mode keeps answers repeatable (Experiment 3). Set BATCH_INVARIANT=0 only if a setup refuses to start with it.
[ "${BATCH_INVARIANT:-1}" = 1 ] && export VLLM_BATCH_INVARIANT=1 || unset VLLM_BATCH_INVARIANT
echo "step 1: $STEP1_MODEL + $STEP1_ADAPTER | step 2: $STEP2_MODEL ${STEP2_EXTRA[*]:-} | batch-invariant ${VLLM_BATCH_INVARIANT:-off} | prefix caching ${PREFIX_CACHE:-1}"
s1() { $VLLM serve $STEP1_MODEL --served-model-name base4b \
    --enable-lora --lora-modules step1=$STEP1_ADAPTER --max-lora-rank 8 \
    --max-model-len 8192 --gpu-memory-utilization $1 --port 18431 --api-key "$VLLM_KEY" \
    --attention-backend FLASH_ATTN "${PC[@]}"; }
s2() { local u=$1; shift   # $1 = memory share, rest = extra flags (e.g. --tensor-parallel-size 2)
  $VLLM serve $STEP2_MODEL --served-model-name step2 \
    --max-model-len 8192 --gpu-memory-utilization $u --port 18432 --api-key "$VLLM_KEY" \
    --attention-backend FLASH_ATTN "${PC[@]}" "$@" "${STEP2_EXTRA[@]}"; }
wait_s2() {  # until step 2 answers (its memory is then taken), or stop if it crashed
  until curl -sf -H "Authorization: Bearer $VLLM_KEY" 127.0.0.1:18432/v1/models > /dev/null; do
    kill -0 $P2 2>/dev/null || { echo "step 2 crashed"; exit 1; }; sleep 5; done; }
clean_gpus() { nvidia-smi --query-gpu=index,memory.used --format=csv,noheader,nounits | awk -F', ' '$2 < 2000 {print $1}' | tr '\n' ' '; }
if [ "$WHICH" = tp ]; then
  CLEAN=$(clean_gpus); set -- $CLEAN; echo "clean GPUs: ${CLEAN:-none}"
  if [ $# -ge 2 ]; then
    # step 2 first: TP_UTIL of EACH card (default 0.60 = 24 GB per card, ~8 GB weights per card, the rest KV cache),
    # then step 1 on the first card (TP_UTIL1, default 0.30 = 12 GB). Card 1 then has ~10% spare.
    export CUDA_VISIBLE_DEVICES=$1,$2
    s2 ${TP_UTIL:-0.60} --tensor-parallel-size 2 & P2=$!
    wait_s2
    CUDA_VISIBLE_DEVICES=$1 s1 ${TP_UTIL1:-0.30} & P1=$!
    wait -n $P1 $P2; echo "a server exited"; kill $P1 $P2 2>/dev/null; exit 1
  fi
  echo "tensor parallelism needs 2 clean cards; falling back to pick"; WHICH=pick
fi
if [ "$WHICH" = pick ]; then
  # Pod holds 2 GPUs. On 9 Nov one card KAI hands out already had ~34 GB used outside the scheduler.
  # Use only cards with < 2 GB in use: two clean cards -> one server each (0.85); one clean card -> both on it.
  CLEAN=$(clean_gpus)
  set -- $CLEAN; echo "clean GPUs: ${CLEAN:-none}"
  [ $# -ge 1 ] || { echo "no clean GPU; stopping"; sleep 600; exit 1; }
  if [ $# -ge 2 ] && [ "${ONE_CARD:-0}" != 1 ]; then  # ONE_CARD=1: both on one card even if two are clean (Exp 9 setup)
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
    wait_s2
    s1 ${UTIL1:-0.35} & P1=$!
    wait -n $P1 $P2; echo "a server exited"; kill $P1 $P2 2>/dev/null; exit 1 ;;
esac
