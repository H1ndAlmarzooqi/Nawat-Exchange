#!/bin/bash
# Returns the borrowed GPUs: stops your port-forwards, deletes the serve Jobs, the key secret and the vLLM logs
# (vLLM prints the API key in its startup log). Keeps the PVC. Then set the portal back to NAWAT_BACKEND=mac.
L="hind-almarzooqi@10.127.7.242"; K="-i $HOME/.ssh/nawat_cluster"
ssh $K $L 'pkill -u $(id -u) -x kubectl; kubectl delete job -l app=nawat-serve --ignore-not-found; kubectl delete secret nawat-serve-key --ignore-not-found; kubectl exec files -- rm -rf /work/serve/logs; kubectl get pods'
pkill -f "ssh -N -L 18431:localhost:18431" || true
