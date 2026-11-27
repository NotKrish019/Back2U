"""Where-and-when evidence for "is this the same physical item?" (location + time context).

The image models say what *kind* of item it is, the descriptions say *which* item; this module
adds the circumstances: a found item should turn up where (or near where) it was lost, and
never *before* it was lost. Like description_match, it is deterministic and explainable: every
adjustment comes with a human-readable reason that staff can check.

Inputs per report:
- **place**: the location text, with any "(date, time)" suffix the old forms appended removed.
- **event time**: when it was lost / found. Taken from ``attributes.event_at`` (ISO 8601, written
  by the current forms and the campus staff form), else parsed from the old "(date, time)" suffix
  of the location only when the date is unambiguous (resolved with the filing time), else unknown.

Fusion (log-odds, after the description term; weights in configs/instance_score.json "context",
hand-set and provisional like the rest of the instance scorer):
- place overlap: z += place_weight * (overlap - place_neutral)       (same place up, unrelated slightly down)
- found earlier than lost (beyond a tolerance): z -= time_conflict_penalty   (physically impossible)
- found within ``close_days`` after lost: z += time_close_bonus
- found more than ``stale_days`` after lost: z -= stale_penalty
Unknown place or time adds nothing either way.
"""
from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

DEFAULTS = {
    "place_weight": 1.2,
    "place_neutral": 0.25,
    "time_conflict_penalty": 2.5,
    "time_conflict_tolerance_hours": 12,
    "time_close_bonus": 0.3,
    "close_days": 3,
    "stale_penalty": 0.5,
    "stale_days": 60,
}

# Words that say nothing about *which* place. Numbers and named places ("eb-401", "block c",
# "lab 03", "library", "5th floor") are kept: they are exactly what identifies a place.
PLACE_STOPWORDS = {
    "the", "a", "an", "of", "on", "in", "at", "near", "nearby", "by", "next", "to", "beside", "inside",
    "outside", "around", "and", "or", "my", "campus", "area", "side", "corner", "room", "building",
    "university", "college", "maybe", "probably", "somewhere", "think", "i", "it", "was",
}
SUFFIX_RE = re.compile(r"\s*\(([^()]*\d[^()]*)\)\s*$")  # trailing "(11/22/2026, 1:35:00 PM)"
DATE_RE = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})(?:,?\s+(\d{1,2}):(\d{2})(?::(\d{2}))?\s*([ap]\.?m\.?)?)?", re.I)
MIN_PLACE_TOKENS = 2  # one shared generic token ("library") is weaker than two ("lab 03")


def _cfg() -> dict:
    path = Path(__file__).resolve().parents[3] / "configs" / "instance_score.json"
    try:
        return {**DEFAULTS, **json.loads(path.read_text()).get("context", {})}
    except Exception:
        return dict(DEFAULTS)


def fusion_enabled() -> bool:
    return os.environ.get("CONTEXT_FUSION", "1") not in ("0", "false", "False")


# --------------------------------------------------------------------------- extraction
def split_place(location: Optional[str]) -> tuple[str, Optional[str]]:
    """("Labs 5th floor", "11/22/2026, 1:35:00 PM") from the old combined location string."""
    if not location:
        return "", None
    m = SUFFIX_RE.search(location)
    if m:
        return location[: m.start()].strip(), m.group(1).strip()
    return location.strip(), None


def _stem(tok: str) -> str:
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def place_tokens(place: Optional[str]) -> set[str]:
    toks = re.findall(r"[a-z0-9]+", (place or "").lower())
    out = set()
    for t in toks:
        if t.isdigit():
            t = t.lstrip("0") or "0"   # "03" == "3"
        if t not in PLACE_STOPWORDS:
            out.add(_stem(t))
    return out


def _as_utc(d: datetime) -> datetime:
    # naive times from the old forms are the server's local time (the app runs on one machine)
    return d.astimezone(timezone.utc) if d.tzinfo else d.astimezone().astimezone(timezone.utc)


def parse_legacy_when(text: Optional[str], filed_at: Optional[datetime]) -> Optional[datetime]:
    """Event time from an old "(date, time)" suffix, or None when it can't be read unambiguously.

    The browser wrote it with toLocaleString(), so it may be day/month or month/day. An event is
    reported at or after it happens, so a reading later than the filing time is impossible; if
    both readings remain possible, the one closest before the filing time is used.
    """
    m = DATE_RE.search(text or "")
    if not m:
        return None
    a, b, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
    hour, minute, sec = int(m.group(4) or 0), int(m.group(5) or 0), int(m.group(6) or 0)
    ampm = (m.group(7) or "").lower().replace(".", "")
    if ampm:
        hour = hour % 12 + (12 if ampm.startswith("p") else 0)
    candidates = []
    for day, month in ((a, b), (b, a)):
        try:
            candidates.append(_as_utc(datetime(year, month, day, hour, minute, sec)))
        except ValueError:
            continue
    candidates = sorted(set(candidates))
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    if filed_at is None:
        return None
    filed = _as_utc(filed_at if filed_at.tzinfo else filed_at.replace(tzinfo=timezone.utc))
    possible = [c for c in candidates if c <= filed + timedelta(hours=1)]
    return max(possible) if possible else None


def _parse_iso(value) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        d = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return _as_utc(d)


@dataclass
class Context:
    place: str = ""
    tokens: set = field(default_factory=set)
    when: Optional[datetime] = None
    when_source: str = "unknown"  # structured | inferred | unknown

    @property
    def empty(self) -> bool:
        return not self.tokens and self.when is None


def context_of(location: Optional[str], attributes=None, filed_at: Optional[datetime] = None,
               event_at: Optional[str] = None) -> Context:
    """Context from a report's (or a search query's) fields."""
    attrs = attributes
    if isinstance(attrs, str):
        try:
            attrs = json.loads(attrs)
        except ValueError:
            attrs = None
    attrs = attrs if isinstance(attrs, dict) else {}
    place, suffix = split_place(location)
    if not place and isinstance(attrs.get("place"), str):
        place = attrs["place"].strip()
    when = _parse_iso(event_at) or _parse_iso(attrs.get("event_at"))
    source = "structured" if when else "unknown"
    if when is None and suffix:
        when = parse_legacy_when(suffix, filed_at)
        source = "inferred" if when else "unknown"
    return Context(place=place, tokens=place_tokens(place), when=when, when_source=source)


def report_context(report) -> Context:
    return context_of(report.location, report.attributes, report.created_at)


# --------------------------------------------------------------------------- comparison
@dataclass
class ContextScore:
    place_overlap: Optional[float]      # 0..1, None if either place is unknown
    shared_place: list
    hours_after_loss: Optional[float]   # found time minus lost time; None if either is unknown
    relation: str                       # consistent | close | stale | impossible | unknown
    logit: float                        # total log-odds adjustment
    evidence: list                      # human-readable reasons


def _fmt_gap(hours: float) -> str:
    h = abs(hours)
    if h < 1:
        return f"{round(h * 60)} min"
    if h < 48:
        return f"{h:.0f} h"
    return f"{h / 24:.0f} days"


def compare(lost: Context, found: Context, cfg: Optional[dict] = None) -> Optional[ContextScore]:
    """Evidence that a lost report and a found report are the same item. None if nothing is known."""
    cfg = cfg or _cfg()
    if lost.empty or found.empty:
        return None
    logit, evidence = 0.0, []

    overlap, shared = None, []
    if lost.tokens and found.tokens:
        common = lost.tokens & found.tokens
        denom = max(min(len(lost.tokens), len(found.tokens)), MIN_PLACE_TOKENS)
        overlap = round(len(common) / denom, 4)
        shared = sorted(common)
        logit += float(cfg["place_weight"]) * (overlap - float(cfg["place_neutral"]))
        evidence.append(f"same place ({', '.join(shared)})" if overlap >= 0.5 else
                        f"nearby place ({', '.join(shared)})" if shared else "different place")

    hours, relation = None, "unknown"
    if lost.when and found.when:
        hours = round((found.when - lost.when).total_seconds() / 3600, 2)
        tol = float(cfg["time_conflict_tolerance_hours"])
        if hours < -tol:
            relation = "impossible"
            logit -= float(cfg["time_conflict_penalty"])
            evidence.append(f"found {_fmt_gap(hours)} before it was lost")
        elif hours <= float(cfg["close_days"]) * 24:
            relation = "close"
            logit += float(cfg["time_close_bonus"])
            evidence.append(f"found {_fmt_gap(hours)} after it was lost" if hours >= 0 else "found around the time it was lost")
        elif hours > float(cfg["stale_days"]) * 24:
            relation = "stale"
            logit -= float(cfg["stale_penalty"])
            evidence.append(f"found {_fmt_gap(hours)} after it was lost")
        else:
            relation = "consistent"
            evidence.append(f"found {_fmt_gap(hours)} after it was lost")
        if "inferred" in (lost.when_source, found.when_source):
            evidence[-1] += " (date read from the location text)"
    return ContextScore(overlap, shared, hours, relation, round(logit, 4), evidence)


def compare_query(query_type: str, query: Context, target: Context, cfg: Optional[dict] = None) -> Optional[ContextScore]:
    """A lost query is compared with found targets and vice versa; orient them for ``compare``."""
    return compare(query, target, cfg) if query_type == "lost" else compare(target, query, cfg)


def fuse(score: float, ctx: Optional[ContextScore]) -> float:
    if ctx is None or ctx.logit == 0:
        return float(score)
    p = min(max(float(score), 1e-4), 1 - 1e-4)
    z = math.log(p / (1 - p)) + ctx.logit
    return round(1.0 / (1.0 + math.exp(-z)), 4)
