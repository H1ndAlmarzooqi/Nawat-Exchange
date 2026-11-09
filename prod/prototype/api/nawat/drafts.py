"""The draft an analyst reviews and a reviewer approves: row results with the analyst's
corrections applied, and the content hash that approval is tied to (FR6)."""

import hashlib

LABEL_ORDER = {"conflict": 0, "reusable": 1, "adaptable": 2, "unknown": 3, "no_bearing": 4}


def load_rows(cur, aid):
    cur.execute(
        """SELECT p.row_key, p.payload, r.status, r.label AS model_label, r.evidence_quote_id, r.failure,
                  r.p_yes, r.endpoint, r.tokens_out, r.latency_ms,
                  c.label AS changed_label, c.reason AS change_reason, u.display_name AS changed_by
           FROM row_plan p
           LEFT JOIN row_result r USING (assessment_id, row_key)
           LEFT JOIN LATERAL (SELECT label, reason, changed_by FROM label_change lc
                              WHERE lc.assessment_id = p.assessment_id AND lc.row_key = p.row_key
                              ORDER BY change_id DESC LIMIT 1) c ON true
           LEFT JOIN app_user u ON u.user_id = c.changed_by
           WHERE p.assessment_id = %s ORDER BY p.row_key""",
        (aid,),
    )
    rows = []
    for r in cur.fetchall():
        pl = r.pop("payload")
        quote = r["evidence_quote_id"]
        r.update(
            {
                k: pl[k]
                for k in (
                    "requirement_id",
                    "requirement",
                    "mandatory",
                    "profile_id",
                    "profile_title",
                    "component_id",
                    "component",
                    "component_kind",
                )
            }
        )
        r["quote_text"] = pl["quotes"].get(quote) if quote else None
        r["label"] = r["changed_label"] or r["model_label"]
        rows.append(r)
    return rows


def load_verdicts(cur, aid):
    """The latest analyst correction per requirement."""
    cur.execute(
        """SELECT DISTINCT ON (requirement_id) requirement_id, verdict, reason, u.display_name AS changed_by, changed_at
                   FROM verdict_change v JOIN app_user u ON u.user_id = v.changed_by
                   WHERE assessment_id = %s ORDER BY requirement_id, change_id DESC""",
        (aid,),
    )
    return {r["requirement_id"]: r for r in cur.fetchall()}


def content_hash(rows, verdicts=None):
    lines = [
        f"{r['row_key']}\t{r['status']}\t{r['label']}\t{r['evidence_quote_id'] or ''}\t{r['change_reason'] or ''}"
        for r in sorted(rows, key=lambda r: r["row_key"])
    ]
    lines += [f"{k}\t{v['verdict']}\t{v['reason']}" for k, v in sorted((verdicts or {}).items())]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


# What one requirement's answer is, from its checks: the strongest label any part of any checked
# system got. A conflict outranks "unclear" because it is a concrete finding the analyst must see.
VERDICT_OF = {"reusable": "reuse", "adaptable": "adapt", "conflict": "conflict", "unknown": "unclear", "no_bearing": "gap"}
VERDICT_RANK = {"reuse": 0, "adapt": 1, "conflict": 2, "unclear": 3, "gap": 4}


def summarize(requirements, rows, verdicts, candidate_order):
    """One answer per requirement: verdict, the best match (system, part, quote), the best match in
    each other system, how many checks failed, and the analyst's correction if any."""
    rank = {pid: n for n, pid in enumerate(candidate_order)}
    out = []
    for req in requirements:
        mine = [r for r in rows if r["requirement_id"] == req["id"]]
        ok = [r for r in mine if r["status"] == "ok"]
        failed = len(mine) - len(ok)

        def key(r):
            return (VERDICT_RANK[VERDICT_OF[r["label"]]], r["quote_text"] is None, rank.get(r["profile_id"], 99), -(r["p_yes"] or 0))

        ok.sort(key=key)
        best_per_system = {}
        for r in ok:
            if VERDICT_OF[r["label"]] != "gap":
                best_per_system.setdefault(r["profile_id"], r)
        matches = sorted(best_per_system.values(), key=key)
        model = VERDICT_OF[ok[0]["label"]] if ok else ("unclear" if failed else "gap")
        if model == "gap" and failed:
            model = "unclear"  # some checks failed, so "nothing relevant" is not shown

        def pick(r):
            return {
                k: r[k]
                for k in (
                    "row_key",
                    "profile_id",
                    "profile_title",
                    "component_id",
                    "component",
                    "component_kind",
                    "label",
                    "quote_text",
                    "changed_label",
                )
            }

        change = verdicts.get(req["id"])
        out.append(
            {
                "id": req["id"],
                "text": req["text"],
                "mandatory": req.get("mandatory", True),
                "model_verdict": model,
                "verdict": change["verdict"] if change else model,
                "change": change,
                "best": pick(matches[0]) if matches else None,
                "others": [pick(r) for r in matches[1:]],
                "checks": len(mine),
                "failed": failed,
            }
        )
    return out


def refresh_hash(cur, aid):
    h = content_hash(load_rows(cur, aid), load_verdicts(cur, aid))
    cur.execute("UPDATE assessment SET content_hash = %s WHERE assessment_id = %s", (h, aid))
    return h
