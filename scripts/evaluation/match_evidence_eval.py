"""Precision / recall of the backend candidate rules, split by evidence mode and category condition.

    python scripts/evaluation/match_evidence_eval.py --pairs data/raw/campus_validation/scored_pairs.jsonl \
           [--out reports/campus/match_evidence_eval.json] [--fold fold_a|fold_b] [--validate-only]

ANALYSIS ONLY. It runs the production decision (src.api.services.matching.evaluate_candidate,
i.e. fuse_evidence for what is shown, the conservative fuse + should_auto_match for staff
suggestions, the category rule and the reject line) on labelled pairs and reports how it does.
It never selects a threshold and refuses to write anywhere under configs/. Thresholds stay
PROVISIONAL (configs/instance_score.json, configs/matching_thresholds.json) until they are
re-selected on a development fold and reported on the other, held-out fold.

Input: one JSON object per line, one per (query report, candidate report) pair:
  {
    "pair_id": "p001",
    "object_id": "obj07",          # physical object of the QUERY; confidence intervals cluster on it
    "fold": "fold_a",              # optional: report development and held-out folds separately
    "same_object": true,           # ground truth: the two reports show the same physical item
    "mode": "image_text",          # image | image_text | text_only  (what the query had)
    "image_score": 0.41,           # ML probability for this pair (FinalInferencePipeline output)
    "ml_decision": "review",       # optional; derived from image_score when absent
    "perception": {"decision": "SUPPORTED", "category": "wallet"},   # gate verdict on the query photo
    "query":  {"typed_category": "wallet", "true_category": "wallet", "description": "..."},
    "target": {"typed_category": "other",  "true_category": "wallet", "description": "..."}
  }
The image_score must come from running the real ML service on real photos; this script never
produces or estimates one.

Groups reported (a pair can be in several):
  evidence:  image_only (no description on either side), image_text, text_only
  category:  correct (both typed categories right), incorrect (a typed category is a different
             known kind), other (a typed category is "other"/unknown)
For each group: shown precision / recall, suggestion precision / recall, counts, and 95% intervals
clustered by object (src/evaluation/campus/stats.py).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.api.services import description_match as dm  # noqa: E402
from src.api.services import matching  # noqa: E402
from src.categories import normalize_category  # noqa: E402
from src.evaluation.campus.stats import METHOD_NOTE, proportion  # noqa: E402

MODES = ("image", "image_text", "text_only")
PROVISIONAL = ("PROVISIONAL: thresholds were hand-set on 7 photos (configs/instance_score.json). "
               "Numbers from this script describe the current rules on this data; they are not a "
               "calibration. Select thresholds on one fold, report on the other.")


class PairError(ValueError):
    pass


def validate(rows: list[dict]) -> list[str]:
    problems, seen = [], set()
    for i, r in enumerate(rows, 1):
        where = f"line {i} ({r.get('pair_id', '?')})"
        for k in ("pair_id", "object_id", "same_object", "mode", "image_score", "query", "target"):
            if k not in r:
                problems.append(f"{where}: missing '{k}'")
        if r.get("pair_id") in seen:
            problems.append(f"{where}: duplicate pair_id")
        seen.add(r.get("pair_id"))
        if r.get("mode") not in MODES:
            problems.append(f"{where}: mode must be one of {MODES}")
        if not isinstance(r.get("same_object"), bool):
            problems.append(f"{where}: same_object must be true/false")
        s = r.get("image_score")
        if not isinstance(s, (int, float)) or isinstance(s, bool) or not math.isfinite(s) or not 0 <= s <= 1:
            problems.append(f"{where}: image_score must be a probability in [0, 1] from the ML service")
    return problems


def _ml_decision(r: dict) -> str:
    if r.get("ml_decision"):
        return r["ml_decision"]
    if r["mode"] == "text_only":
        return "review"
    p = float(r["image_score"])
    return "candidate" if p >= dm.candidate_min() else ("reject" if p < dm.reject_below() else "review")


def judge(r: dict) -> dict:
    q, t = r["query"], r["target"]
    perception = r.get("perception") or {}
    query_cats = matching.query_categories(q.get("typed_category"), perception)
    v = matching.evaluate_candidate(
        image_score=r["image_score"], ml_decision=_ml_decision(r), query_mode=r["mode"],
        perception=perception, query_cats=query_cats, target_category=t.get("typed_category"),
        query_text=q.get("description"), target_text=t.get("description"))
    suggested = bool(v.shown and v.suggest_score is not None and matching.should_auto_match(
        v.suggest_score, v.suggest_decision, r["mode"], perception.get("decision")))
    return {"shown": v.shown, "suggested": suggested, "score": v.score, "category_check": v.category,
            "reason": v.reason}


def groups(r: dict) -> list[str]:
    q, t = r["query"], r["target"]
    out = []
    if r["mode"] == "text_only":
        out.append("evidence:text_only")
    elif q.get("description") or t.get("description"):
        out.append("evidence:image_text")
    else:
        out.append("evidence:image_only")
    typed = [normalize_category(x.get("typed_category")) for x in (q, t)]
    true = [normalize_category(x.get("true_category")) for x in (q, t)]
    if any(c is None for c in typed):
        out.append("category:other")
    if any(c is not None and tc is not None and c != tc for c, tc in zip(typed, true)):
        out.append("category:incorrect")
    elif all(c is not None for c in typed) and typed == true:
        out.append("category:correct")
    return out


def summarise(rows: list[dict]) -> dict:
    def metrics(sel):
        pos = [(r["object_id"], r["_v"]["shown"]) for r in sel if r["same_object"]]
        shown = [(r["object_id"], r["same_object"]) for r in sel if r["_v"]["shown"]]
        sug_pos = [(r["object_id"], r["_v"]["suggested"]) for r in sel if r["same_object"]]
        sug = [(r["object_id"], r["same_object"]) for r in sel if r["_v"]["suggested"]]
        return {"pairs": len(sel), "same_object_pairs": len(pos),
                "shown_precision": proportion(shown), "shown_recall": proportion(pos),
                "suggestion_precision": proportion(sug), "suggestion_recall": proportion(sug_pos),
                "unrelated_shown": sum(1 for r in sel if r["_v"]["shown"] and not r["same_object"])}
    names = sorted({g for r in rows for g in r["_groups"]})
    return {"all": metrics(rows), **{g: metrics([r for r in rows if g in r["_groups"]]) for g in names}}


def run(rows: list[dict], fold: str | None = None) -> dict:
    problems = validate(rows)
    if problems:
        raise PairError("; ".join(problems[:20]))
    if fold:
        rows = [r for r in rows if r.get("fold") == fold]
    for r in rows:
        r["_v"], r["_groups"] = judge(r), groups(r)
    by_fold = {}
    for f in sorted({r.get("fold") for r in rows if r.get("fold")}):
        by_fold[f] = summarise([r for r in rows if r.get("fold") == f])
    return {
        "status": PROVISIONAL,
        "rules": {"display_min_score": matching.display_min_score(), "candidate_min": dm.candidate_min(),
                  "auto_match_min_score": matching.AutoMatchPolicy.load().min_score,
                  "auto_match_source": matching.AutoMatchPolicy.load().source},
        "interval_method": METHOD_NOTE,
        "summary": summarise(rows),
        "by_fold": by_fold,
        "hidden_same_object_pairs": [{"pair_id": r["pair_id"], "reason": r["_v"]["reason"],
                                      "score": r["_v"]["score"], "groups": r["_groups"]}
                                     for r in rows if r["same_object"] and not r["_v"]["shown"]],
        "shown_unrelated_pairs": [{"pair_id": r["pair_id"], "score": r["_v"]["score"],
                                   "category_check": r["_v"]["category_check"], "groups": r["_groups"]}
                                  for r in rows if not r["same_object"] and r["_v"]["shown"]],
    }


def _safe_out(path: Path) -> Path:
    resolved = path.resolve()
    if (ROOT / "configs").resolve() in resolved.parents:
        raise SystemExit("Refusing to write evaluation output under configs/: "
                         "evaluation never changes production thresholds.")
    return resolved


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pairs", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=ROOT / "reports/campus/match_evidence_eval.json")
    ap.add_argument("--fold", default=None)
    ap.add_argument("--validate-only", action="store_true")
    args = ap.parse_args(argv)
    out = _safe_out(args.out)
    if not args.pairs.exists():
        print(f"NOT_COLLECTED: {args.pairs} does not exist (see docs/campus_validation/PROTOCOL.md)")
        return 2
    rows = [json.loads(line) for line in args.pairs.read_text().splitlines() if line.strip()]
    problems = validate(rows)
    if problems:
        print("INVALID:\n  " + "\n  ".join(problems[:50]))
        return 3
    if args.validate_only:
        print(f"OK: {len(rows)} pairs")
        return 0
    res = run(rows, args.fold)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1))
    print(json.dumps(res["summary"]["all"], indent=1))
    print(PROVISIONAL)
    return 0


if __name__ == "__main__":
    sys.exit(main())
