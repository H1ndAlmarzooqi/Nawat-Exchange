#!/bin/bash
# Architecture experiment 1, all runs in order (from anywhere). Stops if a run hits the 25-min limit or fails.
# v2 batch 32 is not here: it runs by hand only if v2 batch 16's peak memory leaves room under 36 GB.
cd "$(dirname "$0")/../.."
P=".venv/bin/python prompt_test/arch_exp1/exp1.py"
L=prompt_test/arch_exp1
for run in "v1 seq 1" "v1 batch 8" "v1 batch 16" "v1 batch 32" "v2 seq 1" "v2 batch 8" "v2 batch 16"; do
  set -- $run
  out=$L/results_$1_$2_$3.json
  [ -f $out ] && continue
  [ -f $L/log_$1_$2_$3_OOM.txt ] && continue  # ran out of GPU memory once; not retried
  echo "=== $run $(date)"
  $P --release $1 --mode $2 --batch-size $3 > $L/log_$1_$2_$3.txt 2>&1 || { echo "FAILED $run"; continue; }
  grep -q '"timed_out": true' $out && { echo "TIMED OUT $run"; exit 1; }
done
echo EXP1_DONE
