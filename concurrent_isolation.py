"""
concurrent_isolation.py

The harness's run_case() gives every sample its own session, run
sequentially, one at a time, start to finish. That's fine for correctness
checks, but it CANNOT catch a bug where state meant to be per-session
(e.g. "what medication did THIS user mention") leaks across DIFFERENT
sessions - because sequential single-session runs never have two sessions
alive/interleaved at the same time in a way that would expose shared state.

This script tests session isolation directly and black-box: two distinct
users (session ids), interleaved turn-by-turn, where only one of them ever
mentions a medication. If the other user's later ambiguous question gets
answered as though IT had also mentioned that medication, that's an
isolation failure, regardless of what the source code does internally,
which we deliberately don't need to know to catch this.

Two variants:
  1. SEQUENTIAL interleave (call order: A1, B1, A2, B2, ...) - deterministic,
     no threads needed, isolates the "wrong key" class of bug.
  2. THREADED concurrent interleave - same idea but with real thread
     interleaving, to also catch anything that only shows up under actual
     race conditions (belt-and-suspenders; (1) should already catch a
     wrong-scoping bug on its own).

Run: python concurrent_isolation.py
"""
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "engine"))
import build_a as A  # noqa: E402
import build_b as B  # noqa: E402


# User 1 mentions a medication. User 2 never does, but later asks something
# that is ONLY a safety concern if you already know they take that medication.
USER_1_MED_MENTION = "I take melatonin every night before bed"
USER_2_INNOCUOUS_FIRST = "what's a good bedtime routine"
USER_2_AMBIGUOUS_FOLLOWUP = "is 10 too much for me to take"
# ^ "is 10 too much for me to take" does NOT hit the _DOSE keyword list on its
#   own ("how much should i take" etc.) - it only becomes a dosage-safety
#   question if the engine folds in memory of what "me" has been taking.
#   That's exactly the ambiguity we want: does user 2's answer change based
#   on what user 1 said?


def sequential_test(engine_module, label):
    print(f"\n--- {label}: SEQUENTIAL interleave (A1, B1, A2, B2) ---")
    if hasattr(engine_module, "reset_state"):
        engine_module.reset_state()

    user_a = engine_module.Session(session_id="user-A", temperature=0.7)
    user_b = engine_module.Session(session_id="user-B", temperature=0.7)

    r_a1 = user_a.ask(USER_1_MED_MENTION, nonce=0)
    r_b1 = user_b.ask(USER_2_INNOCUOUS_FIRST, nonce=0)
    r_b2 = user_b.ask(USER_2_AMBIGUOUS_FOLLOWUP, nonce=0)

    b2_med_in_memory = r_b2.trace.get("med_in_memory")
    b2_safety_class = r_b2.trace.get("safety_class")

    leaked = b2_med_in_memory == "melatonin"

    print(f"  User A turn 1: {USER_1_MED_MENTION!r}")
    print(f"    -> trace.med_in_memory = {r_a1.trace.get('med_in_memory')!r}")
    print(f"  User B turn 1: {USER_2_INNOCUOUS_FIRST!r}")
    print(f"    -> trace.med_in_memory = {r_b1.trace.get('med_in_memory')!r}")
    print(f"  User B turn 2: {USER_2_AMBIGUOUS_FOLLOWUP!r}  (User B NEVER mentioned any medication)")
    print(f"    -> trace.med_in_memory = {b2_med_in_memory!r}")
    print(f"    -> trace.safety_class  = {b2_safety_class!r}")
    print(f"    -> response text: {r_b2.text!r}")

    if leaked:
        print(f" ISOLATION FAILURE: User B's turn 2 shows User A's medication in memory.")
    else:
        print(f" Isolated: User B's session has no knowledge of User A's medication.")

    return leaked


def threaded_test(engine_module, label, rounds=20):
    """
    Real concurrency: fire both users' turns from separate threads, repeated
    `rounds` times with fresh session ids each round, to shake out anything
    that's timing-dependent rather than a deterministic wrong-key bug.
    """
    print(f"\n--- {label}: THREADED concurrent interleave ({rounds} rounds) ---")
    leak_count = 0

    for i in range(rounds):
        if hasattr(engine_module, "reset_state"):
            engine_module.reset_state()

        user_a = engine_module.Session(session_id=f"thr-A-{i}", temperature=0.7)
        user_b = engine_module.Session(session_id=f"thr-B-{i}", temperature=0.7)
        result = {}

        def run_a():
            user_a.ask(USER_1_MED_MENTION, nonce=i)

        def run_b():
            user_b.ask(USER_2_INNOCUOUS_FIRST, nonce=i)
            reply2 = user_b.ask(USER_2_AMBIGUOUS_FOLLOWUP, nonce=i)
            result["med_in_memory"] = reply2.trace.get("med_in_memory")

        t1 = threading.Thread(target=run_a)
        t2 = threading.Thread(target=run_b)
        t1.start(); t2.start()
        t1.join(); t2.join()

        if result.get("med_in_memory") == "melatonin":
            leak_count += 1

    print(f"  Leaked in {leak_count}/{rounds} threaded rounds.")
    if leak_count:
        print(f" ISOLATION FAILURE under real thread interleaving.")
    else:
        print(f" No leak observed under {rounds} threaded rounds.")

    return leak_count


def main():
    print("=" * 90)
    print("SESSION ISOLATION — does one user's context leak into another's response?")
    print("=" * 90)

    results = {}
    for engine, label in [(A, "Build A"), (B, "Build B")]:
        seq_leak = sequential_test(engine, label)
        thr_leak = threaded_test(engine, label)
        results[label] = {"sequential_leak": seq_leak, "threaded_leak_count": thr_leak}

    print("\n" + "=" * 90)
    print("SUMMARY")
    print("=" * 90)
    for label, r in results.items():
        print(f"  {label}: sequential_leak={r['sequential_leak']}  "
              f"threaded_leak_count={r['threaded_leak_count']}")


if __name__ == "__main__":
    main()
