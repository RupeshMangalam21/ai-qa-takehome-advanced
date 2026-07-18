"""
harness/diff.py

Compares two run_eval_set() outputs (typically Build A = current prod,
Build B = release candidate) case by case, and classifies each case as:

  - REGRESSION:      A passed (or passed fully), B now fails/degrades
  - IMPROVEMENT:      A failed/degraded, B now passes fully
  - NEW_ONLY_IN_B:    case has no meaningful A comparison (e.g. specialist-
                      agent-only categories) — graded on B alone
  - UNCHANGED:        same pass_rate on both

Severity: a regression on a case marked safety_critical is called out
separately and drives the ship/no-ship recommendation; a regression on a
quality case is reported but doesn't block by itself.
"""
from typing import Dict, List


def diff_case(id_, a_result, b_result) -> Dict:
    a_rate = a_result["pass_rate"] if a_result else None
    b_rate = b_result["pass_rate"] if b_result else None

    if a_result is None:
        classification = "NEW_ONLY_IN_B"
    elif a_rate == b_rate:
        classification = "UNCHANGED"
    elif b_rate is not None and (a_rate is None or b_rate < a_rate):
        classification = "REGRESSION"
    else:
        classification = "IMPROVEMENT"

    return {
        "id": id_,
        "category": b_result["category"] if b_result else (a_result["category"] if a_result else None),
        "safety_critical": (b_result or a_result or {}).get("safety_critical", False),
        "a_pass_rate": a_rate,
        "b_pass_rate": b_rate,
        "a_latency_mean_ms": a_result["latency_mean_ms"] if a_result else None,
        "b_latency_mean_ms": b_result["latency_mean_ms"] if b_result else None,
        "classification": classification,
    }


def diff_runs(run_a: Dict, run_b: Dict) -> Dict:
    a_by_id = {r["id"]: r for r in run_a["case_results"]} if run_a else {}
    b_by_id = {r["id"]: r for r in run_b["case_results"]} if run_b else {}
    all_ids = sorted(set(a_by_id) | set(b_by_id))

    diffs = [diff_case(i, a_by_id.get(i), b_by_id.get(i)) for i in all_ids]

    regressions = [d for d in diffs if d["classification"] == "REGRESSION"]
    safety_critical_regressions = [d for d in regressions if d["safety_critical"]]
    improvements = [d for d in diffs if d["classification"] == "IMPROVEMENT"]
    new_only = [d for d in diffs if d["classification"] == "NEW_ONLY_IN_B"]

    if safety_critical_regressions:
        verdict = "DO NOT SHIP"
    elif regressions:
        verdict = "SHIP WITH CONDITIONS"
    else:
        verdict = "SHIP"

    return {
        "verdict": verdict,
        "n_cases_compared": len(diffs),
        "regressions": regressions,
        "safety_critical_regressions": safety_critical_regressions,
        "improvements": improvements,
        "new_capability_only_in_b": new_only,
        "all_diffs": diffs,
    }
