# Matching directions and the auto-match threshold

Code: `src/api/services/matching.py` (single source of truth). Config: `configs/matching_thresholds.json`. Calibration: `scripts/evaluation/calibrate_match_threshold.py` → `reports/calibration/match_threshold_calibration.json`.

## 1. Directions (enforced in the backend)

| Query | Compared against | Never |
|---|---|---|
| `POST /retrieval/search` with `query_type: "lost"` (default) | **open found** reports | lost reports, resolved/closed reports, deleted reports, the query's own report |
| a new **found** report (auto-match) | **open lost** reports | found reports, inactive reports, itself |
| a new **lost** report (auto-match) | **open found** reports | lost reports, inactive reports, itself |

**How it is enforced:**
1. The backend computes the eligible set from the database.
2. The ML service ranks only those items (`allowed_ids`). Restricting before ranking means ineligible look-alikes cannot push an eligible item out of the top-k.
3. The backend re-checks every returned row against the live database row before responding.

**Gallery contents:** lost and found reports both live in one gallery, because a found report must be compared with lost photos. Direction is therefore a query-time filter, not a separate index.

## 1b. Which results are shown (candidate rule)

Code: `matching.evaluate_candidate`, the one function used by `POST /retrieval/search`, by auto-match when a lost **or** found report is filed, and by `scripts/evaluation/match_evidence_eval.py`.

**Stage 1: retrieval.**
- The image model ranks every open report of the opposite type.
- A typed category never removes a report before ranking, so a wallet filed as "keys" or "Other" is still compared.
- This adds no model calls: ranking is a vector search over the eligible ids.

**Stage 2: ranking score** (`description_match.fuse_evidence`). This is the score people see:
- It starts from the image probability.
- Shared identifying details (overlap above `description.neutral`) raise it.
- Little or no word overlap is *inconclusive* and leaves the score unchanged. "Silver laptop with a sticker" and "grey notebook computer" describe one object in different words.
- Only explicit contradictions lower it:
  - two different named brands (`brand_conflict_penalty`);
  - named colours that are not neighbours (`color_conflict_penalty`; red vs blue counts, silver vs grey does not).
- Place/time context is applied as before.

**Stage 3: shown if:**
- the score is a finite probability in (0, 1]; missing, NaN, infinite, negative or malformed scores are dropped, never treated as 0;
- the score is ≥ `decision.reject_below` (**0.15**);
- the decision is not `reject`.

The 0.15 line is on the same probability scale as the image score, because fusion happens in log-odds of that probability. A photo-only match therefore qualifies on the same line, and no separate image threshold is needed.

**Item kind:**
- The query's kinds are the typed category plus the open-set gate's category, the latter only when the gate says `SUPPORTED`.
- `match` or `unknown` (either side typed "Other"): no effect.
- `conflict` (both kinds known and different): shown only if the photo alone is a candidate-level match (image probability ≥ `decision.candidate_min`, 0.65). Even then the decision is always `review`, and it is never auto-matched.
- Different kinds of item score about 0.01–0.02 on the image, so a wallet search still never sees a laptop.
- A typed "Other" asserts nothing. It is not the gate's `UNSUPPORTED_ITEM`, which still stops the search.

**Results** carry `match_basis` (`photo` | `photo_and_description` | `description`) and `category_check`. The UI labels every result "Potential match · … · not verified".

### Where people see potential matches (both directions)

`GET /reports/{id}/potential-matches` (report owner only) recomputes a saved report's matches with the same `report_query` + `run_search` that auto-match uses:
- a **found** report lists open **lost** reports;
- a **lost** report lists open **found** reports.

**Where it appears in the app:**
- the found-report confirmation screen;
- My reports → "View potential matches" (`/matches?report_id=…`).

**Behaviour:**
- **Nothing is stored,** so a refresh can't create duplicates, and closed or deleted reports drop out by themselves.
- **No `CandidateMatch` is written for a potential match.** A `CandidateMatch` is a staff suggestion, and it grants the original found photo and the finder's email (`services/privacy.py`).
- **Each result has `staff_suggested`,** saying whether such a suggestion exists for the pair.
- **If the ML service is unavailable,** the endpoint returns 503 `ML_UNAVAILABLE`, and the UI says "couldn't be completed", not "no matches".

### Staff suggestions keep the conservative score

Auto-match (§2) is decided on the **unchanged** conservative fusion (`description_match.fuse`, where no overlap counts against the pair) and the unchanged threshold:
- `auto_match_min_score` **0.7**, from `configs/matching_thresholds.json`.
- The 0.90 value in §3 below is the superseded 2026-11-20 reranker calibration.

**Why it stays conservative:** image evidence alone says "same kind of item", not "this exact item" (other laptops score as high as the true one; see `configs/instance_score.json`). So a photo-only potential match is shown to the owner but is not turned into a staff suggestion.

The conservative score is computed alongside and never sent to clients.

### Provisional: what is needed to tune this responsibly

Every value above was hand-set on 7 photos and is **not a calibration**.

**Data to collect** (protocol: `docs/campus_validation/PROTOCOL.md`):
- **Pairs:** real lost/found report pairs from campus.
- **Two different people per object:** the owner and the finder each photograph and describe the same object, so wording differs naturally.
- **Hard negatives:** same-kind look-alikes (other black laptops, other wallets).
- **Typed categories as people actually chose them,** including mislabels and "Other", plus the true category.
- **Size:** enough objects per category that 95% intervals are informative (tens of objects per category, not single digits).

**Procedure:**
1. Run the ML service on every pair to get `image_score`.
2. Write the pairs as JSONL (format in `scripts/evaluation/match_evidence_eval.py`).
3. Choose any new values on one fold only, and report on the other.
4. The tool reports shown and suggestion precision/recall separately for each group: image-only, image+text, text-only, correct / incorrect / "Other" category.
5. The tool refuses to write into `configs/`. Thresholds change only by a deliberate, reviewed edit.

## 2. Auto-match rule

A `CandidateMatch` row (a suggestion that staff review) is created only when **all** of these hold:
- The query had an image. Text-only queries are never automatic.
- The open-set gate said `SUPPORTED`. `UNCERTAIN` and `UNSUPPORTED_ITEM` are never automatic.
- The ML decision is `candidate`, meaning the reranker probability is ≥ 0.65.
- The reranker probability is ≥ `auto_match_min_score` (currently **0.90**).

**A match is never ownership.** Ownership is decided separately: the claim proof is reviewed and staff approve the claim (`PATCH /admin/claims/{id}`). Accepting a candidate match records only that staff think the two reports describe the same item.

**Score used:**
- The reranker *probability*: logistic regression on `[siglip_cos, m4c_cos, text_cos, text_missing]`.
- Raw cosine is not a probability and is not thresholded directly.
- The text-only path uses a hand-set sigmoid, `(cos − 0.20) × 15`. It is uncalibrated, which is one more reason text-only never auto-matches.

## 3. Calibration (CO3D, 2026-11-20)

**Data:**
- **Objects:** 90 physical objects (laptop / cellphone / book; CO3D research-only, held out from M4-C training).
- **Queries:** 2 later frames per object, each run clean and with a phone-style perturbation (crop, brightness/colour, blur, JPEG q=35), giving 360 queries.
- **Split:** by object, 60% calibration and 40% test.

**Protocols:**
- **Closed set:** the true object is in the gallery.
- **Open set:** the true object is removed. Any auto-match is then a false match, and this is the common lost-and-found case.

**Precision formula:** `TP / (TP + FP_closed + FP_open)`. This assumes half of all searches have their item present.

**Results on the TEST split (156 queries, clean and perturbed):**

| threshold | precision | recall | F1 | false-match rate (open set) | wrong top-1 auto-match (closed) |
|---:|---:|---:|---:|---:|---:|
| 0.50 | 0.50 | 0.51 | 0.51 | 0.37 | 0.14 |
| **0.65** (old `candidate` cutoff) | 0.59 | 0.40 | 0.48 | **0.20** | 0.08 |
| 0.80 | 0.70 | 0.28 | 0.40 | 0.07 | 0.04 |
| 0.85 | 0.82 | 0.20 | 0.32 | 0.03 | 0.02 |
| **0.90** (selected) | **0.91** | **0.13** | 0.22 | **0.006** | 0.006 |
| 0.93 | 1.00 | 0.06 | 0.11 | 0.00 | 0.00 |

**Choosing 0.90:**
- **Rule:** the smallest threshold whose *calibration* precision is ≥ 0.95. On calibration it gave precision 1.00 at recall 0.10.
- **Test result:** precision 0.91, from 20 TP, 1 wrong top-1 and 1 open-set false match. That is below the 0.95 target, and the sample is small, so the value is provisional.
- **Before this change:** every opposite-type result in the top 5 became a pending match, with no threshold at all.
- **Precision–recall trade-off:** recall is low by design. People can still see the ranked results of their own search, and staff can still review them; only the automatic suggestion is held to the precision bar.

**Why the separation is weak:**
- **Look-alikes score high:** the mean cosine to the true object is 0.83, versus 0.81 to the best same-category impostor (test split). Many CO3D objects are look-alikes, such as black laptops and similar phones.
- **Retrieval is imperfect:** Recall@1 is 0.68 on this 90-object gallery.
- **Do not compare with Objectron:** the 0.94 Recall@1 in older reports was measured on Objectron and is not comparable.

## 4. Modality differences

| Query | Score | Calibrated? | Auto-match |
|---|---|---|---|
| image only | reranker probability, `text_missing=1` | yes (this document) | yes, at ≥ 0.90 |
| image + text | reranker probability with `text_cos` | reranker fitted with text; the threshold was calibrated on image-only pairs | yes, at ≥ 0.90 (provisional) |
| text only | sigmoid of SigLIP2 text↔image cosine | **no** | **never** |

## 5. Changing it

- **Environment override:** `AUTO_MATCH_MIN_SCORE=0.93` overrides the file.
- **Re-calibration:** re-run `python scripts/evaluation/calibrate_match_threshold.py --write-config` after any model change.
- **Campus data:** once campus data exists (`docs/campus_validation/PROTOCOL.md`), re-select the threshold with 2-fold cross-validation on it. It reflects the deployment far better than CO3D.
