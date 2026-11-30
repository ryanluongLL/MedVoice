"""
pricing/test_eval_scoring.py
Unit tests for the eval scoring logic. These use fake matcher results,
so they don't need benchmark.db.
"""
from eval_matcher import load_cases, returned_codes, score_case, summarize


def in_scope(acceptable):
    return {"id": "t", "kind": "in_scope", "query": "q", "acceptable": set(acceptable)}


def out_scope(kind):
    return {"id": "t", "kind": kind, "query": "q", "acceptable": set()}


def confident(code):
    return {"status": "confident", "code": code, "description": "", "score": 0.9}


def shortlist(*codes):
    return {"status": "needs_selection",
            "candidates": [{"code": c, "description": "", "score": 0.5} for c in codes]}


def test_returned_codes_keeps_order():
    assert returned_codes(shortlist("a", "b", "c")) == ["a", "b", "c"]
    assert returned_codes(confident("a")) == ["a"]
    assert returned_codes({"status": "low_confidence", "score": 0.1}) == []


def test_confident_correct_is_top1():
    assert score_case(in_scope(["99213"]), confident("99213")) == "top1_correct"


def test_confident_wrong():
    assert score_case(in_scope(["99213"]), confident("99214")) == "confident_wrong"


def test_shortlist_with_answer_first_is_top1():
    assert score_case(in_scope(["71046"]), shortlist("71046", "71047")) == "top1_correct"


def test_shortlist_with_answer_later_is_in_shortlist():
    assert score_case(in_scope(["71046"]), shortlist("71045", "71046")) == "in_shortlist"


def test_shortlist_without_answer_is_shortlist_wrong():
    assert score_case(in_scope(["71046"]), shortlist("73100", "73110")) == "shortlist_wrong"


def test_low_confidence_on_in_scope_is_abstained():
    assert score_case(in_scope(["12001"]), {"status": "low_confidence", "score": 0.2}) == "abstained"


def test_lab_with_matching_category_is_explained():
    result = {"status": "unsupported", "category": "lab", "reason": ""}
    assert score_case(out_scope("lab"), result) == "declined_explained"


def test_lab_with_low_confidence_is_plain_decline():
    assert score_case(out_scope("lab"), {"status": "low_confidence", "score": 0.1}) == "declined"


def test_not_curated_confident_is_false_accept():
    assert score_case(out_scope("not_curated"), confident("73560")) == "confident_false_accept"


def test_not_curated_shortlist_is_false_accept():
    assert score_case(out_scope("not_curated"), shortlist("73100", "73110")) == "shortlist_false_accept"


def test_summary_rates():
    rows = [
        {"case": in_scope(["a"]), "outcome": "top1_correct"},
        {"case": in_scope(["a"]), "outcome": "in_shortlist"},
        {"case": in_scope(["a"]), "outcome": "confident_wrong"},
        {"case": in_scope(["a"]), "outcome": "abstained"},
        {"case": out_scope("unrelated"), "outcome": "declined"},
        {"case": out_scope("unrelated"), "outcome": "confident_false_accept"},
    ]
    s = summarize(rows)
    assert s["top1_accuracy"] == 0.25
    assert s["shortlist_recall"] == 0.5
    assert s["confident_wrong"] == 1
    assert s["decline_rate"] == 0.5
    assert s["confident_false_accept"] == 1


def test_eval_file_is_valid():
    cases = load_cases()
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)), "case ids must be unique"
    for c in cases:
        assert c["kind"] in {"in_scope", "not_curated", "lab", "preventive", "unrelated"}
        if c["kind"] == "in_scope":
            assert c["acceptable"], f"{c['id']} is in scope but lists no acceptable codes"
        else:
            assert not c["acceptable"], f"{c['id']} is out of scope but lists codes"