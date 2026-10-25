#!/bin/sh
# Runs every setting in order; results in results/*.json and run_all.log
set -e
cd "$(dirname "$0")"
mkdir -p results
PY=.venv/bin/python
$PY run_exp.py --scenario crash --trials 30 --lease 6  --renew 2  --seed 1 --out results/crash_scaled.json
$PY run_exp.py --scenario stall --trials 20 --lease 6  --renew 2  --seed 2 --out results/stall_scaled.json
$PY run_exp.py --scenario naive --trials 10 --lease 6  --renew 2  --seed 3 --out results/naive_scaled.json
$PY run_exp.py --scenario crash --trials 5  --lease 60 --renew 20 --seed 4 --out results/crash_production.json
