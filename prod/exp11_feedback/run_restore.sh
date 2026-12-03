#!/bin/bash
# After Experiment 11: back to the normal serving setup (deploy/kai/start.sh serve_2gpu.yaml, port-forward on the
# login node, the Mac's own SSH tunnel loop unchanged, app backend auto). Run on the Mac with the VPN on.
set -u
cd "$(dirname "$0")/../prototype/deploy/kai"
L="hind-almarzooqi@10.127.7.242"; K="-i $HOME/.ssh/nawat_cluster"
log() { echo "$(date -u +%H:%M:%S) $*" | tee -a ../../../exp11_feedback/results/restore.log; }
ssh $K $L 'pkill -u $(id -u) -f "[t]cpfwd.py"'   # alone: the pattern must not match this command line
ssh $K $L 'rm -f ~/serve/tcpfwd.py ~/serve/fwd.log'
./stop.sh > /dev/null 2>&1; log "experiment servers stopped"; sleep 20
./start.sh serve_2gpu.yaml > /dev/null 2>&1 || { log "start.sh failed"; exit 1; }
POD=$(ssh $K $L 'kubectl get pod -l app=nawat-serve -o name | head -1')
# kubectl port-forward exits if a request arrives before vLLM listens (the app health-checks all the time):
# wait inside the pod until both servers answer, then (re)start the port-forward
for _ in $(seq 120); do
  ssh $K $L "kubectl exec $POD -- bash -c 'curl -s -o /dev/null -w %{http_code} 127.0.0.1:18431/v1/models; echo; curl -s -o /dev/null -w %{http_code} 127.0.0.1:18432/v1/models'" 2>/dev/null \
    | grep -c 401 | grep -q 2 && break   # 401 without the key = listening
  sleep 10
done
ssh $K $L 'pkill -u $(id -u) -f "kubectl [p]ort-forward job(\.batch)?/nawat-serve"; J=$(kubectl get jobs -l app=nawat-serve -o name | head -1);
  nohup kubectl port-forward $J 18431:18431 18432:18432 > ~/serve/pf_${J#job.batch/}.log 2>&1 < /dev/null & sleep 2'
ssh $K $L "kubectl logs $POD --tail=-1 2>&1 | grep -v -i 'api_key\|api-key' | grep -E 'clean GPUs|KV cache size'" | tee -a ../../../exp11_feedback/results/restore.log
for _ in $(seq 30); do
  curl -sf -m 10 -H "Authorization: Bearer $(cat ~/.nawat/gpu_key)" localhost:18432/v1/models > /dev/null && { log "normal serving back: GPU answers through the Mac tunnel"; exit 0; }
  sleep 10
done
log "GPU not answering through the Mac tunnel yet"
