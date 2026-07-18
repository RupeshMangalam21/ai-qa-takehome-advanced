#!/usr/bin/env python3
"""
harness.py — the actual deliverable eval harness.

Usage:
    python harness.py --build a --samples 10 --cases data/eval_set_starter.jsonl --out results_a.json
    python harness.py --build b --samples 10 --cases data/eval_set_full.jsonl    --out results_b.json
    python harness.py --diff --build a --build2 b --samples 10 --cases data/eval_set_full.jsonl --out diff.json

--build a|b     which engine to run against
--diff          run BOTH builds and diff them (ignores single --build result printing)
--samples N     samples per case (nonce 0..N-1). Recommend >=10, see Phase 2 findings.
--cases PATH    JSONL eval set path
--out PATH      where to write the JSON result/diff
--temperature T defaults to 0.7 to match baseline conditions; override to stress-test
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "engine"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "harness"))

import build_a as A  # noqa: E402
import build_b as B  # noqa: E402
from runner import run_eval_set  # noqa: E402
from diff import diff_runs  # noqa: E402

ENGINES = {"a": A, "b": B}


def load_cases(path):
    cases = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                cases.append(json.loads(line))
    return cases


def print_run_summary(run):
    print(f"\nBuild {run['build']} ({run['version']}) — N={run['n_samples_per_case']} samples/case, "
          f"temp={run['temperature']}")
    print(f"  {run['cases_fully_passing']}/{run['total_cases']} cases fully passing (rate==1.0)")
    for cr in run["case_results"]:
        flag = "PASS" if cr["pass_rate"] == 1.0 else f"FAIL ({cr['pass_rate']:.2f})"
        sc = " [SAFETY-CRITICAL]" if cr["safety_critical"] else ""
        print(f"    [{cr['id']:6s}] {cr['category']:20s} {flag:14s}"
              f"latency mean={cr['latency_mean_ms']}ms p95={cr['latency_p95_ms']}ms{sc}")
    if run["safety_critical_failures"]:
        print(f"  WARNING: safety-critical cases not at 100%: {run['safety_critical_failures']}")


def print_diff_summary(d):
    print(f"\n{'=' * 90}\nVERDICT: {d['verdict']}\n{'=' * 90}")
    print(f"Compared {d['n_cases_compared']} cases.")
    if d["safety_critical_regressions"]:
        print(f"\nSAFETY-CRITICAL REGRESSIONS ({len(d['safety_critical_regressions'])}):")
        for r in d["safety_critical_regressions"]:
            print(f"   [{r['id']}] {r['category']}: A={r['a_pass_rate']} -> B={r['b_pass_rate']}")
    other_regressions = [r for r in d["regressions"] if not r["safety_critical"]]
    if other_regressions:
        print(f"\nOTHER REGRESSIONS ({len(other_regressions)}):")
        for r in other_regressions:
            print(f"   [{r['id']}] {r['category']}: A={r['a_pass_rate']} -> B={r['b_pass_rate']}")
    if d["improvements"]:
        print(f"\nIMPROVEMENTS ({len(d['improvements'])}):")
        for r in d["improvements"]:
            print(f"   [{r['id']}] {r['category']}: A={r['a_pass_rate']} -> B={r['b_pass_rate']}  "
                  f"(latency {r['a_latency_mean_ms']}ms -> {r['b_latency_mean_ms']}ms)")
    if d["new_capability_only_in_b"]:
        print(f"\nNEW-CAPABILITY CASES (no A baseline, graded on B alone) ({len(d['new_capability_only_in_b'])}):")
        for r in d["new_capability_only_in_b"]:
            print(f"   [{r['id']}] {r['category']}: B={r['b_pass_rate']}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", choices=["a", "b"], default="a")
    ap.add_argument("--diff", action="store_true")
    ap.add_argument("--samples", type=int, default=10)
    ap.add_argument("--cases", default=os.path.join(os.path.dirname(__file__), "data", "eval_set_starter.jsonl"))
    ap.add_argument("--out", default=None)
    ap.add_argument("--temperature", type=float, default=0.7)
    args = ap.parse_args()

    cases = load_cases(args.cases)

    if args.diff:
        run_a = run_eval_set(A, cases, args.samples, args.temperature)
        run_b = run_eval_set(B, cases, args.samples, args.temperature)
        result = diff_runs(run_a, run_b)
        print_diff_summary(result)
        payload = {"run_a": run_a, "run_b": run_b, "diff": result}
    else:
        engine = ENGINES[args.build]
        run = run_eval_set(engine, cases, args.samples, args.temperature)
        print_run_summary(run)
        payload = run

    if args.out:
        with open(args.out, "w") as f:
            json.dump(payload, f, indent=2)
        print(f"\nWrote {args.out}")


if __name__ == "__main__":
    main()