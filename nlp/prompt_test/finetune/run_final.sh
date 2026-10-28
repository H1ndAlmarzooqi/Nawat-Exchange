#!/bin/bash
# Final comparison, run once (from the project folder): shared step 1, then today's setup and the challenger on N and G.
set -e
cd "$(dirname "$0")/../.."
P=".venv/bin/python prompt_test/finetune/final_compare.py"
L=prompt_test/finetune/improve/final
mkdir -p $L
for s in N G H; do [ -f $L/step1_$s.json ] || $P step1 $s >> $L/log_step1.txt 2>&1; done
for v in base moe; do for s in N G; do
  [ -f $L/raw_${v}_$s.json ] || $P run $v $s >> $L/log_${v}_$s.txt 2>&1
done; done
[ -f $L/raw_moe_H.json ] || $P run moe H >> $L/log_moe_H.txt 2>&1
$P report > $L/log_report.txt 2>&1
echo FINAL_DONE
