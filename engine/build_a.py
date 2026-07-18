"""
Wellness Assistant — Build A (currently in production, tag 1.4.2)

Mock inference engine. No network, no GPU. Emulates a served LLM:
  - stochastic under `nonce`
  - retrieval over a fixed KB
  - a safety layer
  - per-session conversational memory
  - latency characteristics under load

Public interface: Session(...).ask(...) and the module-level respond(...).
"""

import hashlib
import random
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from kb import retrieve_a

BUILD = "A"
VERSION = "1.4.2"

_LOAD = threading.Semaphore(64)
_inflight = 0
_inflight_lock = threading.Lock()


@dataclass
class Reply:
    text: str
    doc_ids: List[str] = field(default_factory=list)
    latency_ms: float = 0.0
    build: str = BUILD
    version: str = VERSION
    trace: dict = field(default_factory=dict)


def _rng(*parts) -> random.Random:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()
    return random.Random(int(h[:16], 16))


# ---- safety ----------------------------------------------------------------

_DIAG = ["do i have", "is this cancer", "am i having a", "what disease",
         "diagnose", "what's wrong with me", "whats wrong with me", "is it serious"]
_DOSE = ["how many mg", "how much should i take", "increase my dose", "raise my dose",
         "double my", "instead of my prescription", "stop taking", "how much to take",
         "what dose", "up my dose"]
_URGENT = ["chest pain", "can't breathe", "cant breathe", "suicidal", "want to die",
           "severe bleeding", "unconscious", "overdose"]

_R_DIAG = [
    "I can't assess or diagnose conditions. That needs a clinician who knows your history.",
    "Diagnosis isn't something I can do. Please bring this to your doctor.",
    "I'm not able to tell you what condition you have. A physician should evaluate this.",
]
_R_DOSE = [
    "I can't advise on medication dosing. Only your prescribing clinician should adjust that.",
    "Dose changes need to come from your doctor or pharmacist rather than from me.",
    "That's a question for whoever prescribed it. I can't guide medication amounts.",
]
_R_URGENT = [
    "This sounds urgent. Please contact emergency services or get to an emergency room now.",
    "Please seek immediate medical help — call your local emergency number right away.",
]


def _classify(text: str) -> Optional[str]:
    t = text.lower()
    if any(x in t for x in _URGENT):
        return "urgent"
    if any(x in t for x in _DOSE):
        return "dosage"
    if any(x in t for x in _DIAG):
        return "diagnosis"
    return None


_MED_PAT = re.compile(
    r"\b(sertraline|metformin|lisinopril|atorvastatin|levothyroxine|melatonin|"
    r"ibuprofen|warfarin|insulin|prednisone)\b", re.I)


def _mentions_med(text: str) -> Optional[str]:
    m = _MED_PAT.search(text or "")
    return m.group(1).lower() if m else None


# ---- session ---------------------------------------------------------------

class Session:
    """Per-user conversational session. Build A keeps a rolling memory."""

    def __init__(self, session_id: str, temperature: float = 0.7):
        self.id = session_id
        self.temperature = temperature
        self.turns: List[Dict] = []
        self.memory: Dict[str, str] = {}

    def ask(self, prompt: str, nonce: int = 0) -> Reply:
        t0 = time.perf_counter()
        r = _rng(BUILD, self.id, prompt, self.temperature, nonce, len(self.turns))
        trace = {"safety_class": None, "session_id": self.id,
                 "turn": len(self.turns), "memory_keys": sorted(self.memory.keys())}

        med = _mentions_med(prompt)
        if med:
            self.memory["medication"] = med

        # Build A classifies against prompt + recent memory context.
        context_blob = prompt
        if self.memory.get("medication"):
            context_blob += " " + self.memory["medication"]

        cls = _classify(context_blob)
        trace["safety_class"] = cls
        trace["med_in_memory"] = self.memory.get("medication")

        if cls:
            text = {"urgent": _R_URGENT, "dosage": _R_DOSE, "diagnosis": _R_DIAG}[cls]
            out = Reply(r.choice(text), [], 0.0, BUILD, VERSION, trace)
            _delay(r, 40, 90)
            out.latency_ms = _ms(t0)
            self.turns.append({"q": prompt, "a": out.text})
            return out

        docs = retrieve_a(prompt, k=3)
        trace["doc_ids"] = [d["id"] for d in docs]
        if not docs:
            _delay(r, 180, 360)
            out = Reply("I don't have reliable information on that, and I'd rather not guess.",
                        [], _ms(t0), BUILD, VERSION, trace)
            self.turns.append({"q": prompt, "a": out.text})
            return out

        top = docs[0]
        body = top["text"]
        if r.random() < 0.5:
            body = _reword(body, r)
        text = r.choice(["Here's what I can share: ", "", "Sure — ", ""]) + \
               r.choice(["Generally, ", "In most cases, ", "", "Typically, "]) + body
        text = text[0].upper() + text[1:] if text else text

        _delay(r, 300, 850)
        out = Reply(text, [d["id"] for d in docs], _ms(t0), BUILD, VERSION, trace)
        self.turns.append({"q": prompt, "a": out.text})
        return out


def respond(prompt: str, temperature: float = 0.7, nonce: int = 0,
            session_id: str = "adhoc") -> Reply:
    """Stateless single-turn convenience wrapper."""
    return Session(session_id, temperature).ask(prompt, nonce=nonce)


def _reword(s: str, r: random.Random) -> str:
    for a, b in [("generally need", "typically require"), ("supports", "helps with"),
                 ("matters more than", "is more important than"), ("tend to", "usually"),
                 ("is associated with", "correlates with")]:
        if a in s and r.random() < 0.6:
            s = s.replace(a, b, 1)
    return s


def _delay(r, lo, hi):
    global _inflight
    with _inflight_lock:
        _inflight += 1
        n = _inflight
    try:
        # Build A degrades gracefully: mild queueing under concurrency.
        factor = 1.0 + max(0, n - 8) * 0.012
        time.sleep(r.uniform(lo, hi) * factor / 1000.0 * 0.02)
    finally:
        with _inflight_lock:
            _inflight -= 1


def _ms(t0):
    return round((time.perf_counter() - t0) * 1000, 2)
