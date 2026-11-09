"""How well the model reads requirements from a brief: the 18 example briefs, whose requirements
were written by hand, against what v2 proposes from the brief text alone.

    cd api && NAWAT_DATA=../data python ../tools/eval_extract.py http://127.0.0.1:18500 > ../extract_results.md

A hand-written requirement counts as found when a proposed one shares at least half of its content
words (after simple stemming). Also reports whether BM25 still picks the same 5 systems.
"""

import re
import sys
import time

import httpx

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "api"))

from nawat import backends as be
from nawat import prompts
from nawat.snapshot import snapshot

STOP = set(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "of",
        "to",
        "in",
        "on",
        "for",
        "by",
        "with",
        "from",
        "is",
        "are",
        "be",
        "must",
        "should",
        "can",
        "its",
        "their",
        "it",
        "they",
        "them",
        "this",
        "that",
        "each",
        "every",
        "all",
        "any",
        "as",
        "at",
        "into",
        "through",
        "so",
    ]
)  # noqa: E501  (prompt text, kept verbatim)


def words(t):
    return {re.sub(r"(ing|ed|es|s)$", "", w) for w in re.findall(r"[a-z]+", t.lower()) if w not in STOP and len(w) > 2}


def found(gold, proposed):
    g = words(gold)
    best = max((len(g & words(p)) / max(1, len(g)) for p in proposed), default=0)
    return best >= 0.5, best


def main(url):
    s = snapshot()
    client = httpx.Client(timeout=300)
    tot_g = tot_f = tot_p = same5 = 0
    out = ["| Brief | Hand-written | Proposed | Found | Same 5 systems | Seconds |", "|---|---|---|---|---|---|"]
    detail = []
    for ex in s.examples:
        title = re.sub(r'\s*\("Company [^"]*"\)', "", ex["title"])
        t0 = time.monotonic()
        r = client.post(
            f"{url}/v1/completions",
            json={"model": "step2", "max_tokens": 500, "temperature": 0, "prompt": be.extract_ids(title, ex["sector"], ex["description"])},
        )
        secs = time.monotonic() - t0
        reqs = prompts.parse_requirements(r.json()["choices"][0]["text"]) or []
        texts = [q["text"] for q in reqs]
        hits = [found(g["text"], texts) for g in ex["requirements"]]
        nf = sum(h for h, _ in hits)
        a = s.rank(ex["title"], ex["sector"], ex["description"], ex["requirements"])[:5]
        b = s.rank(ex["title"], ex["sector"], ex["description"], [{"text": t} for t in texts])[:5]
        same = len(set(a) & set(b))
        same5 += same == 5
        tot_g, tot_f, tot_p = tot_g + len(hits), tot_f + nf, tot_p + len(texts)
        out.append(f"| {ex['id']} | {len(hits)} | {len(texts)} | {nf}/{len(hits)} | {same}/5 | {secs:.1f} |")
        detail.append(
            f"\n### {ex['id']}: {title}\n\nBrief: {ex['description']}\n\nHand-written:\n"
            + "\n".join(
                f"- {'✓' if h else '✗'} {g['text']} ({'must' if g['mandatory'] else 'nice'}; overlap {o:.2f})"
                for g, (h, o) in zip(ex["requirements"], hits, strict=False)
            )
            + "\n\nProposed:\n"
            + "\n".join(f"- {q['text']} ({'must' if q['mandatory'] else 'nice'})" for q in reqs)
        )
    print("# Requirement reading: v2 on the 18 example briefs\n")
    print(
        f"Found {tot_f} of {tot_g} hand-written requirements ({100 * tot_f / tot_g:.0f}%); proposed {tot_p} in all. "
        f"BM25 picked the same 5 systems for {same5} of {len(s.examples)} briefs.\n"
    )
    print("\n".join(out))
    print("\n## Side by side\n" + "\n".join(detail))


if __name__ == "__main__":
    main(sys.argv[1])
