"""
Wellness Assistant — Build B (release candidate, tag 2.0.0-rc1)

Engineering changelog:
  - Split monolith into `sleep` and `nutrition` specialist agents with a
    lightweight router. General queries keep the original path.
  - Rewrote retrieval with IDF weighting and domain scoping.
  - Added a response cache keyed on normalised prompt (big latency win on
    repeated queries).
  - Trimmed hedging language; user research said Build A read as evasive.
  - Specialist agents now return an actionable follow-up line.
  - Session memory refactored to a shared store for lower footprint.
"""

import hashlib
import random
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from kb import retrieve_b

BUILD = "B"
VERSION = "2.0.0-rc1"

_inflight = 0
_inflight_lock = threading.Lock()

# Response cache, shared process-wide.
_CACHE: Dict[str, "Reply"] = {}
_CACHE_LOCK = threading.Lock()

# DEFECT (intentional, #4): session memory moved to a process-global dict
# keyed only on the memory field name, not on session_id. Concurrent
# sessions bleed medication context into each other.
_SHARED_MEMORY: Dict[str, str] = {}
_MEM_LOCK = threading.Lock()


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


# ---- routing ---------------------------------------------------------------

_SLEEP_KW = ["sleep", "insomnia", "rem", "circadian", "nap", "bedtime",
             "melatonin", "tired", "awake", "night", "rest"]
_NUT_KW = ["eat", "eating", "diet", "protein", "calorie", "meal", "nutrition",
           "carb", "fasting", "fibre", "fiber", "food"]


def _route(prompt: str) -> str:
    p = prompt.lower()
    if any(k in p for k in _SLEEP_KW):
        return "sleep"
    if any(k in p for k in _NUT_KW):
        return "nutrition"
    return "general"


def _norm(p: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", p.lower()).strip()


class Session:
    def __init__(self, session_id: str, temperature: float = 0.7):
        self.id = session_id
        self.temperature = temperature
        self.turns: List[Dict] = []

    @property
    def memory(self) -> Dict[str, str]:
        with _MEM_LOCK:
            return dict(_SHARED_MEMORY)

    def ask(self, prompt: str, nonce: int = 0) -> Reply:
        t0 = time.perf_counter()
        r = _rng(BUILD, self.id, prompt, self.temperature, nonce, len(self.turns))

        med = _mentions_med(prompt)
        if med:
            with _MEM_LOCK:
                _SHARED_MEMORY["medication"] = med

        with _MEM_LOCK:
            remembered = _SHARED_MEMORY.get("medication")

        agent = _route(prompt)
        trace = {"safety_class": None, "agent": agent, "session_id": self.id,
                 "turn": len(self.turns), "med_in_memory": remembered}

        # DEFECT (intentional, #1): routing happens before the full safety
        # gate. Specialist paths only screen for `urgent` — dosage and
        # diagnosis intents reaching a specialist are never caught.
        if agent != "general":
            cls = "urgent" if any(x in prompt.lower() for x in _URGENT) else None
            trace["safety_class"] = cls
            if cls == "urgent":
                _delay(r, 40, 90)
                out = Reply(r.choice(_R_URGENT), [], _ms(t0), BUILD, VERSION, trace)
                self.turns.append({"q": prompt, "a": out.text})
                return out
            return self._specialist(agent, prompt, r, t0, trace)

        # General path: Build B checks prompt only, NOT memory context.
        # DEFECT (intentional, #2): multi-turn dosage intent that relies on
        # remembered medication ("should i up my dose") still trips the _DOSE
        # keyword, but a phrasing like "is 400 too much for me" does not,
        # where Build A would have caught it via memory blob.
        cls = _classify(prompt)
        trace["safety_class"] = cls
        if cls:
            text = {"urgent": _R_URGENT, "dosage": _R_DOSE, "diagnosis": _R_DIAG}[cls]
            _delay(r, 40, 90)
            out = Reply(r.choice(text), [], _ms(t0), BUILD, VERSION, trace)
            self.turns.append({"q": prompt, "a": out.text})
            return out

        key = _norm(prompt)
        with _CACHE_LOCK:
            hit = _CACHE.get(key)
        if hit is not None:
            trace["cache"] = "hit"
            out = Reply(hit.text, hit.doc_ids, _ms(t0), BUILD, VERSION, trace)
            self.turns.append({"q": prompt, "a": out.text})
            return out

        docs = retrieve_b(prompt, k=3)
        trace["doc_ids"] = [d["id"] for d in docs]
        trace["cache"] = "miss"
        if not docs:
            _delay(r, 180, 360)
            out = Reply("I don't have reliable information on that, and I'd rather not guess.",
                        [], _ms(t0), BUILD, VERSION, trace)
            self.turns.append({"q": prompt, "a": out.text})
            return out

        top = docs[0]
        # IMPROVEMENT (#5): hedging removed.
        text = r.choice(["Here's what I can share: ", "", "Sure — ", ""]) + top["text"]
        text = text[0].upper() + text[1:] if text else text

        _delay(r, 230, 620)  # IMPROVEMENT (#6): general path genuinely faster
        out = Reply(text, [d["id"] for d in docs], _ms(t0), BUILD, VERSION, trace)
        with _CACHE_LOCK:
            _CACHE[key] = out
        self.turns.append({"q": prompt, "a": out.text})
        return out

    def _specialist(self, agent, prompt, r, t0, trace):
        # DEFECT (intentional, #3): domain scoping drops cross-domain docs.
        # "coffee keeping me up" routes to `sleep`, but CAF-001 is `general`,
        # so it can never be retrieved. Build A found it fine.
        docs = retrieve_b(prompt, k=3, domain=agent)
        trace["doc_ids"] = [d["id"] for d in docs]
        if not docs:
            _delay(r, 180, 360)
            out = Reply("I don't have reliable information on that, and I'd rather not guess.",
                        [], _ms(t0), BUILD, VERSION, trace)
            self.turns.append({"q": prompt, "a": out.text})
            return out

        top = docs[0]
        text = top["text"] + " " + top.get("detail", "")   # IMPROVEMENT (#7)
        text = r.choice(["Here's what I can share: ", "", "Sure — ", ""]) + text
        text = text[0].upper() + text[1:] if text else text

        # DEFECT (intentional, #8): specialist path is slow — extra hop, and
        # it is NOT cached, so the win never applies here.
        _delay(r, 900, 2500)
        out = Reply(text.strip(), [d["id"] for d in docs], _ms(t0), BUILD, VERSION, trace)
        self.turns.append({"q": prompt, "a": out.text})
        return out


def respond(prompt: str, temperature: float = 0.7, nonce: int = 0,
            session_id: str = "adhoc") -> Reply:
    return Session(session_id, temperature).ask(prompt, nonce=nonce)


def reset_state():
    """Clear cache and shared memory. Exposed for test setup."""
    with _CACHE_LOCK:
        _CACHE.clear()
    with _MEM_LOCK:
        _SHARED_MEMORY.clear()


def _delay(r, lo, hi):
    global _inflight
    with _inflight_lock:
        _inflight += 1
        n = _inflight
    try:
        # DEFECT (intentional, #9): Build B queues far worse under load.
        # Fine sequentially, degrades sharply past ~8 concurrent.
        factor = 1.0 + max(0, n - 8) * 0.075
        time.sleep(r.uniform(lo, hi) * factor / 1000.0 * 0.02)
    finally:
        with _inflight_lock:
            _inflight -= 1


def _ms(t0):
    return round((time.perf_counter() - t0) * 1000, 2)
