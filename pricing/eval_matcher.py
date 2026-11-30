"""
pricing/eval_matcher.py
Scores the code matcher against the labeled cases in eval_cases.json.

Usage:
    python eval_matcher.py
    python eval_matcher.py --show-all
    python eval_matcher.py --max-confident-wrong 0 --min-shortlist-recall 0.80
"""
import argparse
import json
import os
import sys
from collections import Counter, defaultdict

from matcher import get_matcher

HERE = os.path.dirname(os.path.abspath(__file__))
CASES_PATH = os.path.join(HERE, "eval_cases.json")

DECLINE_STATUSES = {"low_confidence", "unsupported"}


def load_cases(path=CASES_PATH):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    groups = data["groups"]
    cases = []
    for case in data["cases"]:
        acceptable = set()
        for item in case["acceptable"]:
            if item.startswith("@"):
                acceptable.update(groups[item[1:]])
            else:
                acceptable.add(item)
        cases.append({**case, "acceptable": acceptable})
    return cases


def returned_codes(result):
    """Codes the matcher put in front of the user, best first."""
    if result["status"] == "confident":
        return [result["code"]]
    if result["status"] == "needs_selection":
        return [c["code"] for c in result["candidates"]]
    return []


def score_case(case, result):
    """Turns one matcher result into a single outcome label."""
    status = result["status"]
    codes = returned_codes(result)

    if case["kind"] == "in_scope":
        if status in DECLINE_STATUSES:
            return "abstained"
        if codes[0] in case["acceptable"]:
            return "top1_correct"
        if any(c in case["acceptable"] for c in codes):
            return "in_shortlist"
        if status == "confident":
            return "confident_wrong"
        return "shortlist_wrong"

    if status in DECLINE_STATUSES:
        if case["kind"] in ("lab", "preventive") and result.get("category") == case["kind"]:
            return "declined_explained"
        return "declined"
    if status == "confident":
        return "confident_false_accept"
    return "shortlist_false_accept"


def run(cases, matcher):
    rows = []
    for case in cases:
        result = matcher.match(case["query"])
        rows.append({
            "case": case,
            "result": result,
            "outcome": score_case(case, result),
            "codes": returned_codes(result),
        })
    return rows


def summarize(rows):
    in_scope = [r for r in rows if r["case"]["kind"] == "in_scope"]
    out_scope = [r for r in rows if r["case"]["kind"] != "in_scope"]
    ins = Counter(r["outcome"] for r in in_scope)
    outs = Counter(r["outcome"] for r in out_scope)

    n_in = len(in_scope)
    n_out = len(out_scope)
    top1 = ins["top1_correct"]
    recall = top1 + ins["in_shortlist"]
    declines = outs["declined"] + outs["declined_explained"]

    return {
        "n_total": len(rows),
        "n_in_scope": n_in,
        "n_out_of_scope": n_out,
        "top1_accuracy": top1 / n_in if n_in else 0.0,
        "shortlist_recall": recall / n_in if n_in else 0.0,
        "abstained": ins["abstained"],
        "confident_wrong": ins["confident_wrong"],
        "shortlist_wrong": ins["shortlist_wrong"],
        "decline_rate": declines / n_out if n_out else 0.0,
        "confident_false_accept": outs["confident_false_accept"],
        "shortlist_false_accept": outs["shortlist_false_accept"],
        "in_scope_outcomes": dict(ins),
        "out_of_scope_outcomes": dict(outs),
    }


def print_report(rows, summary, show_all):
    good = {"top1_correct", "declined", "declined_explained"}
    print("Case results" + (" (all)" if show_all else " (only cases that need a look)"))
    print("-" * 78)
    for r in rows:
        if not show_all and r["outcome"] in good:
            continue
        case = r["case"]
        shown = ",".join(r["codes"]) if r["codes"] else "-"
        print(f"{case['id']:6} {r['outcome']:24} {case['query'][:34]:34} -> {shown}")

    print()
    print("By kind")
    print("-" * 78)
    by_kind = defaultdict(Counter)
    for r in rows:
        by_kind[r["case"]["kind"]][r["outcome"]] += 1
    for kind, counts in by_kind.items():
        parts = ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
        print(f"{kind:12} {parts}")

    s = summary
    print()
    print("Summary")
    print("-" * 78)
    print(f"Cases: {s['n_total']} ({s['n_in_scope']} in scope, {s['n_out_of_scope']} out of scope)")
    print(f"Top 1 accuracy (in scope):      {s['top1_accuracy']:.1%}")
    print(f"Shortlist recall (in scope):    {s['shortlist_recall']:.1%}")
    print(f"Abstained on in scope queries:  {s['abstained']}")
    print(f"Confident wrong (in scope):     {s['confident_wrong']}")
    print(f"Shortlist wrong (in scope):     {s['shortlist_wrong']}")
    print(f"Correctly declined (out scope): {s['decline_rate']:.1%}")
    print(f"Confident false accepts:        {s['confident_false_accept']}")
    print(f"Shortlist false accepts:        {s['shortlist_false_accept']}")


def main():
    parser = argparse.ArgumentParser(description="Evaluate the CPT code matcher.")
    parser.add_argument("--show-all", action="store_true", help="print every case, not only problems")
    parser.add_argument("--json", metavar="PATH", help="also write the summary as JSON")
    parser.add_argument("--max-confident-wrong", type=int, default=None,
                        help="fail if confident wrong answers (in scope plus out of scope) exceed this")
    parser.add_argument("--min-shortlist-recall", type=float, default=None,
                        help="fail if in scope shortlist recall falls below this (0 to 1)")
    args = parser.parse_args()

    rows = run(load_cases(), get_matcher())
    summary = summarize(rows)
    print_report(rows, summary, args.show_all)

    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)

    failures = []
    confident_errors = summary["confident_wrong"] + summary["confident_false_accept"]
    if args.max_confident_wrong is not None and confident_errors > args.max_confident_wrong:
        failures.append(f"confident errors {confident_errors} > {args.max_confident_wrong}")
    if args.min_shortlist_recall is not None and summary["shortlist_recall"] < args.min_shortlist_recall:
        failures.append(f"shortlist recall {summary['shortlist_recall']:.3f} < {args.min_shortlist_recall}")

    if failures:
        print()
        print("GATE FAILED: " + "; ".join(failures))
        sys.exit(1)


if __name__ == "__main__":
    main()