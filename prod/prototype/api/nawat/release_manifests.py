"""The two model releases (manifests). Plain data with no imports, so the MLflow history script
(mlflow/log_history.py) can read it too."""

# Scores are macro-F1 from the NLP model comparison, measured on the Mac (MLX 4-bit). v2 passed the
# release check on the GPU in Experiment 3 (338 unseen rows, 0.576 versus 0.579 on the Mac). v1 was
# never checked on the GPU, so it can be rolled back to there but not promoted.
RELEASES = {
    "v1": {
        "status": "retired",
        "manifest": {
            "name": "v1",
            "step1": "Qwen3-4B + step-1 adapter",
            "step1_cutoff": {"mac": 0.4073, "gpu": 0.50},
            "step2": "Qwen3-4B",
            "step2_model": "base4b",
            "step2_tokenizer": "qwen3-4b",
            "evidence_rule": False,
            "scores": {"held_out": 0.472, "locked_new": 0.554, "release_check": 0.383},
            "gate": {"mac": "passed", "gpu": "not run"},
        },
    },
    "v2": {
        "status": "active",
        "manifest": {
            "name": "v2",
            "step1": "Qwen3-4B + step-1 adapter",
            "step1_cutoff": {"mac": 0.4073, "gpu": 0.50},
            "step2": "Qwen3-30B-A3B (mixture of experts)",
            "step2_model": "step2",
            "step2_tokenizer": "qwen3-30b-a3b",
            "evidence_rule": False,
            "scores": {"held_out": 0.571, "locked_new": 0.572, "release_check": 0.526},
            "gate": {"mac": "passed", "gpu": "passed"},
        },
    },
}
