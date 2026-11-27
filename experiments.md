# Experiments: results by dataset

Each result is kept under the dataset it was measured on. **Numbers from different datasets are not comparable, and none of them is a campus or real-world deployment result.** The detailed history before this repair is in `docs/EXPERIMENT_LOG.md` and `docs/DEVELOPMENT_LOG.md`.

| Dataset | What it is | Realism for Back2U |
|---|---|---|
| **Objectron** (held-out split, 50 photos / 24 objects) | multi-view video frames; M4-C was trained on other Objectron objects | lowest: same video, same background, and the training domain |
| **CO3D** (research-only, 90–153 objects) | multi-view turntable-style videos; never used for training | medium-low: same capture session for query and gallery |
| **Wikimedia Commons** (281 curated photos) | single real photographs from many cameras and settings | real photos, but no repeated object identity, so only category / open-set questions |
| **Campus** (planned, 28 objects × 4 views) | owner photo vs. finder photo of the same item, on different backgrounds | the target; **NOT COLLECTED** |

---

## Objectron

| Exp | Metric | Value | Source |
|---|---|---:|---|
| E005 | SigLIP2 full-image Recall@1 / R@5 / MRR | 0.94 / 1.00 / 0.97 | `docs/EXPERIMENT_LOG.md` |
| E005 | SigLIP2 + DINOv2 fusion Recall@1 | 0.96 | same |
| E005 | detector crop vs. full image | −6 to −12 pts R@1 | same |

These figures are small-sample, in-domain numbers. **Do not quote 0.94 as real-world re-identification accuracy.**

## CO3D (held out from training)

| Exp | Date | Metric | Value | Source |
|---|---|---|---:|---|
| R1 probe | 2026-11-19 | SigLIP2 full-image R@1 / R@5 / MRR, 59 objects, frame 0 → middle frame | 0.75 / 0.86 / 0.81 | scratch probe (re-run with `calibrate_match_threshold.py`) |
| R1 probe | 2026-11-19 | M4-C visual R@1 | 0.61 | same |
| R1 probe | 2026-11-19 | 0.7·SigLIP2 + 0.3·M4-C fusion R@1 / R@5 | 0.73 / 0.92 | same |
| R2 match threshold | 2026-11-20 | R@1 with 90 objects (test split, clean / perturbed) | 0.68 / 0.68 | `reports/calibration/match_threshold_calibration.json` |
| R2 | 2026-11-20 | mean cosine: true object vs. best impostor (test) | 0.83 vs 0.81 | same |
| R2 | 2026-11-20 | auto-match at reranker prob ≥ 0.65 (old cutoff): precision / recall / open-set false-match rate | 0.59 / 0.40 / 0.20 | same |
| R2 | 2026-11-20 | auto-match at **≥ 0.90 (deployed)**: precision / recall / FMR (test, 156 queries) | **0.91 / 0.13 / 0.006** | same, `configs/matching_thresholds.json` |
| G1 gate | 2026-11-20 | supported frames → correct SUPPORTED (63 test frames) | 0.90 | `reports/calibration/open_set_gate_calibration.json` |

## Wikimedia Commons (open-set gate)

Gate calibration ran on 2026-11-20 (`reports/calibration/open_set_gate_calibration.json`, test split).

| Metric | Value |
|---|---:|
| fitted temperature (NLL 2.32 → 0.26) | T = 0.0094 |
| AUROC supported vs. unsupported (MSP / energy / max-cosine) | 0.996 / 0.998 / 0.998 |
| supported → correct SUPPORTED | 0.86 |
| supported → wrong-category SUPPORTED | 0.08 (antique book bindings read as wallets) |
| supported → UNSUPPORTED_ITEM (hard stop) | 0.02 |
| in-vocabulary unsupported → SUPPORTED | 1 / 71 |
| held-out unsupported (no prompt) → SUPPORTED | 1 / 28 |
| blurred (r = 6) supported → hard stop | 0.07 |

## Latency (2026-11-20)

Setup: Apple-silicon CPU, 8 cores, torch 2.14, transformers 5.17, batch size 1, CO3D photos ~1035×1066 px, gallery of 40. Source: `reports/benchmarks/latency_before_after.json`.

| | before (detector on every request) | after (`full_image` skips detector) |
|---|---:|---:|
| warm query, median / p90 | 2.52 s / 2.87 s | **0.13 s / 0.15 s** |
| gallery add, median | 2.59 s | **0.14 s** |
| model load (cold start) | 17 s | 17 s |

Grounding DINO accounted for about 2.4 s of the 2.5 s. The SigLIP2 image embedding (~0.10 s) is now computed once per query and reused for both the gate and retrieval.

## Real app photos (app.db, 2026-11-23): scorer replaced

Same HP laptop photographed in 3 sessions (bed, desk, desk with charger), plus 2 MacBook photos and 1 backpack.

| Pair | old reranker (M4-C heavy) | new: SigLIP2 rotation-max + description fusion |
|---|---:|---:|
| found HP ↔ lost HP ("v logo, hp") | 0.33 | **0.88** candidate |
| found HP ↔ lost HP (charger photo, "3 stickers") | 0.16 | **0.74** candidate |
| lost HP ↔ found HP | 0.33 | **0.79** candidate |
| lost MacBook ↔ found HP | **0.58** (ranked above the true item) | 0.11 reject |

Diagnosis: the reranker needed M4-C ≥ 0.88 to reach 0.90, but cross-session photos of one object give M4-C 0.46–0.60, and M4-C ranked the MacBook higher. Image-only signals tried and rejected: detector crops, raw DINOv2, DINOv2 patch mutual-NN, SIFT+homography (none separated the true laptop from the MacBook). Image evidence identifies the *kind* of item; the description identifies the *item*. Settings: `configs/instance_score.json`, `configs/matching_thresholds.json` (auto-match 0.70, provisional). n = 7 photos: a sanity check, not a calibration.

## Campus

**NOT COLLECTED.** Protocol, schema, consent form and evaluation script are ready: `docs/campus_validation/PROTOCOL.md` and `scripts/evaluation/campus_eval.py`. Running the script without photos prints `NOT_COLLECTED` and exits with code 2.

## Location + time context added to matching (2026-11-27)

Before this change, matching used only the photo (SigLIP2 rotation-max) and lost-vs-found description overlap. Location and time were stored and shown, but never scored. `src/api/services/context_match.py` now adds both, in log-odds after the description term. Weights are in `configs/instance_score.json` → `context`: hand-set, **not calibrated**; rollback with `CONTEXT_FUSION=0`.

- **Same place:** supporting evidence (small boost).
- **Different place:** weak penalty, because people carry items around.
- **Found more than 12 h *before* it was lost:** strong penalty (physically impossible).
- **Found within 3 days after:** small boost.
- **Found more than 60 days after:** small penalty.

New reports store the time as structured data (`attributes.event_at`). For older reports, the date is read from the "(date, time)" suffix of the location only when it is unambiguous; the filing time settles day/month order.

Live backend, same app.db reports as above, image + description query, before → after adding place/time:

| Pair | image + description | + place/time | Reason shown |
|---|---:|---:|---|
| found HP → lost HP ("5th floor") | 0.878 candidate | **0.960** candidate | same place (5th, floor); found 50 min after it was lost |
| found HP → lost HP (charger photo) | 0.739 candidate | **0.904** candidate | same place (5th, floor, lab); found 45 min after |
| lost HP (charger photo) → found HP | 0.623 review | **0.846** candidate | same as above |
| lost MacBook → found HP | 0.114 reject | **0.087** reject | different place; found 48 days after it was lost |
| lost backpack → found HP | 0.003 reject | 0.002 reject | different place |

n = 4 real items. This is a sanity check that the context term moves scores in the right direction, not an accuracy measurement. All three true pairs here share the same place and time, so context can only help them; a true pair found somewhere else would lose a little. Refit on campus pairs.
