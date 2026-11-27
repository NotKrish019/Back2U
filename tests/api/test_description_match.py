from src.api.services.description_match import compare, decide, extract, fuse

LOST_HP = "it has a v logo it is of hp brand and also there are few scratches on the lid"
FOUND_HP = "has a v logo in center and also stickers on the front"
LOST_MAC = "it is a macbook"


def test_extracts_brands_marks_and_counts():
    a = extract("There are 3 stickers on my black HP Victus")
    assert a.brands == {"hp"} and a.colors == {"black"}
    assert "count:3:sticker" in a.terms and "mark:sticker" in a.terms


def test_same_item_descriptions_share_identifying_marks():
    d = compare(LOST_HP, FOUND_HP)
    assert d.score >= 0.5 and {"logo", "v"} <= set(d.shared) and not d.brand_conflict


def test_unrelated_and_conflicting_brands():
    assert compare(LOST_MAC, FOUND_HP).score == 0.0
    assert compare("macbook with a cat sticker", "HP laptop with a cat sticker").brand_conflict


def test_one_shared_word_is_weak_evidence():
    assert compare("it has stickers on it", FOUND_HP).score <= 0.5


def test_missing_description_means_no_evidence():
    assert compare(None, FOUND_HP) is None and compare("", FOUND_HP) is None
    assert fuse(0.42, None) == 0.42


def test_fusion_separates_true_item_from_lookalike():
    # image probability alone barely separates them; descriptions do
    true_pair = fuse(0.45, compare(LOST_HP, FOUND_HP))
    lookalike = fuse(0.45, compare(LOST_MAC, FOUND_HP))
    assert true_pair > 0.75 > 0.25 > lookalike


def test_brand_conflict_pulls_score_down():
    assert fuse(0.9, compare("dell laptop", "hp laptop")) < 0.5


def test_text_only_results_are_never_candidate():
    assert decide(0.96, "review", None, query_mode="text_only") == "review"
    assert decide(0.05, "review", None, query_mode="text_only") == "reject"
    assert decide(0.96, "review", None, query_mode="image_text") == "candidate"


def test_uncertain_category_is_never_candidate():
    assert decide(0.95, "review", "UNCERTAIN") == "review"
    assert decide(0.95, "review", "SUPPORTED") == "candidate"
    assert decide(0.05, "candidate", "SUPPORTED") == "reject"
