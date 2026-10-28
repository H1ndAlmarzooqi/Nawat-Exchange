#!/bin/bash
# Improvement round (from the project folder): fold adapters, step 1, then each variant on every fold.
set -e
cd "$(dirname "$0")/../.."
P=".venv/bin/python prompt_test/finetune/improve.py"
L=prompt_test/finetune/improve
mkdir -p $L
[ -f $L/folds.json ] || $P prep > $L/log_prep.txt 2>&1
for f in F2 F3; do
  [ -f $L/$f/adapters_bearing_bal/train_summary.json ] || $P train $f > $L/log_train_$f.txt 2>&1
done
for f in F1 F2 F3; do
  [ -f $L/$f/step1.json ] || $P step1 $f >> $L/log_step1.txt 2>&1
done
for v in base rel moe vote3; do
  for f in F1 F2 F3; do
    [ -f $L/$f/raw_$v.json ] || $P run $v $f >> $L/log_$v.txt 2>&1
  done
  $P report > $L/log_report.txt 2>&1
done
echo IMPROVE_DONE
