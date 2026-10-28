# AI in Production

Architecture document (assignment 2, submitted 26 Oct 2026): `architecture/Nawat_Exchange_Architecture_FINAL.pdf`. The figures are drawn from the Mermaid files in `architecture/diagrams/`, and `architecture/build/` holds the script that turned the document into the PDF.

Architecture validation experiments (Section L of the architecture document, October 2026).

| Experiment | Question | Folder | Results |
|---|---|---|---|
| 1. Batching on the Mac | How much faster is one 100-row assessment when rows are batched instead of run one at a time (v1 and v2)? Is the Mac a usable backup? | `exp1_batching/` (`exp1.py`, `run_all.sh`) | `exp1_batching/results.md`, `results_*.json` |
| 2. Crash and stall recovery | Does the worker finish an assessment with no lost or duplicated rows after a crash or freeze, and how long does recovery take? | `exp2_recovery/` (`schema.sql`, `worker.py`, `run_exp.py`, `run_all.sh`) | `exp2_recovery/results.md`, `results/`, `run_all.log` |

Experiment 1 was run from the NLP project folder on the Mac as `prompt_test/arch_exp1/`. It imports the NLP code in `prompt_test/finetune/` (`improve.py`, `fair.py`) through relative paths, so copy it back to that location to rerun it: `.venv/bin/python prompt_test/arch_exp1/exp1.py --release v1 --mode seq --batch-size 1`.

Experiment 2 needs PostgreSQL 16 (default connection: socket in /tmp, port 5433; set `DSN` to change it) and Python 3.12+ with `psycopg[binary,pool]` 3.3. Run `./run_all.sh`.
