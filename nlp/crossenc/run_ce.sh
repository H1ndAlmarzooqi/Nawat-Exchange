#!/bin/bash
# Cross-encoder arm, end to end, from the project folder (~/Desktop/NLP/Project).
# Usage: bash crossenc/run_ce.sh <Qwen3-4B raw answers on B4/B7/B9> <Qwen3-30B-A3B raw answers on B4/B7/B9>
set -euo pipefail
Q4="prompted Qwen3-4B (frozen)=$1"
MOE="prompted Qwen3-30B-A3B (MoE)=$2"
[ -d .venv-ce ] || python3 -m venv .venv-ce
.venv-ce/bin/pip install -q torch transformers sentencepiece protobuf numpy
PY=.venv-ce/bin/python
$PY crossenc/cross_encoder.py grid --quick --base cross-encoder/ms-marco-MiniLM-L-6-v2 --out crossenc/quick   # code check, ~1 min
$PY crossenc/cross_encoder.py seeds --quick --out crossenc/quick
$PY crossenc/cross_encoder.py report --out crossenc/quick --compare "$Q4" --compare "$MOE" | tail -5
rm -rf crossenc/quick
$PY crossenc/cross_encoder.py grid  2>&1 | tee -a crossenc/log.txt
$PY crossenc/cross_encoder.py seeds 2>&1 | tee -a crossenc/log.txt
$PY crossenc/cross_encoder.py final 2>&1 | tee -a crossenc/log.txt
$PY crossenc/cross_encoder.py report --compare "$Q4" --compare "$MOE" 2>&1 | tee -a crossenc/log.txt
