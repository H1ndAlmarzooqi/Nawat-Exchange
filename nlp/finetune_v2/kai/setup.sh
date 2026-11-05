#!/bin/bash
# Run once inside the 'files' pod (no GPU). Takes ~30-60 min, mostly model downloads (~74 GB).
#   kubectl exec files -- bash -c "nohup bash /work/ft2/kai/setup.sh > /work/setup.log 2>&1 &"
#   kubectl exec files -- tail -5 /work/setup.log        (ends with SETUP_DONE)
set -eu
export PIP_CONFIG_FILE=/dev/null   # the image points pip at pypi.ngc.nvidia.com, which does not resolve from gpu-01
cd /work
echo "== package $(date)"
rm -rf /work/ft
tar xzf /work/ft2/ft_pkg.tgz -C /work                       # -> /work/ft/data/*.jsonl, old scripts
cp /work/ft2/train_lora.py /work/ft2/eval_client.py /work/ft/  # newest scripts (save/resume)
rm -rf /work/ft/kai && cp -r /work/ft2/kai /work/ft/kai
ls /work/ft/data
echo "== training environment (uses the container's PyTorch) $(date)"
[ -x /work/venv_train/bin/python ] || python -m venv --without-pip --system-site-packages /work/venv_train
python -m pip --python /work/venv_train/bin/python install -q --no-cache-dir \
  "transformers==4.57.6" "peft==0.21.2" "bitsandbytes==0.50.2" accelerate
/work/venv_train/bin/python -c "import torch, transformers, peft, bitsandbytes; print('torch', torch.__version__, 'transformers', transformers.__version__, 'peft', peft.__version__, 'bnb', bitsandbytes.__version__)"
echo "== vLLM environment (same version as gpu-02) $(date)"
[ -x /work/venv_vllm/bin/python ] || python -m venv --without-pip /work/venv_vllm
python -m pip --python /work/venv_vllm/bin/python install -q --no-cache-dir "vllm==0.13.0" httpx
/work/venv_vllm/bin/python -c "import vllm; print('vllm', vllm.__version__)"
echo "== models $(date)"
HF_HOME=/work/hf /work/venv_vllm/bin/python -c "
from huggingface_hub import snapshot_download as s
for m in ('Qwen/Qwen3-30B-A3B', 'Qwen/Qwen3-30B-A3B-GPTQ-Int4'): print(m, s(m))"
df -h /work | tail -1
echo "SETUP_DONE $(date)"
