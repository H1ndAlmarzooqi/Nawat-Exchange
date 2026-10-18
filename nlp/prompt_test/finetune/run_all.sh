#!/bin/bash
# Runs the whole experiment in order (from the project folder): train both adapters, dev runs F, G, E, report.
set -e
cd "$(dirname "$0")/../.."
P=".venv/bin/python prompt_test/finetune/ft.py"
L=prompt_test/finetune
$P train label > $L/log_train_label.txt 2>&1
$P train bearing > $L/log_train_bearing.txt 2>&1
$P run F > $L/log_F_dev100.txt 2>&1
$P run G > $L/log_G_dev100.txt 2>&1
$P run E > $L/log_E_dev100.txt 2>&1
$P report > $L/log_report.txt 2>&1
echo CHAIN_DONE
# follow-up: G's step-1 adapter collapsed to "no"; retrain balanced and rerun as G2
$P train bearing_bal > $L/log_train_bearing_bal.txt 2>&1
$P run G2 > $L/log_G2_dev100.txt 2>&1
$P report > $L/log_report.txt 2>&1
