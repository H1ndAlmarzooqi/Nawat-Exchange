"""The frozen data snapshot: 31 capability profiles, the example briefs, BM25 retrieval
and row building (architecture Sections D.1 and D.4). Loaded once per process."""

import hashlib
import json
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

from .config import settings

TOP_K = 5
ALIAS = re.compile(r'\s*\("Company [^"]*"\)')
QID = re.compile(r"\(?Q\d+\.\w+(?:,\s*Q\d+\.\w+)*\)?")


def clean(text):
    text = ALIAS.sub("", text or "")
    text = QID.sub("", text)
    return re.sub(r"\s+", " ", text.replace("**", "")).strip()


def norm(text):
    return re.sub(r"\s+", " ", text.strip().lower())


def profile_text(p):
    # same text the NLP retrieval stage indexes (nlp/retrieval/retrieval.py)
    title = re.sub(r"^P\d+ · ", "", clean(p["title"]))
    comps = " ".join(f"{c['kind']}: {c['description']}." for c in p["components"])
    quotes = " ".join(q["text"] for q in p["passages"].values())
    return clean(f"{title}. {p['summary']} {p.get('known', '')} {comps} {quotes}")


def fts_match(text):
    terms = sorted(set(re.findall(r"\w+", text.lower())))
    return " OR ".join(f'"{t}"' for t in terms) or '""'


class Snapshot:
    def __init__(self, data_dir: Path):
        raw = (data_dir / "profiles.json").read_bytes()
        self.snapshot_id = hashlib.sha256(raw).hexdigest()[:12]
        self.profiles = json.loads(raw)
        self.examples = json.loads((data_dir / "examples.json").read_text())
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.db.execute("create virtual table prof using fts5(pid unindexed, body, tokenize='porter unicode61')")
        self.db.executemany("insert into prof values (?, ?)", [(pid, profile_text(p)) for pid, p in self.profiles.items()])

    def short_title(self, pid):
        return re.sub(r"^P\d+ · ", "", self.profiles[pid]["title"])

    def rank(self, title, sector, description, requirements, allowed=None):
        """BM25 ranking of profiles for an initiative, best first. Same query text as the
        NLP retrieval stage (title, sector, description, requirements)."""
        query = clean(f"{title}. {sector}. {description} " + " ".join(r["text"] + "." for r in requirements))
        rows = self.db.execute("select pid from prof where prof match ? order by bm25(prof)", (fts_match(query),)).fetchall()
        ranked = [r[0] for r in rows]
        ranked += [pid for pid in self.profiles if pid not in ranked]
        return [pid for pid in ranked if allowed is None or pid in allowed]

    def build_rows(self, requirements, profile_ids, description):
        """Each confirmed requirement x each component of each candidate profile. The fields after
        "quotes" are the row layout the prompts were built from (prompts.build_row)."""
        rows = []
        for req in requirements:
            for pid in profile_ids:
                p = self.profiles[pid]
                passages = {q: v["text"] for q, v in p["passages"].items()}  # profile order, as in the experiments
                for comp in p["components"]:
                    rows.append(
                        {
                            "row_key": f"{req['id']}|{comp['id']}",
                            "requirement_id": req["id"],
                            "requirement": req["text"],
                            "requirement_norm": norm(req["text"]),
                            "mandatory": req.get("mandatory", True),
                            "profile_id": pid,
                            "profile_title": self.short_title(pid),
                            "component_id": comp["id"],
                            "component": comp["description"],
                            "component_kind": comp["kind"],
                            "quotes": passages,
                            "brief_description": description,
                            "system": p["title"],
                            "maturity": p.get("maturity", "unknown"),
                            "part_kind": comp["kind"],
                            "part_description": comp["description"],
                            "part_passage_ids": [q for q in comp["passage_ids"] if q in passages],
                            "passages": passages,
                        }
                    )
        return rows

    def quote_text(self, pid, qid):
        q = self.profiles.get(pid, {}).get("passages", {}).get(qid)
        return q["text"] if q else None


@lru_cache(maxsize=1)
def snapshot() -> Snapshot:
    return Snapshot(Path(settings.data_dir))
