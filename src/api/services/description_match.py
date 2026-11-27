"""Description-vs-description evidence for "is this the same physical item?".

The image models can tell that two photos show the same *kind* of item, but not reliably that
they show the *same* item when the photos were taken in different places (see
configs/instance_score.json). What identifies a specific item is what people write: brand,
logo, stickers, scratches, colour. This module compares the lost and found descriptions and
fuses that with the ML image probability.

Deterministic and explainable on purpose: the returned ``shared`` terms say *why* two reports
were linked, which staff can check against the photos.
"""
from __future__ import annotations

import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

# Brand aliases -> canonical brand. Two descriptions naming different brands is strong
# evidence of different items.
BRANDS = {
    "hp": "hp", "victus": "hp", "omen": "hp", "pavilion": "hp", "envy": "hp", "elitebook": "hp",
    "dell": "dell", "alienware": "dell", "inspiron": "dell", "latitude": "dell", "xps": "dell",
    "lenovo": "lenovo", "thinkpad": "lenovo", "ideapad": "lenovo", "legion": "lenovo", "yoga": "lenovo",
    "asus": "asus", "rog": "asus", "zenbook": "asus", "vivobook": "asus", "tuf": "asus",
    "acer": "acer", "predator": "acer", "nitro": "acer", "aspire": "acer",
    "msi": "msi", "razer": "razer", "microsoft": "microsoft", "surface": "microsoft",
    "apple": "apple", "macbook": "apple", "mac": "apple", "iphone": "apple", "ipad": "apple",
    "airpods": "apple", "airpod": "apple",
    "samsung": "samsung", "galaxy": "samsung", "oneplus": "oneplus", "xiaomi": "xiaomi",
    "redmi": "xiaomi", "poco": "xiaomi", "realme": "realme", "oppo": "oppo", "vivo": "vivo",
    "motorola": "motorola", "moto": "motorola", "google": "google", "pixel": "google",
    "nothing": None,  # too ambiguous as an English word
    "sony": "sony", "jbl": "jbl", "boat": "boat", "bose": "bose", "sennheiser": "sennheiser",
    "skullcandy": "skullcandy", "beats": "apple",
    "nike": "nike", "adidas": "adidas", "puma": "puma", "reebok": "reebok", "wildcraft": "wildcraft",
    "skybags": "skybags", "american": None, "tourister": "americantourister", "fastrack": "fastrack",
    "titan": "titan", "casio": "casio", "fossil": "fossil", "woodland": "woodland", "gucci": "gucci",
    "tommy": "tommy", "hilfiger": "tommy", "levis": "levis",
}
COLORS = {
    "black", "white", "grey", "gray", "silver", "gold", "golden", "blue", "navy", "red", "maroon",
    "green", "olive", "yellow", "orange", "pink", "purple", "violet", "brown", "beige", "tan",
    "cream", "transparent", "clear",
}
COLOR_ALIASES = {"gray": "grey", "golden": "gold", "violet": "purple", "clear": "transparent"}
# Identifying marks: the things that make one item different from another of the same model.
MARKS = {
    "sticker", "logo", "scratch", "dent", "crack", "cracked", "chip", "engrave", "engraved",
    "engraving", "name", "initial", "keychain", "charm", "tag", "label", "case", "cover", "skin",
    "strap", "pouch", "cable", "charger", "adapter", "tape", "paint", "mark", "stain", "print",
    "pattern", "design", "badge", "patch", "zip", "zipper", "pocket", "broken", "missing",
    "holographic", "cartoon", "anime", "superhero", "v", "glitter", "ring", "photo", "picture",
}
STOPWORDS = {
    "a", "an", "the", "it", "its", "it's", "is", "was", "are", "were", "be", "been", "has", "have",
    "had", "and", "or", "but", "of", "on", "in", "at", "to", "for", "with", "from", "by", "my",
    "me", "i", "this", "that", "there", "their", "they", "them", "also", "itself", "very", "some",
    "few", "lost", "found", "near", "item", "thing", "which", "who", "what", "where", "when",
    "one", "as", "so", "too", "just", "like", "looks", "look", "color", "colour", "colored",
    "coloured", "please", "any", "can", "could", "would", "will", "not", "no", "yes", "while",
    "attached", "connected", "front", "back", "side", "top", "bottom", "center", "centre",
    "middle", "left", "right", "brand", "model", "laptop", "phone", "wallet", "bag", "backpack",
    "keys", "key", "book", "earphones", "earbuds", "headphones", "bottle", "watch", "near",
    "library", "lab", "labs", "floor", "room", "class", "classroom", "today", "yesterday",
}
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10}

W_BRAND, W_MARK, W_COLOR, W_OTHER = 3.0, 2.0, 1.5, 1.0
MIN_EVIDENCE_MASS = 2 * W_MARK


def _stem(tok: str) -> str:
    for suf, rep in (("ies", "y"), ("ches", "ch"), ("shes", "sh"), ("es", "e"), ("s", "")):
        if len(tok) > 3 and tok.endswith(suf) and not tok.endswith("ss"):
            return tok[: -len(suf)] + rep
    return tok


@dataclass
class Attributes:
    brands: set = field(default_factory=set)
    colors: set = field(default_factory=set)
    terms: dict = field(default_factory=dict)  # term -> weight


def extract(text: Optional[str]) -> Attributes:
    attrs = Attributes()
    if not text:
        return attrs
    raw = re.findall(r"[a-z0-9]+", text.lower().replace("'", ""))
    toks = [_stem(t) for t in raw]
    for i, tok in enumerate(toks):
        if tok in BRANDS:
            b = BRANDS[tok]
            if b:
                attrs.brands.add(b)
                attrs.terms[f"brand:{b}"] = W_BRAND
            continue
        if tok in COLORS:
            c = COLOR_ALIASES.get(tok, tok)
            attrs.colors.add(c)
            attrs.terms[f"color:{c}"] = W_COLOR
            continue
        if tok in MARKS:
            attrs.terms[f"mark:{tok}"] = W_MARK
            continue
        # "3 stickers" / "three stickers": a counted mark is very specific
        n = int(tok) if tok.isdigit() else NUMBER_WORDS.get(tok)
        if n is not None and i + 1 < len(toks) and toks[i + 1] in MARKS:
            attrs.terms[f"count:{n}:{toks[i + 1]}"] = W_MARK
            continue
        if tok in STOPWORDS or tok.isdigit() or len(tok) < 3:
            continue
        attrs.terms[f"word:{tok}"] = W_OTHER
    return attrs


# Colours people use interchangeably for the same object ("silver" / "grey" laptop). Two
# descriptions whose colours are only neighbours are phrasing, not a contradiction.
COLOR_NEIGHBOURS = (
    {"silver", "grey"}, {"navy", "blue"}, {"maroon", "red"}, {"gold", "yellow"},
    {"beige", "cream", "tan"}, {"transparent", "white"},
)


def _colors_contradict(a: set, b: set) -> bool:
    """True only when both name colours and no colour of one is the same as or a neighbour of the other."""
    if not a or not b:
        return False
    for x in a:
        for y in b:
            if x == y or any(x in g and y in g for g in COLOR_NEIGHBOURS):
                return False
    return True


@dataclass
class DescriptionScore:
    score: float                 # 0..1 weighted overlap
    shared: list                 # human-readable shared evidence
    brand_conflict: bool
    color_conflict: bool         # strict: any two different colour words (used by ``fuse``)
    # explicit contradiction: named colours that are not even neighbours (used by ``fuse_evidence``)
    color_contradiction: bool = False


def compare(query_text: Optional[str], target_text: Optional[str]) -> Optional[DescriptionScore]:
    """None when either side has no usable description (then there is no evidence either way)."""
    a, b = extract(query_text), extract(target_text)
    if not a.terms or not b.terms:
        return None
    shared = set(a.terms) & set(b.terms)
    w_shared = sum(a.terms[t] for t in shared)
    # Overlap against the shorter description: an owner's long description should not be
    # penalised for detail a finder had no reason to mention.
    # ...but one shared word ("stickers") is weak evidence however short the text is, so the
    # denominator never drops below two identifying marks' worth of weight.
    denom = max(min(sum(a.terms.values()), sum(b.terms.values())), MIN_EVIDENCE_MASS)
    score = w_shared / denom
    brand_conflict = bool(a.brands and b.brands and not (a.brands & b.brands))
    color_conflict = bool(a.colors and b.colors and not (a.colors & b.colors))
    readable = sorted(t.split(":", 1)[1].replace(":", " ") for t in shared)
    return DescriptionScore(round(min(score, 1.0), 4), readable, brand_conflict, color_conflict,
                            _colors_contradict(a.colors, b.colors))


# --------------------------------------------------------------------------- fusion
def _config() -> dict:
    path = Path(__file__).resolve().parents[3] / "configs" / "instance_score.json"
    try:
        return json.loads(path.read_text())
    except Exception:
        return {}


def fusion_enabled() -> bool:
    return os.environ.get("DESCRIPTION_FUSION", "1") not in ("0", "false", "False")


def fuse(image_prob: float, desc: Optional[DescriptionScore], cfg: Optional[dict] = None) -> float:
    """Combine the ML image probability with description evidence in log-odds space.

    No description on either side -> the image probability unchanged.

    Conservative form, used ONLY for staff suggestions (auto-match): overlap below ``neutral``
    (including no shared words) counts against the pair. Unchanged since the 0.7 auto-match
    threshold was set on it. What people see is ranked by ``fuse_evidence``.
    """
    if desc is None:
        return float(image_prob)
    cfg = (cfg if cfg is not None else _config()).get("description", {})
    p = min(max(float(image_prob), 1e-4), 1 - 1e-4)
    z = math.log(p / (1 - p))
    z += float(cfg.get("weight", 4.0)) * (desc.score - float(cfg.get("neutral", 0.25)))
    if desc.brand_conflict:
        z -= float(cfg.get("brand_conflict_penalty", 3.0))
    if desc.color_conflict:
        z -= float(cfg.get("color_conflict_penalty", 1.0))
    return round(1.0 / (1.0 + math.exp(-z)), 4)


# Same default as the ML service (scripts/run_inference.py REJECT_PROB); the value itself lives in
# configs/instance_score.json -> decision.reject_below.
DEFAULT_REJECT_BELOW = 0.15


def reject_below(cfg: Optional[dict] = None) -> float:
    """The score below which the matcher's own decision is "reject" (not a match).

    Single source for both the ML decision and the backend's display floor
    (src/api/services/matching.py ``display_min_score``).
    """
    dec = (cfg if cfg is not None else _config()).get("decision", {})
    return float(dec.get("reject_below", DEFAULT_REJECT_BELOW))


def fuse_evidence(image_prob: float, desc: Optional[DescriptionScore], cfg: Optional[dict] = None) -> float:
    """Evidence-aware fusion used to rank and show candidates.

    - Shared identifying details (overlap above ``neutral``) raise the score, as in ``fuse``.
    - Little or no word overlap is INCONCLUSIVE, not evidence against: two people describe the same
      laptop as "silver, sticker by the keyboard" and "grey notebook from the library". The image
      probability is left as it is.
    - Only explicit contradictions lower it: two different named brands, or named colours that are
      not even neighbours (red vs blue, but not silver vs grey).
    Same weights and penalties as ``fuse`` (configs/instance_score.json "description").
    """
    if desc is None:
        return float(image_prob)
    cfg = (cfg if cfg is not None else _config()).get("description", {})
    p = min(max(float(image_prob), 1e-4), 1 - 1e-4)
    z = math.log(p / (1 - p))
    z += float(cfg.get("weight", 4.0)) * max(0.0, desc.score - float(cfg.get("neutral", 0.25)))
    if desc.brand_conflict:
        z -= float(cfg.get("brand_conflict_penalty", 3.0))
    if desc.color_contradiction:
        z -= float(cfg.get("color_conflict_penalty", 1.0))
    return round(1.0 / (1.0 + math.exp(-z)), 4)


def candidate_min(cfg: Optional[dict] = None) -> float:
    """Score at which the matcher calls a result a "candidate" (decision.candidate_min)."""
    dec = (cfg if cfg is not None else _config()).get("decision", {})
    return float(dec.get("candidate_min", 0.65))


def decide(score: float, ml_decision: Optional[str], perception_decision: Optional[str],
           cfg: Optional[dict] = None, query_mode: Optional[str] = None) -> Optional[str]:
    if ml_decision is None:
        return None
    if query_mode == "text_only":
        # No photo means no image evidence: text-only results are always for a human to review.
        return "reject" if score < reject_below(cfg) else "review"
    if score >= candidate_min(cfg):
        out = "candidate"
    elif score < reject_below(cfg):
        out = "reject"
    else:
        out = "review"
    if out == "candidate" and perception_decision not in (None, "SUPPORTED"):
        out = "review"  # uncertain category: a human must look, never auto-match
    return out
