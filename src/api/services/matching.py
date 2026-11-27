"""Single home for "which reports may be matched against which" and "when is a match automatic".

Every search path (public /retrieval/search, auto-match on report creation, index sync) uses
these functions, so the direction rules cannot drift apart again.

Direction rules
- A *lost* query is matched against *open found* reports only.
- A *found* query is matched against *open lost* reports only.
- Never: the same report type, a non-open (resolved / closed) report, a deleted report, a report
  without an indexed item, or the query's own report.

Candidate rule (``evaluate_candidate``: one function for search, auto-match and evaluation)
1. Retrieval: the image model ranks every eligible report of the opposite type. A typed category
   never removes anything before ranking (a wallet filed as "keys" or "other" must still be found).
2. Ranking score (``description_match.fuse_evidence``): the image probability, raised by shared
   identifying details, lowered only by explicit contradictions (different named brands, clearly
   different colours). No word overlap is inconclusive and costs nothing.
3. Shown only if the score is a real probability in (0, 1] (missing / NaN / inf / negative /
   malformed -> dropped, never shown as 0), reaches the matcher's reject line
   (decision.reject_below), and the matcher's decision is not "reject".
4. Item kind: known kinds that agree, or an unknown kind on either side ("other"), are fine.
   Known kinds that disagree are a conflict: the candidate is shown only when the photo itself
   is a candidate-level match (image probability >= decision.candidate_min), and then only as
   "review" (never auto-matched). Different kinds of item score far below that line, so a lost
   wallet still never sees a found laptop; a mislabelled wallet still sees the wallet.
Showing a result never creates a match.

Auto-match rule (see docs/MATCHING_THRESHOLDS.md)
- A CandidateMatch row is created only when the score clears ``AUTO_MATCH_MIN_SCORE``, the ML
  decision is "candidate", the query was an image query and the open-set gate said SUPPORTED.
- A match is a *suggestion for staff review*. It is never treated as proof of ownership.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from src.api import models
from src.categories import normalize_category

REPORT_TYPES = ("lost", "found")
OPEN = "open"

# Provisional, conservative default. Replaced by the calibrated value in
# configs/matching_thresholds.json (written by scripts/calibrate_match_threshold.py).
PROVISIONAL_AUTO_MATCH_MIN_SCORE = 0.90


class InvalidQueryType(ValueError):
    pass


def target_type_for(query_type: str) -> str:
    if query_type == "lost":
        return "found"
    if query_type == "found":
        return "lost"
    raise InvalidQueryType(f"query_type must be 'lost' or 'found', got {query_type!r}")


def is_eligible_target(report: Optional[models.Report], query_type: str,
                       exclude_report_id: Optional[str] = None) -> bool:
    if report is None or not report.item_instance_id:
        return False
    if report.report_type != target_type_for(query_type):
        return False
    if report.status != OPEN:
        return False
    if exclude_report_id and report.report_id == exclude_report_id:
        return False
    return True


def eligible_targets(db: Session, query_type: str, exclude_report_id: Optional[str] = None,
                     exclude_item_ids: Iterable[str] = ()) -> dict[str, models.Report]:
    """item_instance_id -> Report for every report a query of ``query_type`` may match.

    Deliberately NOT filtered by the typed category: a mislabelled report must still be ranked by
    the image model (``evaluate_candidate`` handles kind afterwards). Ranking is a vector search
    over these ids, so this adds no model calls.
    """
    q = db.query(models.Report).filter(
        models.Report.report_type == target_type_for(query_type),
        models.Report.status == OPEN,
        models.Report.item_instance_id.isnot(None),
    )
    if exclude_report_id:
        q = q.filter(models.Report.report_id != exclude_report_id)
    skip = set(exclude_item_ids)
    return {r.item_instance_id: r for r in q.all() if r.item_instance_id not in skip}


# --------------------------------------------------------------------------- what is shown
def query_categories(declared: Optional[str], perception: Optional[dict] = None) -> set[str]:
    """The item kinds a query is known to be.

    - ``declared``: the category the person gave (normalised; free text like "black wallet" works).
    - the open-set gate's category, only when its decision is SUPPORTED. UNCERTAIN / unsupported
      predictions assert nothing (the existing safe policy: a human reviews, nothing is inferred).
    Empty set = kind unknown, so nothing is excluded by kind.
    """
    cats: set[str] = set()
    canonical = normalize_category(declared)
    if canonical:
        cats.add(canonical)
    p = perception or {}
    if p.get("decision") == "SUPPORTED":
        predicted = normalize_category(p.get("category"))
        if predicted:
            cats.add(predicted)
    return cats


def category_status(query_cats: Optional[set[str]], candidate_category: Optional[str]) -> str:
    """"match" | "unknown" (a kind is not known on one side, e.g. filed as "other") | "conflict"."""
    candidate = normalize_category(candidate_category)
    if not query_cats or candidate is None:
        return "unknown"
    return "match" if candidate in query_cats else "conflict"


def valid_score(value) -> Optional[float]:
    """The score as a probability in [0, 1], or None when it is missing or not a usable number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    v = float(value)
    if math.isnan(v) or math.isinf(v) or v < 0.0 or v > 1.0:
        return None
    return v


def display_min_score() -> float:
    """Lowest score shown as a match: the matcher's own reject line (decision.reject_below)."""
    from src.api.services.description_match import reject_below
    return reject_below()


def is_displayable(score, decision: Optional[str], min_score: Optional[float] = None) -> bool:
    """May this ranked result be returned as a match? (Never creates a CandidateMatch.)"""
    v = valid_score(score)
    if v is None or v <= 0.0:
        return False
    if decision == "reject":
        return False
    return v >= (display_min_score() if min_score is None else min_score)


@dataclass(frozen=True)
class CandidateVerdict:
    shown: bool
    score: Optional[float]            # ranking score shown to people (fuse_evidence + context)
    decision: Optional[str]           # candidate | review | reject, on ``score``
    suggest_score: Optional[float]    # conservative score, staff suggestions only (fuse + context)
    suggest_decision: Optional[str]
    basis: str                        # photo | photo_and_description | description
    category: str                     # match | unknown | conflict
    reason: Optional[str] = None      # why hidden
    description: object = None        # description_match.DescriptionScore or None


def evaluate_candidate(*, image_score, ml_decision: Optional[str], query_mode: Optional[str],
                       perception: Optional[dict], query_cats: Optional[set[str]],
                       target_category: Optional[str], query_text: Optional[str] = None,
                       target_text: Optional[str] = None, context=None,
                       fuse_text: bool = True, min_score: Optional[float] = None) -> CandidateVerdict:
    """Everything about one ranked candidate: its score, decision, whether it is shown, and the
    conservative score staff suggestions use. Shared by /retrieval/search, auto-match on report
    creation (both directions) and scripts/evaluation/match_evidence_eval.py."""
    from src.api.services import context_match, description_match as dm

    status = category_status(query_cats, target_category)
    text_only = query_mode == "text_only"
    v = valid_score(image_score)
    if v is None:
        return CandidateVerdict(False, None, None, None, None, "none", status, "invalid_score")
    desc = dm.compare(query_text, target_text) if fuse_text else None
    score = context_match.fuse(dm.fuse_evidence(v, desc), context)
    suggest = context_match.fuse(dm.fuse(v, desc), context)
    perception_decision = (perception or {}).get("decision")
    has_evidence = desc is not None or (context is not None and getattr(context, "logit", 0) != 0)
    if has_evidence:
        decision = dm.decide(score, ml_decision, perception_decision, query_mode=query_mode)
        suggest_decision = dm.decide(suggest, ml_decision, perception_decision, query_mode=query_mode)
    else:
        decision = suggest_decision = ml_decision
    basis = "description" if text_only else ("photo_and_description" if desc is not None and desc.shared
                                             else "photo")
    if status == "conflict":
        # The typed kinds disagree. Only the photo can overrule a label, and only when it is a
        # candidate-level image match; even then a person must look (never automatic).
        if text_only or v < dm.candidate_min():
            return CandidateVerdict(False, score, decision, suggest, suggest_decision, basis, status,
                                    "category_conflict", desc)
        decision = "review" if decision != "reject" else decision
        suggest_decision = "review" if suggest_decision != "reject" else suggest_decision
    shown = is_displayable(score, decision, min_score)
    return CandidateVerdict(shown, score, decision, suggest, suggest_decision, basis, status,
                            None if shown else "below_reject_line", desc)


def is_index_eligible(report: models.Report) -> bool:
    """Reports that belong in the ML gallery: open lost or found reports with an item id."""
    return bool(report.item_instance_id) and report.report_type in REPORT_TYPES and report.status == OPEN


# --------------------------------------------------------------------------- thresholds
@dataclass(frozen=True)
class AutoMatchPolicy:
    min_score: float
    source: str

    @classmethod
    def load(cls) -> "AutoMatchPolicy":
        env = os.environ.get("AUTO_MATCH_MIN_SCORE")
        if env:
            return cls(float(env), "env:AUTO_MATCH_MIN_SCORE")
        import json
        from pathlib import Path
        path = Path(__file__).resolve().parents[3] / "configs" / "matching_thresholds.json"
        if path.exists():
            try:
                cfg = json.loads(path.read_text())
                return cls(float(cfg["auto_match_min_score"]), f"file:{path.name}")
            except Exception:
                pass
        return cls(PROVISIONAL_AUTO_MATCH_MIN_SCORE, "provisional_default")


def should_auto_match(score: float, decision: Optional[str], query_mode: str,
                      perception_decision: Optional[str], policy: Optional[AutoMatchPolicy] = None) -> bool:
    policy = policy or AutoMatchPolicy.load()
    if query_mode == "text_only":
        return False  # uncalibrated modality: never automatic
    if perception_decision not in (None, "SUPPORTED"):
        return False
    if decision is not None and decision != "candidate":
        return False
    return float(score) >= policy.min_score
