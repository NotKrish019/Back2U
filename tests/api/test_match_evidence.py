"""Evidence-aware matching: different wording or a wrong category must not hide a genuine match,
while unrelated and zero-similarity items stay out. Rules: matching.evaluate_candidate.

Scores fed in are ML image probabilities (test inputs); everything after that is the real
production code: description_match.compare / fuse_evidence / fuse, context fusion, the category
rule and the display rule.
"""
import pytest

from src.api import models
from src.api.routers import retrieval as retrieval_router
from src.api.routers.reports import index_and_auto_match
from src.api.services import description_match as dm
from src.api.services import matching
from tests.api.test_match_filtering import Scripted, _ids, _search, world  # noqa: F401

FLOOR, CAND = dm.reject_below(), dm.candidate_min()
SUPPORTED = lambda cat: {"decision": "SUPPORTED", "category": cat}  # noqa: E731


def _ml_decision(p):
    return "candidate" if p >= CAND else ("reject" if p < FLOOR else "review")


def verdict(image, q_text=None, t_text=None, q_cats=("wallet",), t_cat="wallet", mode="image_text",
            perception=None):
    return matching.evaluate_candidate(
        image_score=image, ml_decision=_ml_decision(image), query_mode=mode,
        perception=perception if perception is not None else SUPPORTED(next(iter(q_cats), None)),
        query_cats=set(q_cats), target_category=t_cat, query_text=q_text, target_text=t_text)


# 1 -- the real laptop pair ------------------------------------------------------------------
LAPTOP_LOST_TEXT = "it is a macbook"                                          # rep_14950a12
LAPTOP_FOUND_TEXT = "has a v logo in center and also stickers on the front"   # rep_1826d803
LAPTOP_IMAGE_PROB = 0.2591   # measured on the live ML service, 2026-11-27


def test_laptop_pair_from_the_report_is_no_longer_hidden_by_missing_overlap():
    d = dm.compare(LAPTOP_LOST_TEXT, LAPTOP_FOUND_TEXT)
    assert d.score == 0.0 and not d.brand_conflict and not d.color_contradiction
    # the old fusion turned "no shared words" into -1.0 log-odds: 0.26 -> 0.11 (hidden)
    assert dm.fuse(LAPTOP_IMAGE_PROB, d) == pytest.approx(0.114, abs=1e-3)
    v = verdict(LAPTOP_IMAGE_PROB, LAPTOP_LOST_TEXT, LAPTOP_FOUND_TEXT, ("laptop",), "laptop")
    assert v.shown and v.score == pytest.approx(LAPTOP_IMAGE_PROB, abs=1e-4)
    assert v.decision == "review" and v.basis == "photo"
    # staff suggestions still use the conservative score: nowhere near the auto-match line
    assert v.suggest_score == pytest.approx(0.114, abs=1e-3)
    assert not matching.should_auto_match(v.suggest_score, v.suggest_decision, "image_text", "SUPPORTED")


# 2 + 3 -- different wording, no useful description ------------------------------------------
@pytest.mark.parametrize("a,b,cats", [
    ("Black leather wallet with a metal logo", "Small dark purse recovered outside the library", ("wallet",)),
    ("Silver laptop with a sticker near the keyboard", "Grey notebook computer recovered from the library", ("laptop",)),
])
def test_different_wording_is_inconclusive_not_negative(a, b, cats):
    v = verdict(0.45, a, b, cats, cats[0])
    assert v.shown and v.score == pytest.approx(0.45, abs=1e-4)


@pytest.mark.parametrize("a,b", [(None, None), ("", "found it"), ("lost it", None), ("my wallet", "a wallet")])
def test_empty_or_generic_descriptions_leave_the_image_score_alone(a, b):
    v = verdict(0.33, a, b)
    assert v.shown and v.score == pytest.approx(0.33, abs=1e-4) and v.basis == "photo"


def test_image_alone_still_needs_to_clear_the_reject_line():
    assert not verdict(FLOOR - 0.01, "leather wallet", "small purse").shown
    assert verdict(FLOOR, "leather wallet", "small purse").shown


# 4 + 5 + 11 -- wrong / "other" category, both directions --------------------------------------
@pytest.mark.parametrize("direction", ["lost", "found"])
def test_report_filed_as_other_is_still_matched(world, direction):
    rep, db = world["report"], world["db"]
    target_type = "found" if direction == "lost" else "lost"
    same_wallet = rep(target_type, None)          # filed under "Other"
    svc = Scripted([(same_wallet.item_instance_id, 0.58)], category="wallet")
    res = _search(db, svc, query_type=direction, item_category="wallet")
    assert _ids(res) == [same_wallet.report_id]
    assert res.results[0].category_check == "unknown"


@pytest.mark.parametrize("direction", ["lost", "found"])
def test_query_filed_as_other_still_finds_the_wallet(world, direction):
    rep, db = world["report"], world["db"]
    target_type = "found" if direction == "lost" else "lost"
    wallet = rep(target_type, "wallet")
    svc = Scripted([(wallet.item_instance_id, 0.58)], category="wallet", decision="UNCERTAIN")
    res = _search(db, svc, query_type=direction, item_category="other")
    assert _ids(res) == [wallet.report_id]


@pytest.mark.parametrize("direction", ["lost", "found"])
def test_mislabelled_report_surfaces_on_a_strong_photo_match_but_only_for_review(world, direction):
    rep, db = world["report"], world["db"]
    target_type = "found" if direction == "lost" else "lost"
    filed_as_keys = rep(target_type, "keys")      # actually the same wallet
    svc = Scripted([(filed_as_keys.item_instance_id, 0.83)], category="wallet")
    res = _search(db, svc, query_type=direction, item_category="wallet")
    assert _ids(res) == [filed_as_keys.report_id]
    r = res.results[0]
    assert r.category_check == "conflict" and r.decision == "review"   # a person must look


# 6 + 7 -- genuinely unrelated stays out, both directions ------------------------------------
@pytest.mark.parametrize("direction", ["lost", "found"])
@pytest.mark.parametrize("label", ["laptop", None])
@pytest.mark.parametrize("image", [0.0, 0.02, 0.4])
def test_unrelated_laptop_never_appears_for_a_wallet(world, direction, label, image):
    """0.0 / 0.02: realistic cross-category scores. 0.4: a laptop labelled 'laptop' with a
    middling photo score is still not shown to a wallet search (a label conflict needs a
    candidate-level photo). Unlabelled (None) at 0.4 would be shown: it has no kind to conflict."""
    rep, db = world["report"], world["db"]
    target_type = "found" if direction == "lost" else "lost"
    laptop = rep(target_type, label)
    svc = Scripted([(laptop.item_instance_id, image)], category="wallet")
    res = _search(db, svc, query_type=direction, item_category="wallet")
    expect_shown = label is None and image >= FLOOR
    assert (laptop.report_id in _ids(res)) is expect_shown


# 8 -- strong multimodal match ranks first ---------------------------------------------------
def test_shared_identifying_details_rank_a_pair_above_a_photo_only_lookalike(world):
    rep, db = world["report"], world["db"]
    same = rep("found", "laptop", description="black HP Victus, two stickers on the lid, scratch near hinge")
    lookalike = rep("found", "laptop", description="black laptop left in the lab")
    svc = Scripted([(lookalike.item_instance_id, 0.74), (same.item_instance_id, 0.70)], category="laptop")
    res = _search(db, svc, item_category="laptop",
                  text="My HP Victus has two stickers on the lid and a scratch near the hinge")
    assert _ids(res) == [same.report_id, lookalike.report_id]
    top = res.results[0]
    assert top.similarity_score > 0.74 and top.match_basis == "photo_and_description"
    assert res.results[1].match_basis == "photo"


# 9 -- explicit contradictions still count --------------------------------------------------
@pytest.mark.parametrize("a,b,contradiction", [
    ("HP laptop with stickers", "Dell laptop with stickers", True),      # different brands
    ("red wallet", "blue wallet", True),                                 # clearly different colours
    ("silver laptop", "grey laptop", False),                             # neighbours: phrasing
    ("navy wallet", "blue wallet", False),
    ("black wallet", "wallet with a zip", False),                        # colour on one side only
])
def test_only_explicit_contradictions_lower_the_score(a, b, contradiction):
    v = verdict(0.6, a, b)
    if contradiction:
        assert v.score < 0.6
    else:
        assert v.score >= 0.6


def test_a_brand_contradiction_can_push_a_weak_photo_match_out():
    assert verdict(0.3, "Apple MacBook", "Dell XPS").shown is False      # 0.3 -> ~0.02


# 10 -- unsupported photos -------------------------------------------------------------------
@pytest.mark.parametrize("direction", ["lost", "found"])
def test_unsupported_photo_still_returns_nothing(world, direction):
    from src.api.schemas import RetrievalResult
    rep, db = world["report"], world["db"]
    target = rep("found" if direction == "lost" else "lost", None)

    class Unsupported(Scripted):
        def search(self, query, allowed_ids=None):
            return RetrievalResult(model_version="x", results=[], status="UNSUPPORTED_ITEM",
                                   mode="image", perception={"decision": "UNSUPPORTED_ITEM"})

    res = _search(db, Unsupported([(target.item_instance_id, 0.99)]), query_type=direction,
                  item_category="other")
    assert res.status == "UNSUPPORTED_ITEM" and res.results == []


def test_other_is_not_unsupported():
    """A typed "other" asserts no kind; it is not the gate's UNSUPPORTED_ITEM verdict."""
    assert matching.query_categories("other") == set()
    assert matching.query_categories("other", {"decision": "UNSUPPORTED_ITEM", "category": None}) == set()
    assert matching.query_categories("other", SUPPORTED("wallet")) == {"wallet"}


def test_text_only_search_cannot_overrule_a_category_label():
    v = verdict(0.9, "black leather wallet", "black leather wallet", ("wallet",), "laptop",
                mode="text_only", perception={})
    assert not v.shown and v.reason == "category_conflict"


# auto-match (staff suggestions) unchanged -----------------------------------------------------
def test_staff_suggestions_keep_the_conservative_score(world, monkeypatch):
    rep, db = world["report"], world["db"]
    lost = rep("lost", "wallet", description="black leather wallet with a metal logo")
    shared = rep("found", "wallet", description="black leather wallet, metal logo on the front")
    no_overlap = rep("found", "wallet", description="small purse recovered outside")
    mislabelled = rep("found", "keys", description="black leather wallet with a metal logo")
    svc = Scripted([(shared.item_instance_id, 0.72), (no_overlap.item_instance_id, 0.75),
                    (mislabelled.item_instance_id, 0.95)], category="wallet")
    monkeypatch.setattr(retrieval_router, "_retrieval_service", svc)
    index_and_auto_match(db, lost)
    made = {m.found_report_id for m in db.query(models.CandidateMatch)
            .filter(models.CandidateMatch.lost_report_id == lost.report_id)}
    # shared details: suggested. No overlap (0.75 -> 0.52 conservative): shown to the owner, not
    # suggested. Category conflict: shown for review, never suggested.
    assert made == {shared.report_id}
    assert matching.AutoMatchPolicy.load().min_score == 0.7
    shown = _ids(_search(db, svc, item_category="wallet", text=lost.description,
                         exclude_report_id=lost.report_id))
    assert set(shown) == {shared.report_id, no_overlap.report_id, mislabelled.report_id}


def test_suggestion_fields_are_never_sent_to_clients(world):
    rep, db = world["report"], world["db"]
    w = rep("found", "wallet")
    res = _search(db, Scripted([(w.item_instance_id, 0.8)]), item_category="wallet")
    body = res.model_dump()["results"][0]
    assert "suggestion_score" not in body and "suggestion_decision" not in body
    assert body["match_basis"] == "photo" and body["category_check"] == "match"
