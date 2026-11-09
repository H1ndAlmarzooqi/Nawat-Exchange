"""Non-LLM comparison methods for the AI in Production architecture (requirement BR4).

Two simple matchers label each requirement x component row with the same five labels as the
model (reusable, adaptable, conflict, unknown, no_bearing):

  keyword    share of the requirement's content words found in the component's text
             (its description and its own quotes), plus fixed keyword rules for conflicts
             (cloud vendor, data location, third-party services, production maturity, language)
  embedding  cosine similarity between the requirement and the component text with
             BAAI/bge-base-en-v1.5 (needs the model; run on the Mac), same conflict rules

Both turn their similarity into a label with three cut-offs:
  sim >= t_reuse -> reusable, >= t_adapt -> adaptable, >= t_unknown -> unknown, else no_bearing
The cut-offs are chosen on the training rows only (train.json + dev100.json, 752 rows) by
macro-F1, then the held-out rows (B4, B7, B9; 163 rows) are scored once. Scoring is the same
macro-F1 over the 5 labels as the NLP cross-encoder and Qwen runs.

Usage: python nonllm.py <labelling/data dir> <out dir> keyword|embedding|both
"""
import itertools
import json
import re
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

LABELS = ["no_bearing", "reusable", "adaptable", "conflict", "unknown"]
WITH_EVIDENCE = {"reusable", "adaptable", "conflict"}

STOP = set("""a an the and or of to in on for with by from at as is are be been being it its this that these those
must should shall can could will would may might has have had do does not no only all any each every our their
we they which who whom whose what when where how than then so such into over under per via also more most
other same very within without inside outside up out about across be""".split())


def stem(w):
    for suf in ("ations", "ation", "ings", "ing", "ies", "ied", "es", "ed", "ly", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            return w[: -len(suf)] + ("y" if suf in ("ies", "ied") else "")
    return w


def words(t):
    return {stem(w) for w in re.findall(r"[a-z0-9]+", t.lower()) if w not in STOP and len(w) > 1}


def part_text(r):
    own = [r["passages"][q] for q in r["part_passage_ids"] if q in r["passages"]]
    return f"{r['part_kind']}: {r['part_description']}. " + " ".join(own)


def system_text(r):
    return (r["system"] + " " + r["part_description"] + " " + " ".join(r["passages"].values())).lower()


# ---------- conflict rules (written from the label rules' constraint types; checked on training rows only) ----------

CLOUDS = {"azure": ["azure", "microsoft"], "aws": ["aws", "amazon"], "google": ["google cloud", "gcp", "vertex"]}
ABROAD = ["ireland", "europe", " eu ", "(eu", "india", "united states", " us ", "frankfurt", "singapore", "london"]
MANAGED = ["bedrock", "textract", "openai", "gpt-4", "gpt-3", "personalize", "form recognizer", "managed service",
           "fully managed", "third-party", "vendor", "saas", "comprehend", "rekognition", "cognitive services"]


_RULE = {}


def conflict_rule(r):
    if r["row_id"] not in _RULE:
        _RULE[r["row_id"]] = _conflict_rule(r)
    return _RULE[r["row_id"]]


def _conflict_rule(r):
    req, sysx = r["requirement"].lower(), " " + system_text(r) + " "
    for name, keys in CLOUDS.items():          # "run only on Azure" vs a system on AWS
        if any(k in req for k in keys) and ("only" in req or "own" in req or "must" in req or "has to" in req):
            others = [k for n, ks in CLOUDS.items() if n != name for k in ks]
            if any(k in sysx for k in others) and not any(k in sysx for k in keys):
                return True
    if any(k in req for k in ("uae", "in-country", "in country", "locally", "inside the country")):
        if any(k in sysx for k in ABROAD):
            return True
    if any(k in req for k in ("self-hosted", "open-weight", "open source", "open-source", "in-house", "third-party",
                              "third party", "managed service")):
        if any(k in sysx for k in MANAGED):
            return True
    if any(k in req for k in ("in production", "run in production", "already run", "live", "production use")):
        if r["maturity"].lower() in ("r&d", "research", "pilot", "prototype", "poc"):
            return True
    if "arabic" in req and ("english only" in sysx or "english-only" in sysx):
        return True
    return False


# ---------- similarity ----------

def keyword_sim(rows):
    out = []
    for r in rows:
        q, d = words(r["requirement"]), words(part_text(r))
        out.append(len(q & d) / len(q) if q else 0.0)
    return out


def embedding_sim(rows, model_name="BAAI/bge-base-en-v1.5"):
    from sentence_transformers import SentenceTransformer
    m = SentenceTransformer(model_name)
    qs = m.encode(["Represent this sentence for searching relevant passages: " + r["requirement"] for r in rows],
                  normalize_embeddings=True, batch_size=64)
    ds = m.encode([part_text(r) for r in rows], normalize_embeddings=True, batch_size=64)
    return [float((a * b).sum()) for a, b in zip(qs, ds)]


def best_quote(r):
    q = words(r["requirement"])
    own = [p for p in r["part_passage_ids"] if p in r["passages"]] or list(r["passages"])
    return max(own, key=lambda p: len(q & words(r["passages"][p]))) if own else None


def predict(rows, sims, t, use_rules=True):
    t_unknown, t_adapt, t_reuse = t
    out = []
    for r, s in zip(rows, sims):
        if use_rules and conflict_rule(r):
            lab = "conflict"
        elif s >= t_reuse:
            lab = "reusable"
        elif s >= t_adapt:
            lab = "adaptable"
        elif s >= t_unknown:
            lab = "unknown"
        else:
            lab = "no_bearing"
        out.append({"row_id": r["row_id"], "gold_label": r["gold_label"], "gold_evidence": r.get("gold_evidence"),
                    "parsed": {"label": lab, "evidence": None}, "sim": round(s, 4), "_r": r})
    return out


def with_evidence(rows):
    for x in rows:
        r = x.pop("_r")
        if x["parsed"]["label"] in WITH_EVIDENCE:
            x["parsed"]["evidence"] = best_quote(r)
    return rows


# ---------- scoring: identical to nlp/crossenc/cross_encoder.py ----------

def score(rows):
    conf = {g: Counter() for g in LABELS}
    for r in rows:
        conf[r["gold_label"]][r["parsed"]["label"] if r["parsed"] else "UNPARSEABLE"] += 1
    f1s, rec = {}, {}
    for l in LABELS:
        tp = conf[l][l]
        fp = sum(conf[g][l] for g in LABELS if g != l)
        fn = sum(conf[l].values()) - tp
        p = tp / (tp + fp) if tp + fp else 0.0
        rc = tp / (tp + fn) if tp + fn else 0.0
        f1s[l] = 2 * p * rc / (p + rc) if p + rc else 0.0
        rec[l] = f"{tp}/{tp + fn}"
    ev_rows = [r for r in rows if r["gold_label"] in WITH_EVIDENCE and r.get("gold_evidence")]
    ev_ok = sum(1 for r in ev_rows if r["parsed"] and r["parsed"]["label"] == r["gold_label"]
                and r["parsed"].get("evidence") == r["gold_evidence"])
    return {"rows": len(rows), "accuracy_count": f"{sum(conf[l][l] for l in LABELS)}/{len(rows)}",
            "macro_f1": round(statistics.mean(f1s.values()), 3),
            "balanced_accuracy": round(statistics.mean(conf[l][l] / max(1, sum(conf[l].values())) for l in LABELS), 3),
            "f1_per_label": {l: round(v, 3) for l, v in f1s.items()}, "recall_per_label": rec,
            "evidence_right_with_right_label": f"{ev_ok}/{len(ev_rows)}",
            "confusion": {g: dict(conf[g]) for g in LABELS}}


def tune(rows, sims, use_rules):
    qs = sorted(set(round(s, 3) for s in sims))
    grid = [qs[int(i * (len(qs) - 1) / 40)] for i in range(41)]
    best = None
    for t in itertools.combinations(grid, 3):
        f = score(predict(rows, sims, t, use_rules))["macro_f1"]
        if best is None or f > best[0]:
            best = (f, t)
    return best


def run(method, train, test, out):
    sim = keyword_sim if method == "keyword" else embedding_sim
    res = {}
    for use_rules in (True, False):
        name = f"{method}{'' if use_rules else '_no_rules'}"
        t0 = time.monotonic()
        s_train = sim(train)
        f_train, t = tune(train, s_train, use_rules)
        t1 = time.monotonic()
        s_test = sim(test)
        rows = with_evidence(predict(test, s_test, t, use_rules))
        secs = (time.monotonic() - t1) / len(test)
        sc = score(rows)
        res[name] = {"cutoffs_unknown_adapt_reuse": t, "train_macro_f1": f_train, "test": sc,
                     "seconds_per_row": round(secs, 5), "tune_seconds": round(t1 - t0, 1)}
        (out / f"rows_{name}.json").write_text(json.dumps(rows, indent=1))
        print(name, "train", f_train, "test", sc["macro_f1"], sc["recall_per_label"], flush=True)
    return res


def main():
    data, out, what = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    out.mkdir(parents=True, exist_ok=True)
    train = json.loads((data / "train.json").read_text()) + json.loads((data / "dev100.json").read_text())
    test = json.loads((data / "test_heldout.json").read_text())
    rule_train = score([{"gold_label": r["gold_label"], "parsed": {"label": "conflict" if conflict_rule(r) else "x"}}
                        for r in train])["recall_per_label"]["conflict"]
    fired = sum(conflict_rule(r) for r in train)
    print(f"conflict rules on training rows: caught {rule_train}, fired on {fired} rows", flush=True)
    res = {"conflict_rules_on_train": {"caught": rule_train, "fired": fired}}
    for m in (["keyword", "embedding"] if what == "both" else [what]):
        res.update(run(m, train, test, out))
    (out / f"results_{what}.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
