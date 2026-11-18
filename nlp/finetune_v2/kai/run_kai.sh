#!/bin/bash
# Runs inside the KAI Job (job_smoke.yaml / job_full.yaml). Safe to restart: finished folds and evaluations are skipped,
# an unfinished fold continues from its checkpoint.
set -u
MODE=${MODE:-full}; EPOCHS=${EPOCHS:-1}; UTIL=${UTIL:-0.85}
export HF_HOME=/work/hf HF_HUB_OFFLINE=1 NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1
export P2=18432 VLLM_KEY=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')
# gpu-01's driver (535) is older than the CUDA 12.8 in the container and in vLLM's PyTorch: use NVIDIA's
# forward-compatibility library (works on A100). Only when the driver is older than 570.
DRV=$(nvidia-smi --query-gpu=driver_version --format=csv,noheader -i 0 | cut -d. -f1)
if [ "${DRV:-999}" -lt 570 ] && [ -d /usr/local/cuda/compat/lib ]; then
  case ":${LD_LIBRARY_PATH:-}:" in *":/usr/local/cuda/compat/lib:"*) ;; *) export LD_LIBRARY_PATH=/usr/local/cuda/compat/lib:${LD_LIBRARY_PATH:-};; esac
  echo "driver $DRV: using CUDA forward-compat library"
fi
TPY=/work/venv_train/bin/python; VPY=/work/venv_vllm/bin/python; VLLM=/work/venv_vllm/bin/vllm
E=/work/ft; R=$E/results; A=$E/adapters
[ "$MODE" = smoke ] && A=$E/adapters_smoke
mkdir -p $R $A
echo "== $MODE start $(date) on $(hostname)"; nvidia-smi --query-gpu=name,driver_version,memory.used,memory.total --format=csv
$VPY -c "import torch; import sys; print('vLLM torch', torch.__version__, 'cuda ok', torch.cuda.is_available()); sys.exit(0 if torch.cuda.is_available() else 1)" || exit 1
$TPY -c "import torch; import sys; print('training torch', torch.__version__, 'cuda ok', torch.cuda.is_available()); sys.exit(0 if torch.cuda.is_available() else 1)" || exit 1

serve() {  # $1 lora modules
  SLOG=$R/server_${MODE}_$(echo ${FOLDS:-x} | tr " " _).log
  $VLLM serve Qwen/Qwen3-30B-A3B-GPTQ-Int4 --served-model-name step2 --enable-lora --max-lora-rank 16 --max-loras 3 \
    --lora-modules $1 --max-model-len 8192 --gpu-memory-utilization $UTIL --port $P2 --api-key $VLLM_KEY \
    > $SLOG 2>&1 &
  SPID=$!
  for i in $(seq 1 240); do
    curl -sf -H "Authorization: Bearer $VLLM_KEY" 127.0.0.1:$P2/v1/models > /dev/null && { echo "server up"; return 0; }
    kill -0 $SPID 2>/dev/null || { echo "server crashed:"; tail -30 $SLOG; return 1; }
    sleep 5
  done; return 1
}

if [ "$MODE" = smoke ]; then
  rm -rf $A/F1
  echo "== smoke 1/3: 2 training steps, then a simulated stop"
  $TPY $E/train_lora.py --data $E/data/train_F1.jsonl --out $A/F1 --epochs 1 --max_steps 3 --accum 2 --ckpt_minutes 0 --stop_after 2 > $R/smoke_train.log 2>&1
  echo "exit $? (3 = simulated stop, expected)"; grep -E "start:|step |checkpoint|stopping" $R/smoke_train.log
  echo "== smoke 2/3: restart, should resume at step 2 and finish"
  $TPY $E/train_lora.py --data $E/data/train_F1.jsonl --out $A/F1 --epochs 1 --max_steps 3 --accum 2 --ckpt_minutes 0 >> $R/smoke_train.log 2>&1 || { echo "training failed:"; tail -30 $R/smoke_train.log; exit 1; }
  grep -E "resumed|step 3|saved|peak" $R/smoke_train.log | tail -4
  echo "== smoke 3/3: vLLM with the adapter on this 40 GB card"
  head -n 5 $E/data/eval_F1.jsonl > $E/data/eval_SMOKE.jsonl
  serve "ftF1=$A/F1" || exit 1
  $VPY $E/eval_client.py --fold SMOKE --model ftF1 --tag smoke_ft && $VPY $E/eval_client.py --fold SMOKE --model step2 --tag smoke_ctl || exit 1
  kill $SPID; echo "SMOKE_DONE $(date)"; exit 0
fi

# FOLDS picks the adapters this Job trains (one Job per fold lets 4 borrowed GPUs work side by side).
# A fold with an eval_<F>.jsonl is then scored (v2 control and adapter, same rows, same GPU); ALL has none (final adapter).
FOLDS=${FOLDS:-F1 F2 F3}
if [ "$MODE" = full ]; then
  for F in $FOLDS; do
    echo "== train $F $(date)"
    $TPY $E/train_lora.py --data $E/data/train_$F.jsonl --out $A/$F --epochs $EPOCHS >> $R/train_$F.log 2>&1 || { echo "train $F failed:"; tail -20 $R/train_$F.log; exit 1; }
    tail -n 1 $R/train_$F.log
  done
  EV=""; for F in $FOLDS; do [ -f $E/data/eval_$F.jsonl ] && EV="$EV $F"; done
  if [ -n "$EV" ]; then
    echo "== evaluation$EV $(date)"
    serve "$(for F in $EV; do printf 'ft%s=%s/%s ' $F $A $F; done)" || exit 1
    for F in $EV; do
      [ -f $R/ctl_$F.json ] || $VPY $E/eval_client.py --fold $F --model step2 --tag ctl_$F || exit 1
      [ -f $R/ft_$F.json ] || $VPY $E/eval_client.py --fold $F --model ft$F --tag ft_$F || exit 1
    done
    kill $SPID
  fi
  echo "FT_DONE $FOLDS $(date)"; exit 0
fi

if [ "$MODE" = final ]; then
  # Run ONCE: the final adapter (ALL) and v2 answer the fresh set N4-N6 and the 453-row gate, same server, same step-1 rows.
  [ -f $A/ALL/train_log.json ] || { echo "final adapter missing"; exit 1; }
  echo "== final test $(date)"
  serve "ftALL=$A/ALL" || exit 1
  [ -f $R/final_ctl.json ] || $VPY $E/eval_client.py --fold TEST --model step2 --tag final_ctl || exit 1
  [ -f $R/final_ft.json ] || $VPY $E/eval_client.py --fold TEST --model ftALL --tag final_ft || exit 1
  kill $SPID
  tar czf /work/ft_results.tgz -C /work ft/results
  echo "FINAL_DONE $(date): /work/ft_results.tgz"; exit 0
fi
echo "unknown MODE $MODE"; exit 1
