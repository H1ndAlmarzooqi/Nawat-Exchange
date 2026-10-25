# AI in Production: architecture validation experiments

These are the experiments in section L of the architecture document (October 2026).

| Experiment | Question | Code | Results |
|---|---|---|---|
| 1. Batching on the Mac | How much faster is one 100-row assessment when rows are batched instead of run one at a time (v1 and v2)? Is the Mac a usable backup? | `nlp/prompt_test/arch_exp1/` (`exp1.py`, `run_all.sh`) | `nlp/prompt_test/arch_exp1/results.md` and `results_*.json` |
| 2. Crash and stall recovery | Does the worker finish an assessment with no lost or duplicated rows after a crash or freeze, and how long does recovery take? | `prod/experiments/exp2_recovery/` (`schema.sql`, `worker.py`, `run_exp.py`, `run_all.sh`) | `prod/experiments/exp2_recovery/results.md`, `results/`, `run_all.log` |

Experiment 1 sits under `nlp/prompt_test/` because it reuses the NLP project's model loading, prompts and parsing (`finetune/improve.py`, `finetune/fair.py`) through relative paths. Run it from the NLP project folder on the Mac: `.venv/bin/python prompt_test/arch_exp1/exp1.py --release v1 --mode seq --batch-size 1`.

Experiment 2 needs PostgreSQL 16 (default connection: socket in /tmp, port 5433; set `DSN` to change it) and Python 3.12+ with `psycopg[binary,pool]` 3.3. Run `./run_all.sh`.
