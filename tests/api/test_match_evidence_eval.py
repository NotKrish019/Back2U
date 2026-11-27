"""The evaluation tool runs the production rules and never writes configuration.
Rows below are synthetic fixtures for the tool's arithmetic, not evaluation data."""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("mee", ROOT / "scripts/evaluation/match_evidence_eval.py")
mee = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mee)


def row(pid, obj, same, score, qcat="wallet", tcat="wallet", true="wallet", qd=None, td=None, mode="image"):
    """``true`` is the TARGET's real kind; the query is always really a wallet."""
    return {"pair_id": pid, "object_id": obj, "same_object": same, "mode": mode, "image_score": score,
            "perception": {"decision": "SUPPORTED", "category": "wallet"},
            "query": {"typed_category": qcat, "true_category": "wallet", "description": qd},
            "target": {"typed_category": tcat, "true_category": true, "description": td}}


def test_groups_and_metrics():
    rows = [
        row("a", "o1", True, 0.50, td="small purse", qd="leather wallet"),      # different wording: shown
        row("b", "o2", True, 0.40, tcat="other"),                               # filed as other: shown
        row("c", "o3", True, 0.80, tcat="keys"),                                # wrong label, strong photo
        row("d", "o4", False, 0.02, tcat="laptop", true="laptop"),              # unrelated: hidden
        row("e", "o5", True, 0.05),                                             # genuine but too weak: hidden
    ]
    res = mee.run(rows)
    s = res["summary"]
    assert s["all"]["shown_recall"]["successes"] == 3 and s["all"]["shown_recall"]["n"] == 4
    assert s["all"]["unrelated_shown"] == 0
    assert s["category:other"]["pairs"] == 1 and s["category:incorrect"]["pairs"] == 1
    assert s["evidence:image_text"]["pairs"] == 1 and s["evidence:image_only"]["pairs"] == 4
    assert [h["pair_id"] for h in res["hidden_same_object_pairs"]] == ["e"]
    assert res["status"].startswith("PROVISIONAL")


@pytest.mark.parametrize("bad", [{"image_score": float("nan")}, {"image_score": 1.4}, {"mode": "x"},
                                 {"same_object": "yes"}])
def test_invalid_rows_are_rejected(bad):
    r = row("a", "o1", True, 0.5)
    r.update(bad)
    with pytest.raises(mee.PairError):
        mee.run([r])


def test_refuses_to_write_into_configs(tmp_path):
    pairs = tmp_path / "p.jsonl"
    pairs.write_text(json.dumps(row("a", "o1", True, 0.5)) + "\n")
    with pytest.raises(SystemExit):
        mee.main(["--pairs", str(pairs), "--out", str(ROOT / "configs" / "x.json")])
    assert not (ROOT / "configs" / "x.json").exists()
    assert mee.main(["--pairs", str(tmp_path / "missing.jsonl"), "--out", str(tmp_path / "o.json")]) == 2
    assert mee.main(["--pairs", str(pairs), "--out", str(tmp_path / "o.json")]) == 0
