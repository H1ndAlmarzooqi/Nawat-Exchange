#!/bin/bash
# Fair-test round (from the project folder): train 3 adapters on 7 briefs, score 5 setups on 3 unseen briefs.
set -e
cd "$(dirname "$0")/../.."
P=".venv/bin/python prompt_test/finetune/fair.py"
L=prompt_test/finetune/fair
for k in label bearing_bal label_rag; do
  [ -f $L/adapters_$k/train_summary.json ] || $P train $k > $L/log_train_$k.txt 2>&1
done
for s in F G2 H0 H D J I I2; do
  [ -f $L/raw_$s.json ] || $P run $s >> $L/log_$s.txt 2>&1
  $P report > $L/log_report.txt 2>&1
done
echo FAIR_DONE
