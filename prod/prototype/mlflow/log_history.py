"""Record Nawat's model releases and release checks in MLflow, from the evidence in the repo.

    docker compose run --rm mlflow python log_history.py

Idempotent: a run that already exists (same name in the same experiment) is left alone, so it
can be run after every new release check. What it writes:

- experiment "nawat-releases": one run per release (v1, v2) with its models, step-1 cutoffs,
  prompt file hashes and its scores on the NLP test sets; files: manifest.json and the prompts.
- experiment "nawat-release-checks": one run per GPU release check of Experiment 3 (runs 1, 2
  and the pre-registered check 3) with the GPU and Mac scores and the pass/fail result; files:
  the written rule and the result report.
- registered model "nawat-labeller": version per release, tagged release_id; alias
  "production" on the live one. The API moves that alias on every promote and rollback
  (nawat/mlflow_events.py), and logs the event in "nawat-release-events".
"""

import contextlib
import hashlib
import json
import os
import sys
from pathlib import Path

import mlflow
from mlflow.tracking import MlflowClient

sys.path.insert(0, "/app")  # the API package, mounted read-only, for the release manifests
from nawat.release_manifests import RELEASES  # noqa: E402

EVIDENCE = Path(os.environ.get("NAWAT_EVIDENCE", "/evidence"))
PROMPTS = Path(os.environ.get("NAWAT_DATA", "/data")) / "prompt"
MODEL = "nawat-labeller"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def existing(client, experiment, name):
    exp = client.get_experiment_by_name(experiment)
    if not exp:
        return None
    runs = client.search_runs([exp.experiment_id], f"attributes.run_name = '{name}'", max_results=1)
    return runs[0] if runs else None


def log_releases(client):
    mlflow.set_experiment("nawat-releases")
    prompt_hashes = {f"prompt_{p.stem}_sha": sha(p) for p in sorted(PROMPTS.glob("*")) if p.is_file()}
    for rid, rel in RELEASES.items():
        m = rel["manifest"]
        run = existing(client, "nawat-releases", rid)
        if run is None:
            with mlflow.start_run(run_name=rid) as r:
                mlflow.log_params(
                    {
                        "step1_model": m["step1"],
                        "step2_model": m["step2"],
                        "step1_cutoff_mac": m["step1_cutoff"]["mac"],
                        "step1_cutoff_gpu": m["step1_cutoff"]["gpu"],
                        "evidence_rule": m["evidence_rule"],
                        **prompt_hashes,
                    }
                )
                mlflow.log_metrics({f"macro_f1_{k}": v for k, v in m["scores"].items()})
                mlflow.set_tags({f"gate_{k}": v for k, v in m["gate"].items()} | {"release_id": rid})
                mlflow.log_dict(m, "manifest.json")
                for p in sorted(PROMPTS.glob("*")):
                    mlflow.log_artifact(str(p), "prompts")
                run_id = r.info.run_id
            print(f"logged release {rid}")
        else:
            run_id = run.info.run_id
        register(client, rid, run_id, live=rel["status"] == "active")


def register(client, rid, run_id, live):
    with contextlib.suppress(mlflow.exceptions.MlflowException):  # already there
        client.create_registered_model(MODEL, description="Nawat requirement-by-part labeller (step 1 filter + step 2 reader)")
    versions = client.search_model_versions(f"name = '{MODEL}' and tag.release_id = '{rid}'")
    if not versions:
        v = client.create_model_version(MODEL, f"runs:/{run_id}/manifest.json", run_id=run_id, tags={"release_id": rid})
        print(f"registered {MODEL} version {v.version} = {rid}")
        version = v.version
    else:
        version = versions[0].version
    if live:
        try:
            client.get_model_version_by_alias(MODEL, "production")
        except mlflow.exceptions.MlflowException:  # no alias yet: set it to the seeded live release
            client.set_registered_model_alias(MODEL, "production", version)
            print(f"alias production -> {rid}")


def gate_metrics(side):
    out = {"macro_f1": side["macro_f1"], "accuracy": side["accuracy"]}
    out |= {f"f1_{k}": v for k, v in side.get("f1_per_label", {}).items()}
    return out


def log_checks(client):
    mlflow.set_experiment("nawat-release-checks")
    results = EVIDENCE / "exp3_gpu" / "results"
    rule2 = EVIDENCE / "release_rules" / "CHECK2_RULE.md"
    for n, name in ((1, "exp3-run1-G1G2"), (2, "exp3-run2-G1G2")):
        if existing(client, "nawat-release-checks", name):
            continue
        gate = json.loads((results / f"results_exp3_run{n}.json").read_text())["gate"]
        gpu, mac = gate["gpu"], gate["mac"]
        with mlflow.start_run(run_name=name):
            mlflow.log_params({"release": "v2", "server": "gpu", "rows": gpu["rows"], "rule": "check 2 (0.02 on G1/G2)"})
            mlflow.log_metrics({f"gpu_{k}": v for k, v in gate_metrics(gpu).items()})
            mlflow.log_metrics({f"mac_{k}": v for k, v in gate_metrics(mac).items()})
            mlflow.log_metric("macro_f1_gap", round(gpu["macro_f1"] - mac["macro_f1"], 4))
            result = "fail" if n == 1 else "not decided (too few rows; rule revised before check 3)"
            mlflow.set_tags({"result": result, "release_id": "v2"})
            mlflow.log_artifact(str(results / f"results_exp3_run{n}.md"))
            if rule2.exists():
                mlflow.log_artifact(str(rule2))
        print(f"logged check {name}")

    name = "exp3-check3-unseen-338"
    if not existing(client, "nawat-release-checks", name):
        with mlflow.start_run(run_name=name):
            # numbers from results_check3.md (pre-registered rule CHECK3_RULE.md)
            mlflow.log_params({"release": "v2", "server": "gpu", "rows": 338, "rule": "check 3 (4 parts, written before the run)"})
            mlflow.log_metrics(
                {
                    "gpu_macro_f1": 0.5760,
                    "mac_macro_f1": 0.5794,
                    "macro_f1_gap": -0.0034,
                    "gap_ci95_low": -0.050,
                    "gap_ci95_high": 0.044,
                    "gpu_correct": 206,
                    "mac_correct": 207,
                    "gpu_conflicts_caught": 9,
                    "mac_conflicts_caught": 9,
                }
            )
            mlflow.set_tags({"result": "pass", "release_id": "v2"})
            for f in (EVIDENCE / "exp3_gpu" / "CHECK3_RULE.md", results / "results_check3.md"):
                mlflow.log_artifact(str(f))
        print(f"logged check {name}")


def main():
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "http://mlflow:5000"))
    client = MlflowClient()
    log_releases(client)
    log_checks(client)
    print("done")


if __name__ == "__main__":
    main()
