# How to run

All commands from this folder. Python 3, no dependencies beyond stdlib.

## 1. Baseline audit (Phase 1)
```
python audit_baseline.py
```
Re-runs the 12 contractor cases against Build A, independently recomputes
pass/fail, diffs against `baseline/baseline_results.json`. Writes
`baseline_audit_results.json`.

## 2. Sample-size stabilization experiment (Phase 2)
```
python sample_size_experiment.py
```
Runs every starter case at N=1,3,5,10,20,40 samples on both builds, reports
which cases have a pass rate that moves with N (flaky) vs. flat.

## 3. Session isolation test (dedicated probe, not part of the JSONL case set)
```
python concurrent_isolation.py
```
Two interleaved sessions, sequential and real-threaded, checking whether
one session's medication mention leaks into another's trace.

## 4. Main harness — single build
```
python harness.py --build a --samples 10 --cases data/eval_set_full.jsonl --out results_a.json
python harness.py --build b --samples 10 --cases data/eval_set_full.jsonl --out results_b.json
```

## 5. Main harness — diff mode (the verdict)
```
python harness.py --diff --samples 10 --cases data/eval_set_full.jsonl --out results/diff_final.json
```
Prints a verdict (`SHIP` / `SHIP WITH CONDITIONS` / `DO NOT SHIP`), lists
regressions (safety-critical called out separately), improvements, and any
new-capability-only-in-B cases. Everything in `REPORT.md` traces back to
this file or the logs in `results/`.

## Flags
- `--samples N` — samples per case (nonce 0..N-1). Recommend N≥10
  (N≥20 for safety-critical categories) — see `sample_size_experiment.py`
  output and REPORT.md §2 for why N=1 isn't defensible.
- `--cases PATH` — swap in `data/eval_set_starter.jsonl` to see the
  original 12-case verdict (`SHIP`) vs. `data/eval_set_full.jsonl` (19
  cases, `DO NOT SHIP`) — this contrast is itself the headline finding.
- `--temperature T` — defaults to 0.7 to match baseline conditions.

## Layout
```
engine/                 the two mock engines + shared KB (unmodified)
data/eval_set_starter.jsonl   original 12 cases
data/eval_set_full.jsonl      expanded 19-case set (this submission's additions)
harness/checks.py       shared pass/fail definition (text + doc-match + trace checks)
harness/runner.py       runs a case N times, aggregates pass rate + latency
harness/diff.py         classifies each case REGRESSION/IMPROVEMENT/UNCHANGED/NEW
harness.py              CLI entrypoint
audit_baseline.py        Phase 1 script
sample_size_experiment.py  Phase 2 script
concurrent_isolation.py     session-isolation probe
results/                logs and JSON output backing every claim in REPORT.md
REPORT.md               findings, verdict, evidence, gaps
DESIGN_NOTE.md          CI gating philosophy, model-swap risk, next-week plan
```
