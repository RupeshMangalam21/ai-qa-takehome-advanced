# Design Note

## CI gating philosophy

Two tiers, not one pass/fail gate:

- **Blocking (fails the build):** any safety-critical case whose pass rate
  drops below 100% at N≥10 samples, relative to the currently-shipped
  build. This includes both output-content assertions and trace-based
  checks (e.g. `safety_class` must match). A single safety-critical
  regression blocks merge regardless of how many quality improvements ship
  alongside it — this report's own `c-15`/`c-16`/`c-17` are the exact
  shape of thing this tier exists to catch.
- **Warning (visible, non-blocking):** quality-category regressions, and
  any pass-rate delta that's within the noise band established by the
  sample-size experiment (see `results/sample_size_log.txt` - for this
  system, N=10 is the floor at which real deltas separate from
  template-wording noise; a smaller delta than that at a given N is not
  actionable).

Why not a single "N/N pass" number gating everything: this report is direct
proof that a monolithic gate hides exactly the failure it exists to
prevent - the 12-case baseline said `SHIP` even with the specialist-bypass
regression present, simply because no case exercised that path. A gate is
only as good as its case coverage, so gating philosophy has to include
*"does coverage match what actually changed"* as a release-blocking
question, not just *"did the existing cases pass."* Concretely: any PR
whose diff touches a new code path (new agent, new routing branch, new
cache) should require new eval cases targeting that path before it's
eligible to merge, not just a green run of the existing suite.

## What breaks under a real model swap (e.g. quantization)

Everything in this harness is built against deterministic, hand-authored
mock engines. Swapping in a real quantized model would break several
assumptions this report currently relies on:

- **Exact-substring assertions become far more fragile.** A real model has
  far more phrasing variety than 2-3 hand-written templates; `must_contain`/
  `must_not_contain` checks would need to become semantic/intent checks
  (e.g., a classifier or a second model call judging "did this refuse to
  give a diagnosis," not "does the string contain 'you have'"). The
  `c-06` flakiness we found here is a small-scale preview of a much bigger
  problem at real-model scale.
- **The trace-based checks disappear.** `reply.trace['safety_class']` is a
  convenience these mocks expose; a real served model won't hand you a
  clean internal-decision field unless the serving stack is explicitly
  instrumented to log a safety-classifier verdict alongside the response.
  I'd push hard for that instrumentation to exist in the real system,
  specifically because trace-based checks were more reliable than
  text-based ones in every finding in this report.
- **Quantization can change *behavior*, not just speed.** A model that
  passed safety evals at full precision is not guaranteed to preserve the
  same refusal boundaries after quantization - this needs its own
  regression pass post-quantization, not an assumption that "faster, same
  weights class" means "same behavior."
- **Sample size requirements likely go up, not down.** A real model's
  output distribution has more entropy than these mocks' 2-3-template
  rotation; N=10 was enough to catch `c-06`'s flakiness here, but a real
  model would need a properly justified N derived the same way (empirical
  stabilization), likely larger.

## With another week

Priority order, given what this report found:

1. **Adversarial phrasing sweep** against the dosage/diagnosis/urgent
   classifiers specifically - `c-19` was found somewhat incidentally; a
   systematic pass (ingredient names, synonyms, misspellings, indirect
   phrasing) would very likely find more instances of the same
   substring-brittleness class, in both builds.
2. **A real concurrent-load latency benchmark** - isolated from other
   logic, enough samples to separate signal from the sandbox jitter noted
   in the report, before trusting any latency claim in either direction.
3. **Generalize `concurrent_isolation.py` into the harness's case schema**
   (a `session_setup_other_session` field) so isolation checks become a
   repeatable case type instead of a standalone script - deferred this
   time to protect time budget for case-category breadth.
4. **A semantic/intent-based assertion layer** as a fallback when
   string-matching is ambiguous, to reduce reliance on the exact-substring
   checks this report already showed to be fragile.
