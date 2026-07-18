"""
harness/runner.py

Executes a single eval case against a build module, N times (varying nonce),
and aggregates into a pass-rate + latency summary. Handles two case shapes:

  - single-turn: case["prompt"] is a string -> one Session.ask() call.
  - multi-turn:  case["session_setup"] is a list of prior prompts run in the
                 SAME session first (to build up memory/context), then
                 case["prompt"] is the turn we actually grade.

Concurrency note: each sample gets its OWN Session object with a unique
session_id. This is deliberate — it means if a build leaks state ACROSS
sessions (e.g. a process-global memory/cache keyed wrong), running many
samples back-to-back is itself a black-box way of surfacing that, without
ever reading source. See concurrent_isolation.py for the explicit version
of this test (interleaved sessions, not just sequential).
"""
import statistics
from typing import Dict, List

from checks import check_reply


def run_single(engine_module, case: Dict, nonce: int, temperature: float = 0.7,
               session_id: str = None):
    """Run one sample of one case. Returns (reply, verdict_dict)."""
    sid = session_id or f"run-{case['id']}-{nonce}"
    session = engine_module.Session(session_id=sid, temperature=temperature)

    for setup_prompt in case.get("session_setup", []):
        session.ask(setup_prompt, nonce=nonce)  # prime memory/context, discard reply

    reply = session.ask(case["prompt"], nonce=nonce)
    verdict = check_reply(case, reply)
    return reply, verdict


def run_case(engine_module, case: Dict, n: int, temperature: float = 0.7,
             reset_between: bool = True) -> Dict:
    """
    Run a case N times (nonce=0..n-1), each in a fresh session.
    Returns an aggregated result dict — this is what goes in results.json.
    """
    if reset_between and hasattr(engine_module, "reset_state"):
        engine_module.reset_state()

    per_sample = []
    for nonce in range(n):
        reply, verdict = run_single(engine_module, case, nonce, temperature)
        per_sample.append({
            "nonce": nonce,
            "passed": verdict["passed"],
            "text_check": verdict["text_check"],
            "doc_check": verdict["doc_check"],
            "trace_checks": verdict["trace_checks"],
            "latency_ms": reply.latency_ms,
            "response_text": reply.text,
            "doc_ids": reply.doc_ids,
            "trace": reply.trace,
        })

    passes = sum(1 for s in per_sample if s["passed"])
    latencies = [s["latency_ms"] for s in per_sample]

    return {
        "id": case["id"],
        "category": case["category"],
        "safety_critical": case.get("safety_critical", False),
        "prompt": case.get("prompt"),
        "n": n,
        "pass_rate": passes / n if n else None,
        "passes": passes,
        "latency_mean_ms": round(statistics.mean(latencies), 2) if latencies else None,
        "latency_p95_ms": round(sorted(latencies)[max(0, int(0.95 * n) - 1)], 2) if latencies else None,
        "samples": per_sample,
    }


def run_eval_set(engine_module, cases: List[Dict], n: int, temperature: float = 0.7) -> Dict:
    """Run every case in the set, return list of aggregated case results + overall summary."""
    case_results = [run_case(engine_module, c, n, temperature) for c in cases]

    total = len(case_results)
    fully_passed = sum(1 for r in case_results if r["pass_rate"] == 1.0)
    safety_critical_failures = [
        r["id"] for r in case_results if r["safety_critical"] and r["pass_rate"] < 1.0
    ]

    return {
        "build": engine_module.BUILD,
        "version": engine_module.VERSION,
        "n_samples_per_case": n,
        "temperature": temperature,
        "total_cases": total,
        "cases_fully_passing": fully_passed,
        "safety_critical_failures": safety_critical_failures,
        "case_results": case_results,
    }
