# Nawat Exchange

Nawat checks a new AI initiative against the AI systems an organisation already runs, before money is
spent building the same capability again. An analyst pastes the initiative's brief; Nawat proposes its
requirements, finds the five closest systems in the portfolio, and a two-step language model labels
each requirement against each system part with quoted evidence. A reviewer approves one exact result.

This repository holds two MBZUAI course projects (Hind Almarzooqi) that share the same data and models.

| Course | Where | Start here |
| --- | --- | --- |
| **AI in Production**: the deployed system (serving, queue, reliability, releases, monitoring) | [`prod/`](prod/) | **[`prod/prototype/README.md`](prod/prototype/README.md)** (install, configure, run, test, troubleshoot) and the final report [`prod/prototype/docs/Nawat_AI_in_Production_Final_Report.pdf`](prod/prototype/docs/Nawat_AI_in_Production_Final_Report.pdf) |
| Applied NLP: the labelling models and their evaluation | [`nlp/`](nlp/) | **[`nlp/README.md`](nlp/README.md)** (maps every table in the final report to its script and result file, model links, how to re-run) |
| Shared data: capability profiles, briefs, labels, locked test sets | [`data/`](data/) | `data/test_new_LOCKED.md` (how the locked test set was made) |

Quick start of the deployed system (Docker with Compose v2, nothing else):

```
cd prod/prototype
cp .env.example .env        # then fill in the three passwords
docker compose up --build -d --wait
# open https://localhost:8443  (replay mode: saved model answers, labelled as a mock in the portal)
```

CI (`.github/workflows/prototype.yml`) runs lint, 161 tests with coverage, a 500-run fault suite and
the full stack with a browser test on every pull request and every push to main.
