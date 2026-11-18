#!/bin/bash
# Run on the Mac from deploy/kai (campus network or VPN). Usage: ./start.sh [manifest]   (default serve_2gpu.yaml)
# Optional: EXTRA_ENV="BATCH_INVARIANT=0 STEP2_MODEL=..." adds env settings to the Job (see serve_kai.sh) without editing it.
# Copies the manifest and serve_kai.sh to the login node and the PVC, stores the vLLM API key from ~/.nawat/gpu_key
# as the Kubernetes secret nawat-serve-key (sent on stdin, never written to a file on the cluster), starts the Job,
# waits for its pod and port-forwards 18431/18432 to the login node's localhost. Stop everything: ./stop.sh
# ACCESS=nodeport: a NodePort Service (serve_svc.yaml) instead of kubectl port-forward (sturdier under load).
set -eu
cd "$(dirname "$0")"
M=${1:-serve_2gpu.yaml}
L="hind-almarzooqi@10.127.7.242"; K="-i $HOME/.ssh/nawat_cluster"
[ -s ~/.nawat/gpu_key ] || { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n' > ~/.nawat/gpu_key; chmod 600 ~/.nawat/gpu_key; }
ssh $K $L 'mkdir -p ~/serve'
if [ -n "${EXTRA_ENV:-}" ]; then  # copy of the manifest with the extra env lines after WHICH
  T=$(mktemp -d)/$(basename "$M")
  # an extra setting replaces the manifest's own line for that name (a duplicate env name: the later one wins)
  awk -v extra="$EXTRA_ENV" 'BEGIN {n=split(extra, kv, " "); for (i=1;i<=n;i++) set[substr(kv[i],1,index(kv[i],"=")-1)]=1}
    match($0, /- \{name: [A-Za-z0-9_]+,/) {k=substr($0, RSTART+9, RLENGTH-10); if ((k in set) && k != "WHICH") next}
    {print} /- \{name: WHICH,/ {match($0, /^ */); pad=substr($0, 1, RLENGTH);
    for (i=1;i<=n;i++) {k=substr(kv[i],1,index(kv[i],"=")-1); v=substr(kv[i],index(kv[i],"=")+1); printf "%s- {name: %s, value: \"%s\"}\n", pad, k, v}}' "$M" > "$T"
  M=$T
fi
scp -O $K "$M" serve_kai.sh $L:~/serve/
M=$(basename "$M")
ssh $K $L 'kubectl cp ~/serve/serve_kai.sh files:/work/serve/serve_kai.sh'
tr -d '\n' < ~/.nawat/gpu_key | ssh $K $L 'kubectl delete secret nawat-serve-key --ignore-not-found; kubectl create secret generic nawat-serve-key --from-file=key=/dev/stdin'
ssh $K $L "kubectl apply -f ~/serve/$M && for i in \$(seq 60); do kubectl get pods -l app=nawat-serve -o name | grep -q . && break; sleep 2; done && kubectl wait --for=condition=Ready pod -l app=nawat-serve --timeout=5m && kubectl get pods -l app=nawat-serve -o wide"
if [ "${ACCESS:-portforward}" = nodeport ]; then
  # NodePort Service: route.txt = "<node address> <step-1 port> <step-2 port>"; the Mac tunnels to those (run.sh)
  scp -O $K serve_svc.yaml $L:~/serve/
  ssh $K $L 'kubectl apply -f ~/serve/serve_svc.yaml >/dev/null &&
    N=$(kubectl get pod -l app=nawat-serve -o jsonpath="{.items[0].status.hostIP}") &&
    P1=$(kubectl get svc nawat-serve -o jsonpath="{.spec.ports[0].nodePort}") &&
    P2=$(kubectl get svc nawat-serve -o jsonpath="{.spec.ports[1].nodePort}") &&
    echo "$N $P1 $P2" > ~/serve/route.txt && cat ~/serve/route.txt'
  # no reachability check here: vLLM listens only ~5 min after the pod is Ready (a check now gets "refused");
  # run.sh's wait_servers checks through the tunnel
  echo "Mac tunnel: ssh -N -L 18431:<node>:<p1> -L 18432:<node>:<p2> $K $L   (values in ~/serve/route.txt)"
  exit 0
fi
for J in $(ssh $K $L 'kubectl get jobs -l app=nawat-serve -o name'); do
  P=$(ssh $K $L "kubectl get $J -o jsonpath='{.spec.template.spec.containers[0].ports[*].containerPort}'")
  ssh $K $L "nohup kubectl port-forward $J $(for p in $P; do printf '%s:%s ' $p $p; done) > ~/serve/pf_${J#job.batch/}.log 2>&1 & sleep 1"
done
echo "Servers need ~4-5 min after the pod is Ready (see the vLLM log under /work/serve/logs). Then, on the Mac:"
echo "  ssh -N -L 18431:localhost:18431 -L 18432:localhost:18432 $K $L"
echo "  cd ../.. && NAWAT_BACKEND=auto NAWAT_GPU_KEY=\$(cat ~/.nawat/gpu_key) docker compose up -d --build"
