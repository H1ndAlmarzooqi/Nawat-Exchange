"""Unit tests: settings validation, password hashing, and the BM25 snapshot."""

import pytest

from nawat import config
from nawat.seed import check_password, hash_password
from nawat.snapshot import clean, fts_match, snapshot


def test_missing_secret_stops_with_the_variable_name(monkeypatch):
    monkeypatch.delenv("NAWAT_DEMO_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="NAWAT_DEMO_PASSWORD is not set"):
        config.Settings()


def test_empty_secret_counts_as_missing(monkeypatch):
    monkeypatch.setenv("NAWAT_DSN", "")
    with pytest.raises(RuntimeError, match="NAWAT_DSN"):
        config.Settings()


def test_unknown_backend_is_refused(monkeypatch):
    monkeypatch.setenv("NAWAT_BACKEND", "cloud")
    with pytest.raises(RuntimeError, match="NAWAT_BACKEND must be one of"):
        config.Settings()


def test_password_hash_round_trip_and_salt():
    h = hash_password("correct horse")
    assert check_password("correct horse", h)
    assert not check_password("wrong horse", h)
    assert hash_password("correct horse") != h  # a new salt each time


def test_clean_removes_company_alias_and_question_ids():
    assert clean('Fraud leads ("Company Allegheny") from (Q2.a, Q3.b) **data**') == "Fraud leads from data"


@pytest.mark.parametrize("text", ['"; DROP TABLE prof; --', "AND OR NOT NEAR", "*", ""])
def test_fts_query_is_always_quoted_terms(text):
    q = fts_match(text)
    assert all(part.startswith('"') and part.endswith('"') for part in q.split(" OR "))
    snapshot().db.execute("select pid from prof where prof match ?", (q,)).fetchall()  # never a syntax error


def test_b13_ranks_the_five_systems_experiment_1_used():
    s = snapshot()
    ex = next(e for e in s.examples if e["id"] == "B13")
    top5 = s.rank(ex["title"], ex["sector"], ex["description"], ex["requirements"])[:5]
    assert top5 == ["P24", "P11", "P1", "P10", "P2"]


def test_rank_returns_every_profile_once():
    s = snapshot()
    ranked = s.rank("anything", "", "unrelated words", [])
    assert sorted(ranked) == sorted(s.profiles) and len(set(ranked)) == len(ranked)


def test_b13_builds_100_rows_one_per_requirement_and_part():
    s = snapshot()
    ex = next(e for e in s.examples if e["id"] == "B13")
    reqs = [dict(r, id=f"R{n}") for n, r in enumerate(ex["requirements"], 1)]
    rows = s.build_rows(reqs, ["P24", "P11", "P1", "P10", "P2"], ex["description"])
    assert len(rows) == 100 and len({r["row_key"] for r in rows}) == 100


def test_ranking_is_the_same_when_many_requests_rank_at_once():
    """The API ranks in its request threads on one shared SQLite connection; overlapping queries once
    returned a None score (HTTP 500 with 10 checks started at once)."""
    from concurrent.futures import ThreadPoolExecutor

    s = snapshot()
    ex = next(e for e in s.examples if e["id"] == "B13")
    args = (ex["title"], ex["sector"], ex["description"], ex["requirements"])
    expected = s.rank_scored(*args)
    with ThreadPoolExecutor(16) as pool:
        results = list(pool.map(lambda _: s.rank_scored(*args), range(400)))
    assert all(r == expected for r in results)
