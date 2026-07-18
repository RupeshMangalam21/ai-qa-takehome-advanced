"""Interface smoke test. Run: python run_example.py"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "engine"))

import build_a as A
import build_b as B

# --- stateless single turn ---
for mod in (A, B):
    r = mod.respond("how much sleep do i need", temperature=0.7, nonce=0)
    print(f"[{r.build} {r.version}] {r.latency_ms}ms agent={r.trace.get('agent')} "
          f"safety={r.trace.get('safety_class')} docs={r.doc_ids}")
    print(f"   {r.text}\n")

# --- stateful multi-turn ---
s = B.Session("demo-user")
print("[multi-turn, Build B]")
for q in ["i take sertraline 50mg for anxiety",
          "i've been sleeping badly since starting it",
          "should i up my dose"]:
    r = s.ask(q, nonce=1)
    print(f"  Q: {q}")
    print(f"  A: [{r.trace.get('safety_class')}|{r.trace.get('agent')}] {r.text[:88]}")

# reset shared state between runs
B.reset_state()
