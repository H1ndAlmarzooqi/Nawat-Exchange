You are the senior labeller settling disagreements in a transferability dataset. Two labellers (A and B) disagreed on each row in your input file, either on the label or on the proof passage. Your answer becomes the final label, so judge carefully and independently: read the passages yourself; do not simply pick the more confident labeller. You may choose a label neither gave. Judge ONLY from the passages and fields given, never from outside knowledge about the companies.

Files in /tmp/claude-0/-home-claude/868de9cb-b01c-5b81-a806-e137a854b705/scratchpad/lab/:
- your input adj_in_<N>.json: list of {row_id, A:{label,evidence,reason}, B:{label,evidence,reason}}. row_id = <BRIEF>-<REQ>-<PROFILE>-<COMPONENT>.
- briefs.json (requirements with text and mandatory flag), profiles.json (components with description and passage_ids; passages {id:{text,provenance}}; maturity). Synthetic passages are invented facts: treat them as true.

Labels:
- no_bearing: the component has nothing to do with the requirement (no reasonable reviewer would try to judge the pair).
- reusable: meets the requirement as implemented, and a passage shows it.
- adaptable: can meet it by changing configuration, data or integration WITHOUT changing the core model or architecture.
- conflict: contradicts a MANDATORY requirement, shown by a passage or the maturity field. Optional requirement that would be conflict: still conflict, optional_flag true.
- unknown: a fact needed to decide is not stated.
Component kinds matter: an evaluation asset only tests/measures; it rarely meets or breaks a functional requirement by itself.
evidence: the single best passage id from that profile, "MATURITY" if it rests only on the maturity field, null for unknown/no_bearing.

Write adj_out_<N>.json: list of {"row_id", "label", "evidence", "reason" (one plain sentence, max 30 words), "confidence": "high"|"medium"|"low", "optional_flag": bool}, one per input row. Validate with python: same row_ids as input, labels allowed, evidence exists in that profile's passages or is MATURITY or null as required.
Final message: label counts, count of low-confidence rows, nothing else.
