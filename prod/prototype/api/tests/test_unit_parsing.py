"""Unit tests: reading the model's answers (step 2 labels and the proposed requirements)."""

import pytest

from nawat.prompts import parse, parse_requirements


@pytest.mark.parametrize(
    ("text", "label", "evidence"),
    [
        ('<think>long reasoning {not json}</think>\n{"label": "reusable", "evidence": "Q1.a"}', "reusable", "Q1.a"),
        ('{"label": "No Bearing", "evidence": null}', "no_bearing", None),
        ('{"label": "adaptable", "evidence": "none"}', "adaptable", None),
        ('{"label": "conflict", "evidence": ""}', "conflict", None),
    ],
)
def test_parse_valid_answers(text, label, evidence):
    assert parse(text) == {"label": label, "evidence": evidence}


@pytest.mark.parametrize(
    "text",
    [
        "",  # empty
        "<think>still thinking when the limit hit",  # cut off, no JSON
        '{"label": "maybe", "evidence": null}',  # a label outside the five
        '{"label": "reusable", "evidence": ',  # broken JSON
        "the answer is reusable",  # no JSON at all
    ],
)
def test_parse_rejects_invalid_answers(text):
    assert parse(text) is None


def test_parse_requirements_cleans_and_dedupes():
    text = (
        '<think>x</think>{"requirements": [{"text": "Detect helmets", "must": true}, {"text": "detect helmets"},'
        ' {"text": "ok"}, {"text": "Alert the site manager", "must": false}, "not a dict"]}'
    )
    assert parse_requirements(text) == [
        {"text": "Detect helmets", "mandatory": True},
        {"text": "Alert the site manager", "mandatory": False},
    ]


@pytest.mark.parametrize("text", ["", "no json here", '{"requirements": "a string"}', '{"other": []}', '{"requirements": [}'])
def test_parse_requirements_rejects_unreadable_lists(text):
    assert not parse_requirements(text)
