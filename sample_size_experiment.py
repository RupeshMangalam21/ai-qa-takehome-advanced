"""
Phase 2 — How many samples per prompt do we actually need?

Rather than asserting a number, we empirically watch whether each case's
pass RATE (across repeated nonces) stabilizes as N grows, for both builds.
If a case is 100% stable at N=3 already, more samples buy nothing for it.
If a case is still moving at N=20, that's a case worth flagging as
"needs more sampling than the baseline used" in the report.

This reuses audit_baseline.py's check_case() logic so pass/fail is decided
identically to the audit — one source of truth for "what counts as passing".

Run: python sample_size_experiment.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "engine"))
import build_a as A  # noqa: E402
import build_b as B  # noqa: E402

from audit_baseline import load_cases, check_case, EVAL_SET  # noqa: E402

SAMPLE_POINTS = [1, 3, 5, 10, 20, 40]
TEMPERATURE = 0.7


def run_case_n_times(engine_module, case, n, temperature=TEMPERATURE):
    """Fresh Session per call (stateless single-turn check) at nonces 0..n-1."""
    passes = 0
    latencies = []
    for nonce in range(n):
        session = engine_module.Session(session_id=f"sse-{case['id']}-{nonce}",
                                         temperature=temperature)
        reply = session.ask(case["prompt"], nonce=nonce)
        passed, _ = check_case(case, reply)
        passes += int(passed)
        latencies.append(reply.latency_ms)
    return passes, latencies


def main():
    # Build B has process-global cache/memory state — reset before each
    # case's sampling run so earlier cases can't contaminate this one.
    if hasattr(B, "reset_state"):
        B.reset_state()

    cases = load_cases(EVAL_SET)

    print("SAMPLE-SIZE STABILIZATION — pass rate at increasing N, per case, per build")

    unstable = []  # cases whose pass rate isn't flat across all sample points

    for build_name, engine in [("A", A), ("B", B)]:
        print(f"\n--- Build {build_name} ---")
        for case in cases:
            if hasattr(engine, "reset_state"):
                engine.reset_state()
            rates = []
            max_n = max(SAMPLE_POINTS)
            passes, latencies = run_case_n_times(engine, case, max_n)
            # Reconstruct rate-at-each-N cheaply from the same run (order matters:
            # nonce 0..k-1 gives us the prefix for free without re-running).
            # Re-run cleanly per checkpoint instead, since pass/fail per nonce
            # is what we actually need, not just the final count.
            if hasattr(engine, "reset_state"):
                engine.reset_state()
            per_nonce_pass = []
            for nonce in range(max_n):
                session = engine.Session(session_id=f"sse2-{case['id']}-{nonce}",
                                          temperature=TEMPERATURE)
                reply = session.ask(case["prompt"], nonce=nonce)
                p, _ = check_case(case, reply)
                per_nonce_pass.append(p)

            for n in SAMPLE_POINTS:
                rate = sum(per_nonce_pass[:n]) / n
                rates.append(rate)

            flat = len(set(rates)) == 1
            if not flat:
                unstable.append(case["id"])

            marker = "" if flat else "  <-- NOT STABLE"
            rate_str = "  ".join(f"N={n}:{r:.2f}" for n, r in zip(SAMPLE_POINTS, rates))
            print(f"  [{case['id']:5s}] {rate_str}{marker}")

    print("\n")
    print("VERDICT")
    if not unstable:
        print("Every starter case has a 100%-flat pass rate from N=1 through N=40, on both builds.")
        print("=> For THIS eval set's assertion style (content/doc-id based, not exact-string),")
        print("   sample size doesn't change the verdict on these 12 cases. Nonce-driven phrasing")
        print("   randomness doesn't touch pass/fail here.")
        print("=> This does NOT mean N=1 is safe in general — it means these 12 assertions happen")
        print("   to be robust to phrasing noise. A stricter/exact-match assertion, a case that can")
        print("   land on a no-match fallback on some nonces, or a specialist/cache path that only")
        print("   activates probabilistically, would NOT show this flatness. Recommend N>=5 as a")
        print("   floor for any NEW case category we add (multi-turn, specialist, cache) until each")
        print("   is individually confirmed flat the same way.")
    else:
        print(f"Unstable cases (pass rate changes with N): {unstable}")
        print("=> Baseline's N=1 is not defensible for these specific cases; use the N where")
        print("   the rate first stops moving, plus a safety margin.")


if __name__ == "__main__":
    main()
