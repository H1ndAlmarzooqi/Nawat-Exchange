"""Stage 1 of Nawat Exchange (NLP proposal): candidate retrieval.

For each initiative brief, rank the 31 capability profiles and keep the top 5.
Three retrievers, as promised in the proposal:
  bm25   - SQLite FTS5 (porter stemming), built-in bm25() ranking
  dense  - all-MiniLM-L6-v2 sentence embeddings (ONNX), FAISS inner-product index.
           Each profile is split into chunks (header, each component with its
           passages, known/unknown note); a profile scores its best chunk.
  hybrid - reciprocal rank fusion of the two rankings, k = 60 (standard value).
Nothing is tuned: all settings were fixed before scoring, so every brief
(train, test, gate, test2) can be reported.

Scoring per brief: Recall@5 over the brief's "relevant" list, whether every
relevant profile made the top 5, and how many "near_misses" entered the top 5.

Usage (from the repo root, after ./nlp/retrieval/get_model.sh):
    python nlp/retrieval/retrieval.py
Defaults read data/profiles.json, data/briefs.json (+ data/briefs_new.json if
present), data/final_labels.json (+ data/final_labels_new.json if present) and
write nlp/retrieval/retrieval_results.json.
"""
import argparse
import json
import re
import sqlite3
import time
from pathlib import Path

import faiss
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

K = 5
RRF_K = 60
ALIAS = re.compile(r'\s*\("Company [^"]*"\)')
QID = re.compile(r"\(?Q\d+\.\w+(?:,\s*Q\d+\.\w+)*\)?")


def clean(text):
    text = ALIAS.sub("", text or "")
    text = QID.sub("", text)
    return re.sub(r"\s+", " ", text.replace("**", "")).strip()


def brief_text(b):
    reqs = " ".join(r["text"] + "." for r in b["requirements"])
    return clean(f'{b["title"]}. {b["sector"]}. {b["description"]} {reqs}')


def profile_chunks(p):
    title = re.sub(r"^P\d+ · ", "", clean(p["title"]))
    chunks = [f'{title}. {clean(p["summary"])}']
    for c in p["components"]:
        quotes = " ".join(p["passages"][q]["text"] for q in c["passage_ids"] if q in p["passages"])
        chunks.append(clean(f'{title}: {c["kind"]}, {c["description"]}. {quotes}'))
    if p.get("known"):
        chunks.append(f"{title}. {clean(p['known'])}")
    return chunks


def profile_text(p):
    title = re.sub(r"^P\d+ · ", "", clean(p["title"]))
    comps = " ".join(f'{c["kind"]}: {c["description"]}.' for c in p["components"])
    quotes = " ".join(q["text"] for q in p["passages"].values())
    return clean(f'{title}. {p["summary"]} {p.get("known", "")} {comps} {quotes}')


class BM25:
    def __init__(self, profiles):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("create virtual table prof using fts5(pid unindexed, body, tokenize='porter unicode61')")
        self.db.executemany("insert into prof values (?, ?)", [(pid, profile_text(p)) for pid, p in profiles.items()])

    def rank(self, query):
        terms = sorted(set(re.findall(r"\w+", query.lower())))
        match = " OR ".join(f'"{t}"' for t in terms)
        rows = self.db.execute("select pid from prof where prof match ? order by bm25(prof)", (match,)).fetchall()
        return [r[0] for r in rows]


class Dense:
    def __init__(self, model_dir, profiles):
        self.tok = Tokenizer.from_file(str(Path(model_dir) / "tokenizer.json"))
        self.max_len = 256
        self.tok.enable_truncation(self.max_len)
        self.tok.enable_padding()
        self.sess = ort.InferenceSession(str(Path(model_dir) / "model.onnx"), providers=["CPUExecutionProvider"])
        self.build(profiles)

    def build(self, profiles):
        self.owner, texts = [], []
        for pid, p in profiles.items():
            for ch in profile_chunks(p):
                self.owner.append(pid)
                texts.append(ch)
        self.truncated = sum(self.n_tokens(t) >= self.max_len for t in texts)
        vecs = self.embed(texts)
        self.index = faiss.IndexFlatIP(vecs.shape[1])
        self.index.add(vecs)

    def embed(self, texts):
        enc = self.tok.encode_batch(texts)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feeds = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        hidden = self.sess.run(None, feeds)[0]
        m = mask[..., None].astype(np.float32)
        v = (hidden * m).sum(1) / m.sum(1)
        return (v / np.linalg.norm(v, axis=1, keepdims=True)).astype(np.float32)

    def n_tokens(self, text):
        return len(self.tok.encode(text).ids)

    def embed_query(self, query):
        return self.embed([query])

    def rank(self, query):
        scores, idx = self.index.search(self.embed_query(query), self.index.ntotal)
        best = {}
        for s, i in zip(scores[0], idx[0]):
            best.setdefault(self.owner[i], float(s))
        return sorted(best, key=best.get, reverse=True)


class DenseST(Dense):
    """Sensitivity check only: any sentence-transformers model (needs Hugging Face access).
    Same chunks, same best-chunk scoring and fusion as the main run; only the encoder changes."""

    def __init__(self, name, profiles, query_prefix=""):
        from sentence_transformers import SentenceTransformer
        self.st, self.query_prefix = SentenceTransformer(name), query_prefix
        self.max_len = self.st.max_seq_length
        self.build(profiles)

    def n_tokens(self, text):
        return len(self.st.tokenizer(text)["input_ids"])

    def embed(self, texts):
        return np.asarray(self.st.encode(texts, normalize_embeddings=True), dtype=np.float32)

    def embed_query(self, query):
        return self.embed([self.query_prefix + query])


def rrf(*rankings):
    score = {}
    for r in rankings:
        for pos, pid in enumerate(r):
            score[pid] = score.get(pid, 0.0) + 1.0 / (RRF_K + pos + 1)
    return sorted(score, key=score.get, reverse=True)


def main():
    here = Path(__file__).resolve().parent
    data = here.parent.parent / "data"
    existing = lambda *names: [str(data / n) for n in names if (data / n).exists()]
    ap = argparse.ArgumentParser()
    ap.add_argument("--profiles", default=str(data / "profiles.json"))
    ap.add_argument("--briefs", nargs="+", default=existing("briefs.json", "briefs_new.json"))
    ap.add_argument("--labels", nargs="+", default=existing("final_labels.json", "final_labels_new.json"))
    ap.add_argument("--model", default=str(here / "model"))
    ap.add_argument("--out", default=str(here))
    ap.add_argument("--st-model", help="sentence-transformers model name, replaces MiniLM ONNX (sensitivity check)")
    ap.add_argument("--query-prefix", default="", help="text put before each query, e.g. a bge instruction")
    a = ap.parse_args()

    profiles = json.load(open(a.profiles))
    briefs = [b for f in a.briefs for b in json.load(open(f))]
    labels = [r for f in a.labels for r in json.load(open(f))]
    labelled_rows = {}
    for r in labels:
        labelled_rows[r["brief"]] = labelled_rows.get(r["brief"], 0) + 1

    t0 = time.time()
    bm25 = BM25(profiles)
    dense = DenseST(a.st_model, profiles, a.query_prefix) if a.st_model else Dense(a.model, profiles)
    build_s = time.time() - t0

    out = {"settings": {"k": K, "rrf_k": RRF_K, "embedding_model": a.st_model or "all-MiniLM-L6-v2 (ONNX)",
                        "query_prefix": a.query_prefix,
                        "dense_chunks": len(dense.owner), "chunks_truncated": dense.truncated, "max_tokens": dense.max_len,
                        "index_build_seconds": round(build_s, 2)},
           "briefs": []}
    for b in briefs:
        q = brief_text(b)
        t1 = time.time()
        r_bm25, r_dense = bm25.rank(q), dense.rank(q)
        ranks = {"bm25": r_bm25, "dense": r_dense, "hybrid": rrf(r_bm25, r_dense)}
        query_ms = (time.time() - t1) * 1000
        rel, near = set(b["relevant"]), set(b["near_misses"])
        n_req = len(b["requirements"])
        row = {"id": b["id"], "split": b["split"], "relevant": b["relevant"], "near_misses": b["near_misses"],
               "query_ms": round(query_ms, 1), "labelled_rows": labelled_rows.get(b["id"], 0)}
        for name, r in ranks.items():
            top = r[:K]
            row[name] = {
                "top5": top,
                "recall5": len(rel & set(top)) / len(rel),
                "all_relevant_in_top5": rel <= set(top),
                "near_misses_in_top5": sorted(near & set(top)),
                "missed": sorted(rel - set(top), key=lambda p: int(p[1:])),
                "missed_rank": {p: r.index(p) + 1 if p in r else None for p in sorted(rel - set(top), key=lambda p: int(p[1:]))},
                "rows_if_assessed": n_req * sum(len(profiles[p]["components"]) for p in top),
            }
        out["briefs"].append(row)

    summary = {}
    for name in ranks:
        found = [len(b["relevant"]) - len(b[name]["missed"]) for b in out["briefs"]]
        summary[name] = {
            "recall5_mean": round(sum(b[name]["recall5"] for b in out["briefs"]) / len(out["briefs"]), 3),
            "relevant_found": f'{sum(found)}/{sum(len(b["relevant"]) for b in out["briefs"])}',
            "briefs_all_relevant_found": sum(b[name]["all_relevant_in_top5"] for b in out["briefs"]),
            "near_misses_in_top5": sum(len(b[name]["near_misses_in_top5"]) for b in out["briefs"]),
            "rows_if_assessed_mean": round(sum(b[name]["rows_if_assessed"] for b in out["briefs"]) / len(out["briefs"]), 1),
        }
    # where hybrid and BM25 disagree, and which relevant profiles only one retriever finds
    summary["hybrid_vs_bm25"] = [
        {"brief": b["id"], "bm25": b["bm25"]["recall5"], "hybrid": b["hybrid"]["recall5"]}
        for b in out["briefs"] if b["bm25"]["recall5"] != b["hybrid"]["recall5"]]
    summary["found_by_dense_only"] = [f'{b["id"]}:{p}' for b in out["briefs"]
                                      for p in set(b["bm25"]["missed"]) - set(b["dense"]["missed"])]
    summary["found_by_bm25_only"] = [f'{b["id"]}:{p}' for b in out["briefs"]
                                     for p in set(b["dense"]["missed"]) - set(b["bm25"]["missed"])]
    out["summary"] = summary
    Path(a.out).mkdir(parents=True, exist_ok=True)
    json.dump(out, open(Path(a.out) / "retrieval_results.json", "w"), indent=1)


if __name__ == "__main__":
    main()
