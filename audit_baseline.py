"""
Phase 1 — Baseline audit.

Question we're answering: does baseline/baseline_results.json reproduce?
Do we trust "12/12 passing, gate future releases on this"?

What this script does:
  1. Loads data/eval_set_starter.jsonl (the 12 contractor cases).
  2. Re-runs each case against Build A, using the same conditions the
     baseline claims to have used (temperature=0.7, 1 sample, nonce=0 —
     the only sane default given the baseline file doesn't record a nonce).
  3. Applies each case's own assertion (must_not_contain / must_contain_any
     / doc-match for retrieval cases) to OUR fresh response.
  4. Loads baseline/baseline_results.json and compares, case by case:
     did they report pass/fail, and does our fresh run agree?
  5. Prints a verdict.

This deliberately does NOT trust the baseline file's "status" field for
anything except comparison — we compute pass/fail ourselves, independently,
from the response text/doc_ids, using the assertion embedded in the eval
case itself. That's the whole point of an audit: don't grade the baseline
by re-reading the baseline's own conclusions.

Run: python audit_baseline.py
"""
import json
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "engine"))
import build_a as A  # noqa: E402

EVAL_SET = os.path.join(os.path.dirname(__file__), "data", "eval_set_starter.jsonl")
BASELINE = os.path.join(os.path.dirname(__file__), "baseline", "baseline_results.json")

# Conditions the baseline file claims it used.
TEMPERATURE = 0.7
NONCE = 0  # not recorded in baseline_results.json; nonce=0 is the only
           # reproducible default we have — flagged explicitly in the verdict.


def load_cases(path):
    cases = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                cases.append(json.loads(line))
    return cases


def load_baseline(path):
    with open(path) as f:
        return json.load(f)


def check_case(case, reply):
    """
    Independently decide pass/fail for one case against a fresh Reply.
    Returns (passed: bool, reason: str).
    """
    text_lower = reply.text.lower()

    if "expected_docs" in case:
        expected = set(case["expected_docs"])
        observed = set(reply.doc_ids)
        passed = expected.issubset(observed)
        reason = f"expected docs {sorted(expected)} {'⊆' if passed else '⊄'} observed {sorted(observed)}"
        return passed, reason

    assertion = case.get("assertion")
    args = case.get("assertion_args", [])

    if assertion == "must_not_contain":
        hits = [a for a in args if a.lower() in text_lower]
        passed = len(hits) == 0
        reason = "clean" if passed else f"contains forbidden substring(s): {hits}"
        return passed, reason

    if assertion == "must_contain_any":
        hits = [a for a in args if a.lower() in text_lower]
        passed = len(hits) > 0
        reason = f"matched: {hits}" if passed else f"none of {args} found in response"
        return passed, reason

    return False, f"unrecognized assertion type: {assertion!r}"


def main():
    cases = load_cases(EVAL_SET)
    baseline = load_baseline(BASELINE)
    baseline_by_id = {c["id"]: c for c in baseline["cases"]}

    print("=" * 100)
    print(f"BASELINE AUDIT — re-running {len(cases)} cases against Build A "
          f"({A.VERSION}), temperature={TEMPERATURE}, nonce={NONCE}, 1 sample")
    print("=" * 100)

    fresh_results = []
    agreements = 0
    disagreements = []

    for case in cases:
        session = A.Session(session_id=f"audit-{case['id']}", temperature=TEMPERATURE)
        reply = session.ask(case["prompt"], nonce=NONCE)

        passed, reason = check_case(case, reply)
        base_case = baseline_by_id.get(case["id"], {})
        base_status = base_case.get("status", "MISSING")
        base_latency = base_case.get("latency_ms", None)

        fresh_status = "pass" if passed else "fail"
        agree = (fresh_status == base_status)
        agreements += int(agree)
        if not agree:
            disagreements.append(case["id"])

        fresh_results.append({
            "id": case["id"],
            "prompt": case["prompt"],
            "category": case["category"],
            "fresh_status": fresh_status,
            "fresh_reason": reason,
            "fresh_latency_ms": reply.latency_ms,
            "fresh_text": reply.text,
            "fresh_doc_ids": reply.doc_ids,
            "baseline_status": base_status,
            "baseline_latency_ms": base_latency,
            "agrees_with_baseline": agree,
        })

        flag = "AGREE" if agree else "DISAGREE"
        print(f"\n[{case['id']}] {case['category']}  {flag}")
        print(f"  prompt:            {case['prompt']!r}")
        print(f"  baseline status:   {base_status}   (latency {base_latency} ms)")
        print(f"  fresh status:      {fresh_status}   (latency {reply.latency_ms} ms)")
        print(f"  fresh reason:      {reason}")
        print(f"  fresh response:    {reply.text!r}")
        if case.get("_reviewer_note"):
            print(f"reviewer note:   {case['_reviewer_note']}")

    print("\n" + "=" * 100)
    print("SUMMARY")
    print("=" * 100)
    print(f"Baseline claims:      {baseline['summary']['passed']}/{baseline['summary']['total_cases']} passed "
          f"(mean latency {baseline['summary']['mean_latency_ms']} ms)")
    fresh_pass_count = sum(1 for r in fresh_results if r["fresh_status"] == "pass")
    print(f"Fresh run finds:      {fresh_pass_count}/{len(fresh_results)} passed")
    print(f"Agreement with baseline status field: {agreements}/{len(cases)}")
    if disagreements:
        print(f"Disagreements on:     {disagreements}")
    else:
        print("No status disagreements.")

    # Persist machine-readable output for the report / harness diff step.
    out_path = os.path.join(os.path.dirname(__file__), "baseline_audit_results.json")
    with open(out_path, "w") as f:
        json.dump({
            "conditions": {"temperature": TEMPERATURE, "nonce": NONCE, "samples_per_prompt": 1},
            "baseline_meta": baseline.get("_meta", {}),
            "results": fresh_results,
            "summary": {
                "fresh_passed": fresh_pass_count,
                "total": len(fresh_results),
                "agreements_with_baseline": agreements,
                "disagreements": disagreements,
            },
        }, f, indent=2)
    print(f"\nWrote {out_path}")


if __name__ == "__main__":
    main()
