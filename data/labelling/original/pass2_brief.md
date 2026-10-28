You are labelling rows for a transferability dataset, working independently. Another labeller's files exist in this folder (prelabels_*.json); do NOT open or read them, and do not read build_xlsx.py or test.xlsx. A human reviewer (Hind) checks disagreements. Judge ONLY from the passages and fields given, never from outside knowledge about the companies.

Inputs (read with python/json), in /tmp/claude-0/-home-claude/868de9cb-b01c-5b81-a806-e137a854b705/scratchpad/lab/:
- briefs.json: initiatives with requirements (id, text, mandatory) and `relevant` profile ids.
- profiles.json: profiles keyed by id, each with components (id, kind, description, passage_ids), passages {id: {text, provenance}}, and `maturity`.

For EACH assigned brief, EACH relevant profile, EACH component, EACH requirement, give exactly one label:
- no_bearing: this component has nothing to do with this requirement (e.g. an evaluation asset vs a hosting requirement, a vision model vs a WhatsApp channel requirement). Use it only when no reasonable reviewer would try to judge the pair.
- reusable: meets the requirement as implemented, and a passage shows it.
- adaptable: can meet it by changing configuration, data or integration WITHOUT changing the core model or architecture (e.g. retrain the same model type on new data; connect to a different system).
- conflict: contradicts a MANDATORY requirement, shown by a passage or the maturity field (wrong country/cloud/vendor, batch where real time is required, prototype/R&D/testing where production is required). If the requirement is optional and it would be conflict, still say conflict and set optional_flag true.
- unknown: a fact needed to decide is not stated.

evidence: the single passage id of that profile that best supports the label; "MATURITY" if it rests only on the maturity field; null for unknown and no_bearing.
rationale: one plain-English sentence, max 25 words.

Write one file per brief: pass2_<BRIEF>.json, a list of {"row_id": "<BRIEF>-<REQ>-<PROFILE>-<COMPONENT>", "label": ..., "evidence": ..., "rationale": ..., "optional_flag": false}. Every requirement x component of the relevant profiles appears exactly once. Validate with python: row count = sum(len(components) over relevant) * len(requirements); evidence ids exist in that profile's passages or equal "MATURITY"; labels in the allowed set.

Final message: per brief, label counts, nothing else.
