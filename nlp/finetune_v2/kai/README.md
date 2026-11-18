# Fine-tuning v2 on gpu-01 (KAI scheduler, your own account)

Why this way: on gpu-01 only half a GPU (20 GB) is guaranteed to you; training needs ~28 GB, so it runs on a
**borrowed whole GPU**. The scheduler may take a borrowed GPU back. The Job then restarts by itself and training
continues from its last checkpoint (every 20 min), so at most ~20 min of work is lost. Never run this as root.

Everything below uses your account: `ssh hind-almarzooqi@10.127.7.242` (campus network or VPN).

## Once: copy files and set up (~1 h, mostly downloads; no GPU used)
On the Mac, from the project folder:

    scp -r prompt_test/finetune/ft2 hind-almarzooqi@10.127.7.242:~/ft2

On the login node:

    cd ~/ft2/kai
    kubectl apply -f pvc.yaml -f files.yaml
    kubectl wait --for=condition=Ready pod/files --timeout=15m
    kubectl cp ~/ft2 files:/work/ft2
    kubectl exec files -- bash -c "nohup bash /work/ft2/kai/setup.sh > /work/setup.log 2>&1 &"
    kubectl exec files -- tail -5 /work/setup.log      # repeat until it says SETUP_DONE

## Smoke test (~20-30 min on one GPU)
Checks training, stop-and-resume, and vLLM with the adapter on a 40 GB card.

    kubectl apply -f job_smoke.yaml
    kubectl logs -f job/nawat-ft-smoke                 # ends with SMOKE_DONE
    kubectl delete job nawat-ft-smoke

## Full run (1 round, one GPU, F1 then F2 then F3, then evaluation)

    kubectl apply -f job_full.yaml
    kubectl logs job/nawat-ft --tail=20                # progress; ends with FT_DONE
    kubectl get pods                                   # Pending = waiting for a free GPU; Running = working

You can disconnect: the Job runs on gpu-01 without your Mac.

## Results back to the Mac

    kubectl cp files:/work/ft_results.tgz ~/ft_results.tgz      # on the login node
    scp hind-almarzooqi@10.127.7.242:~/ft_results.tgz prompt_test/finetune/ft2/   # on the Mac
    .venv/bin/python prompt_test/finetune/ft2/score_ft.py

Clean up afterwards: `kubectl delete job nawat-ft; kubectl delete pod files` (keep the `work` disk until we're done
with the model, then `kubectl delete pvc work`).
