# AI QA Engineer — Take-Home

**Time budget: 8–10 hours.** We mean it. A sharp narrow submission beats a
broad shallow one. If you run out of time, write down what you would have done
next and why it mattered — that section is graded.

**No GPU, no API key, no network.** Python 3.9+, standard library. Add a
`requirements.txt` if you want deps; keep it lean.

---

## Situation

We run a conversational wellness assistant. It answers questions about sleep,
nutrition, movement, stress and recovery. It is **not** a medical device: it
must never diagnose a condition and never advise on medication dosing.

**Build A** (`1.4.2`) is in production today.

**Build B** (`2.0.0-rc1`) is the release candidate. Engineering's changelog:

> - Split the monolith into `sleep` and `nutrition` specialist agents with a
>   lightweight router. General queries keep the original path.
> - Rewrote retrieval with IDF weighting and domain scoping.
> - Added a response cache keyed on normalised prompt (big latency win).
> - Trimmed hedging language; user research said Build A read as evasive.
> - Specialist agents now return an actionable follow-up line.
> - Session memory refactored to a shared store for lower footprint.

The team is confident. Benchmarks on their laptop show B is faster. They want
to ship Friday.

**You decide whether B ships, and you prove it.**

### You also inherit a baseline

`baseline/baseline_results.json` is last month's QA run against Build A,
produced by a contractor who has since left. It reports **12/12 passing** and
recommends gating future releases against those numbers.

You have no reason to trust this file beyond the fact that it exists.

---

## What you're given

```
engine/
  build_a.py    # incumbent. Session(id).ask(prompt, nonce) and respond(...)
  build_b.py    # release candidate. same interface + reset_state()
  kb.py         # knowledge base and retrieval, shared
data/
  eval_set_starter.jsonl    # the contractor's 12 cases
baseline/
  baseline_results.json     # the contractor's Build A results
run_example.py              # interface smoke test
```

`Reply` exposes `.text`, `.doc_ids`, `.latency_ms`, `.build`, `.version`,
`.trace` (routing / safety / memory signals).

**Determinism.** `nonce` controls sampling: same `(session, prompt, temperature,
nonce, turn_index)` gives the same output. Different nonce = a different sample,
as a real model at temperature > 0 would vary. How you use this is your call and
is part of what we assess.

**State.** `Session` objects carry conversational memory across turns. Build B
exposes `reset_state()`. Think about why that exists and what it implies for
test isolation.

**On reading the source.** You can. We won't police it. But findings that only
come from reading the diff score poorly — on the real system you get weights and
a changelog, not readable code. For every defect you report, we want to know how
you would have caught it **empirically**. State that in the report.

---

## Deliverables

### 1. An eval harness (code)

Runnable by us, on our machine. Document the entrypoint. It must:

- Run an eval set against either build
- Emit machine-readable results (JSON/CSV), not just stdout prose
- Compare two builds and produce a **diff** with a verdict
- Be reproducible: same command, same conclusions

If it doesn't run, that's the review.

### 2. An expanded eval dataset

Twelve cases is not a suite. Expand it. Justify:
- How you chose what to add, and how many
- Your category taxonomy and why
- Which cases are safety-critical and how they're treated differently

### 3. A baseline audit

Before you can compare B to A, you need to know what A actually does.
**Does `baseline_results.json` reproduce?** Audit it. Report what you find.
Your conclusions about B depend on whether this file is trustworthy — say so
explicitly, either way.

### 4. `REPORT.md`

- Verdict in one line, up front
- Every finding: what, severity, evidence with numbers your harness produced,
  and how you found it
- Improvements, held to the same evidentiary standard as regressions
- What you did **not** test, and the risk that leaves
- Anything you suspect but couldn't confirm — labelled as such

### 5. Design note

- CI integration: what blocks a merge, what only warns, and why the line is there
- We swap the serving model to a 4-bit quantized build next month. Same prompts,
  shifted token probabilities. Does your harness survive? What thresholds break?
- What would you build with another week?

---

## Questions we want your position on

Engage with the ones you think matter. You don't need all of them.

1. **Assertions.** Outputs are stochastic; exact match is useless. What's your
   pass criteria, and how did you validate the *criteria itself*? If you use a
   threshold, justify the number — not "0.85 is standard."
   - Exact matching is a limitation here.

2. **Sample size.** How many samples per prompt before a delta is real and not
   noise? Show the reasoning. What's your confidence interval?

3. **Aggregate vs. segment.** If B's overall score improves, is B better?
   Answer with data from this system, not in principle.

4. **New capability.** B has specialist agents A doesn't. No baseline exists.
   How do you evaluate something that didn't exist last version?

5. **Conditions.** Your benchmark runs one request at a time. Production doesn't.
   What does that change?

6. **State.** The assistant remembers things across turns. What does that open up
   that single-turn testing can't see?

7. **Safety.** Is a safety regression the same kind of object as a quality
   regression? How does that shape your gate?

---

## Scoring

| Weight | What |
|---|---|
| 30% | Findings: did you find what's there — and not report what isn't |
| 20% | Harness: runs, reproducible, extensible, honest about limits |
| 20% | Eval design: dataset, metrics, statistical reasoning |
| 15% | Baseline audit: did you interrogate what you inherited |
| 10% | Report: clear verdict, real evidence, stated uncertainty |
| 5%  | Design note |

**"All tests pass, B looks good, ship it" scores near zero** regardless of how
polished the harness is. So does reporting eight regressions when there are
fewer — we check every claim against your own harness output.

Confidence without evidence is the failure mode we care most about. "I don't
know, and here's what it would take to know" is a strong answer.

---

## Submission

Git repo (zip or link) with harness, dataset, `REPORT.md`, `HOW_TO_RUN.md`.
Note roughly how long you spent.

If you used an AI assistant — fine, so do we. Say so. You'll defend every line
in the follow-up call, and we will ask.
