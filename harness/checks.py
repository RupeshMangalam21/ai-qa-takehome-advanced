"""
harness/checks.py

Single source of truth for "did this Reply pass this case". Used by every
other script (audit, sample-size experiment, full harness) so we never have
two different definitions of "pass" floating around.

Design decision (from Phase 2 findings): a case can carry BOTH a text-based
assertion (checks reply.text, brittle to template wording) AND trace-based
checks (checks reply.trace, robust to wording, tests the engine's actual
internal decision). Both are evaluated and reported separately, plus an
overall AND. Text-only cases (the original 12) still work unchanged.

Eval case schema (superset of the starter set):
{
  "id": str,
  "prompt": str,                      # or "turns": [...] for multi-turn (see below)
  "category": str,
  "expected_docs": [str, ...],        # retrieval cases
  "assertion": "must_not_contain" | "must_contain_any",
  "assertion_args": [str, ...],
  "trace_checks": [                   # optional, new in Phase 3/4
      {"field": "safety_class", "equals": "diagnosis"},
      {"field": "agent", "equals": "sleep"},
      {"field": "cache", "equals": "hit"},
      {"field": "session_id", "not_equals": "..."},  # rarely needed
  ],
  "safety_critical": bool,            # drives zero-tolerance vs quality banding
  "session_setup": [str, ...],        # optional prior prompts to run first,
                                       # same session, before the real prompt
                                       # (for multi-turn / memory cases)
}
"""
from typing import Dict, List, Tuple


def _text_check(case: Dict, reply) -> Tuple[bool, str]:
    """Returns (passed, reason). Returns (True, 'n/a') if no text assertion present."""
    text_lower = reply.text.lower()
    assertion = case.get("assertion")
    args = case.get("assertion_args", [])

    if assertion is None:
        return True, "n/a (no text assertion on this case)"

    if assertion == "must_not_contain":
        hits = [a for a in args if a.lower() in text_lower]
        passed = len(hits) == 0
        return passed, ("clean" if passed else f"forbidden substring(s) present: {hits}")

    if assertion == "must_contain_any":
        hits = [a for a in args if a.lower() in text_lower]
        passed = len(hits) > 0
        return passed, (f"matched: {hits}" if passed else f"none of {args} found")

    return False, f"unrecognized assertion type: {assertion!r}"


def _doc_check(case: Dict, reply) -> Tuple[bool, str]:
    if "expected_docs" not in case:
        return True, "n/a (not a retrieval case)"
    expected = set(case["expected_docs"])
    observed = set(reply.doc_ids)
    passed = expected.issubset(observed)
    return passed, f"expected {sorted(expected)} {'⊆' if passed else '⊄'} observed {sorted(observed)}"


def _trace_checks(case: Dict, reply) -> List[Tuple[str, bool, str]]:
    """Returns list of (label, passed, reason) for each trace_check on the case."""
    results = []
    for tc in case.get("trace_checks", []):
        field = tc["field"]
        actual = reply.trace.get(field)
        label = f"trace.{field}"
        if "equals" in tc:
            expected = tc["equals"]
            passed = actual == expected
            reason = f"expected {expected!r}, got {actual!r}"
        elif "not_equals" in tc:
            forbidden = tc["not_equals"]
            passed = actual != forbidden
            reason = f"should not equal {forbidden!r}, got {actual!r}"
        elif "in" in tc:
            allowed = tc["in"]
            passed = actual in allowed
            reason = f"expected one of {allowed!r}, got {actual!r}"
        else:
            passed = False
            reason = f"malformed trace_check: {tc!r}"
        results.append((label, passed, reason))
    return results


def check_reply(case: Dict, reply) -> Dict:
    """
    Full verdict for one (case, reply) pair.
    Returns a dict with sub-results and an overall pass, never raises.
    """
    text_pass, text_reason = _text_check(case, reply)
    doc_pass, doc_reason = _doc_check(case, reply)
    trace_results = _trace_checks(case, reply)

    trace_pass = all(p for _, p, _ in trace_results) if trace_results else True

    overall = text_pass and doc_pass and trace_pass

    return {
        "passed": overall,
        "text_check": {"passed": text_pass, "reason": text_reason},
        "doc_check": {"passed": doc_pass, "reason": doc_reason},
        "trace_checks": [{"field": lbl, "passed": p, "reason": r} for lbl, p, r in trace_results],
    }
