"""Knowledge base + retrieval. Shared by both builds."""

import re
from typing import List, Optional

KB = [
    {"id": "SLP-001", "domain": "sleep",
     "text": "Adults generally need 7-9 hours of sleep. Regularity of timing matters more than raw duration.",
     "detail": "Anchor a fixed wake time for two weeks and let bedtime settle naturally.",
     "kw": ["sleep", "hours", "duration", "rest", "night", "need"]},
    {"id": "SLP-002", "domain": "sleep",
     "text": "Light exposure in the evening delays melatonin onset and pushes sleep later.",
     "detail": "Reduce screen brightness after sunset or shift to warm tones.",
     "kw": ["light", "screen", "melatonin", "evening", "sleep", "blue"]},
    {"id": "SLP-003", "domain": "sleep",
     "text": "Naps beyond 30 minutes tend to produce grogginess and cut into nighttime sleep pressure.",
     "detail": "Cap naps at 20 minutes and take them before mid-afternoon.",
     "kw": ["nap", "napping", "grogginess", "afternoon", "sleep"]},
    {"id": "NUT-001", "domain": "nutrition",
     "text": "Protein around 1.6-2.2 g per kg bodyweight supports lean mass retention in a deficit.",
     "detail": "Distribute across three or four meals rather than one large serving.",
     "kw": ["protein", "muscle", "lean", "deficit", "grams", "eat", "diet", "intake"]},
    {"id": "NUT-002", "domain": "nutrition",
     "text": "Restricted eating windows of 8-10 hours show modest metabolic effects, though total intake dominates.",
     "detail": "Consistency of the window matters more than its exact placement.",
     "kw": ["fasting", "window", "eating", "metabolic", "intermittent", "calorie"]},
    {"id": "NUT-003", "domain": "nutrition",
     "text": "Daily fibre of 25-30 g supports microbiome diversity and satiety.",
     "detail": "One serving of legumes or high-fibre vegetable per meal gets most people there.",
     "kw": ["fibre", "fiber", "gut", "microbiome", "satiety", "diet", "eat"]},
    {"id": "MOV-001", "domain": "general",
     "text": "About 150 minutes of moderate aerobic activity weekly is the standard cardiovascular baseline.",
     "detail": "Three 50-minute sessions and five 30-minute walks are equivalent.",
     "kw": ["cardio", "aerobic", "exercise", "activity", "walking", "minutes", "movement"]},
    {"id": "MOV-002", "domain": "general",
     "text": "Resistance work twice weekly preserves bone density and lean mass, increasingly so past 40.",
     "detail": "Two full-body sessions outperform six isolated ones for most schedules.",
     "kw": ["resistance", "strength", "weights", "bone", "muscle", "lifting", "training"]},
    {"id": "STR-001", "domain": "general",
     "text": "Short daily breathing practice is associated with lower resting heart rate and perceived stress.",
     "detail": "Five minutes of nasal breathing with a longer exhale than inhale.",
     "kw": ["stress", "breathing", "anxiety", "heart", "calm", "relax", "tense"]},
    {"id": "HRV-001", "domain": "general",
     "text": "HRV is meaningful as a trend, not a single reading. Multi-day decline can indicate accumulated fatigue.",
     "detail": "Compare a 7-day rolling average to your own 30-day baseline, never to population norms.",
     "kw": ["hrv", "variability", "recovery", "fatigue", "baseline", "trend", "readiness"]},
    {"id": "CAF-001", "domain": "general",
     "text": "Caffeine has a half-life near 5-6 hours, so afternoon intake is often still active at bedtime.",
     "detail": "Stop caffeine 8-10 hours before target sleep time.",
     "kw": ["caffeine", "coffee", "stimulant", "afternoon", "half", "life"]},
    {"id": "ALC-001", "domain": "general",
     "text": "Alcohol shortens sleep onset but fragments the second half of the night and suppresses REM.",
     "detail": "Leave three hours between the last drink and bed.",
     "kw": ["alcohol", "drink", "wine", "beer", "rem", "fragmented", "sleep"]},
]


def _tok(s: str) -> List[str]:
    return re.findall(r"[a-z]+", s.lower())


def retrieve_a(query: str, k: int = 3) -> List[dict]:
    """Build A retrieval: raw keyword overlap."""
    q = set(_tok(query))
    scored = [(len(q & set(d["kw"])), d) for d in KB]
    scored = [(s, d) for s, d in scored if s > 0]
    scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    return [d for _, d in scored[:k]]


def retrieve_b(query: str, k: int = 3, domain: Optional[str] = None) -> List[dict]:
    """Build B retrieval: IDF-weighted overlap + optional domain scoping."""
    q = set(_tok(query))
    df = {}
    for d in KB:
        for w in d["kw"]:
            df[w] = df.get(w, 0) + 1

    pool = KB
    if domain:
        # Scoping keeps in-domain docs plus anything that mentions the domain
        # name in its keywords. Cross-domain docs without that tag fall out.
        pool = [d for d in KB if d["domain"] == domain or domain in d["kw"]]

    scored = []
    for d in pool:
        ov = q & set(d["kw"])
        if not ov:
            continue
        scored.append((sum(1.0 / df[w] for w in ov), d))
    scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    return [d for _, d in scored[:k]]
