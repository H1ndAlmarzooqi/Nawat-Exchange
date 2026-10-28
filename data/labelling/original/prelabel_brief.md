You are pre-labelling rows for a transferability dataset. A human (Hind) will verify every label; your output is a suggestion only. Be careful and literal: judge ONLY from the passages and fields given, never from outside knowledge about the companies.

Inputs (read with python/json):
- briefs.json: initiatives. Each has requirements (id, text, mandatory) and `relevant` profile ids.
- profiles.json: profiles keyed by id. Each has components (id, kind, description, passage_ids), passages {id: {text, provenance}}, and `maturity` (live / testing / R&D / prototype / ...).
Both files are in /tmp/claude-0/-home-claude/868de9cb-b01c-5b81-a806-e137a854b705/scratchpad/lab/

For EACH assigned brief, for EACH relevant profile, for EACH component of that profile, for EACH requirement, decide:

1. include? Exclude the row only when the component has no bearing at all on the requirement (e.g. a voice-channel requirement vs an evaluation asset; a hosting requirement vs a model-selection evaluation asset). When a reasonable reviewer could give it a label, include it. Hosting/residency/cloud/vendor/maturity requirements usually apply to architecture, data pipeline, integration and model components, but rarely to evaluation assets.

2. If included, a pre-label:
- reusable: the component meets the requirement as implemented, and a passage shows it.
- adaptable: it can meet the requirement by changing configuration, data or integration, WITHOUT changing the core model or architecture (e.g. retrain the same model type on new data, connect to a different system).
- conflict: the component contradicts a MANDATORY requirement, and a passage (or the maturity field) shows the contradiction. E.g. hosted in the wrong country, built on a forbidden cloud/vendor, batch where real time before payment is required, prototype/R&D/testing where production is required.
- unknown: a fact needed to decide is not stated in the passages.
If the requirement is optional (mandatory=false) and the label would be conflict, still give conflict but set "optional_flag": true.

3. evidence: the single passage id (from that profile's passages) that best supports the label. null for unknown. If the label rests only on the profile's maturity field and no passage states it, use "MATURITY".

4. rationale: one short plain-English sentence (max 25 words) a reviewer can check quickly.

Output: write one JSON file per brief to the lab dir named prelabels_<BRIEF>.json containing a list of objects:
{"row_id": "<BRIEF>-<REQ>-<PROFILE>-<COMPONENT>", "brief": ..., "requirement": ..., "profile": ..., "component": ..., "include": true/false, "label": ..., "evidence": ..., "rationale": ..., "optional_flag": false}
Every requirement x component combination for the relevant profiles must appear exactly once (excluded rows have include=false, label null, and a rationale saying why excluded). Validate with python that the count equals sum(len(components) for relevant) * len(requirements), that every non-null evidence id exists in that profile's passages (or is "MATURITY"), and that labels are in the allowed set.

Final message: per brief, counts of included rows and of each label, plus any rows you found genuinely ambiguous (row_id + why). Nothing else.
