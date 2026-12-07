# AI in Production

**Final implementation and deployment (December 2026): the running system is in [`prototype/`](prototype/README.md).**
Its report is [`prototype/docs/Nawat_AI_in_Production_Final_Report.pdf`](prototype/docs/Nawat_AI_in_Production_Final_Report.pdf). The Initial Implementation report (10 Nov 2026) is kept in `prototype/docs/initial_implementation_2026-11-10/`.

Architecture document (assignment 2, submitted 26 Oct 2026): `architecture/Nawat_Exchange_Architecture_FINAL.pdf`. The figures are drawn from the Mermaid files in `architecture/diagrams/`, and `architecture/build/` holds the script that turned the document into the PDF.

Architecture validation experiments (Section L of the architecture document, October 2026).

| Experiment | Question | Folder | Results |
|---|---|---|---|
| 1. Batching on the Mac | How much faster is one 100-row assessment when rows are batched instead of run one at a time (v1 and v2)? Is the Mac a usable backup? | `exp1_batching/` (`exp1.py`, `run_all.sh`) | `exp1_batching/results.md`, `results_*.json` |
| 2. Crash and stall recovery | Does the worker finish an assessment with no lost or duplicated rows after a crash or freeze, and how long does recovery take? | `exp2_recovery/` (`schema.sql`, `worker.py`, `run_exp.py`, `run_all.sh`) | `exp2_recovery/results.md`, `results/`, `run_all.log` |
| 3. v2 on one university GPU | Does v2 keep its Mac quality on an A100 80 GB, and how long does one assessment take? | `exp3_gpu/` (`prepare.py`, `run.sh`, `client.py`, `calibrate.py`, `score.py`, `check3.py`) | `exp3_gpu/README.md`, `exp3_gpu/results/` |
| 4–6. Capacity on one GPU | How do waits grow with 5, 10, 20 and 40 assessments at once, and where is the bottleneck? | `exp4_capacity/` (`client.py`, `run.sh`) | `exp4_capacity/RESULTS_exp4-6.md` |
| 7. Capacity with several client processes | Was the step-1 wait in Exp 4–6 the test client? (Section 0 of the same file) | `exp4_capacity/` | `exp4_capacity/RESULTS_exp4-6.md` |
| 7. Timed restore drill (also numbered 7) | How long does a restore take, and is anything lost or reused? | `exp7_restore/` (`drill.py`) | `exp7_restore/RESULTS.md` |
| 8. Non-LLM baselines | Do keyword and embedding matchers with rules come close to the model? | `exp8_nonllm/` (`nonllm.py`, `compare.py`) | `exp8_nonllm/RESULTS.md` |
| 9. The submitted system on the GPU | End to end through the portal on gpu-01: 1, 5, 10 and 20 at once | `prototype/tools/load_test.py`, `prototype/deploy/kai/` | `exp9_system_gpu/RESULTS.md` |
| 10. Tensor parallelism, autoscaling, Mac overflow | TP=2 vs one card vs one model per card at 1-40 at once; worker autoscaler 4/8/12; speculative-decoding probe (run 15-16 Nov; TP 20% faster alone vs a shared card, not vs a card of its own (Exp 11); spec. decoding slower) | `prototype/deploy/kai/serve_tp.yaml`, `prototype/api/nawat/autoscale.py` | `exp10_scale/RESULTS.md` |
| 11. Ablation and load re-test (Initial Implementation feedback 6-7, 3 Dec) | Which serving choices earn their place (rows together, prefix cache, step-1 filter, TP; B13 x3), and do NFR1/NFR2 hold through the app, repeated and with different briefs? | `exp11_feedback/` | `exp11_feedback/README.md`: NFR2 p95 193-272 s (B13), 300-381 s (mixed), not met; TP no faster for one check |

Business estimate (how often capabilities repeat): `business/business_estimate.md`.

Experiment 1 was run from the NLP project folder on the Mac as `prompt_test/arch_exp1/`. It imports the NLP code in `prompt_test/finetune/` (`improve.py`, `fair.py`) through relative paths, so copy it back to that location to rerun it: `.venv/bin/python prompt_test/arch_exp1/exp1.py --release v1 --mode seq --batch-size 1`.

Experiment 2 needs PostgreSQL 16 (default connection: socket in /tmp, port 5433; set `DSN` to change it) and Python 3.12+ with `psycopg[binary,pool]` 3.3. Run `./run_all.sh`.

Release check 2 (new release vs live release), revised 1 Nov 2026: `release_rules/CHECK2_RULE.md`, with the noise check `release_rules/check2_noise.py`. Release check 3 (GPU vs Mac): `exp3_gpu/CHECK3_RULE.md`.

Experiment 3 runs partly on the Mac and partly on the GPU node; see `exp3_gpu/README.md` for the steps.
