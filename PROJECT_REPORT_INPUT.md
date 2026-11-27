# PROJECT_REPORT_INPUT: Back2U

Source material for the Live Project report. Everything below was read from the code, configuration and committed docs on **2026-11-23** (branch `main`, last commit `7f900f0`, plus the uncommitted working tree). File paths are relative to the project root. Where the code and the README disagree, this document follows the code and says so.

---

## 1. Project overview

| | |
|---|---|
| **Name** | Back2U (repository folder `LiveProject`; backend `PROJECT_NAME` setting = "Multimodal Instance Retrieval"; ML model name `lp-riem-mm1`) |
| **Type** | Web application: campus lost-and-found with machine-learning matching |
| **Live model version string** | `lp-riem-mm1-phase1-crop-v1+m4c.7aef423c` (built in `src/inference/versioning.py`) |

**Description.** Back2U is a campus lost-and-found web application. A person who lost an item files a *lost* report; a person who found one files a *found* report. Each report has a category, a description, a location/date, and optionally a photo. When a report is created, the photo is embedded by an ML service and compared only against open reports of the opposite type. Likely pairs are stored as *candidate matches* for staff review. Users can also search at any time by photo, text, or both. Ownership is never decided by the model: the claimant submits a written proof, and a staff member approves or denies the claim on a staff dashboard. Until a match or an approved claim exists, found-item photos are shown to the public only as a server-side blurred copy.

**Problem it solves** (from `README.md` §1 and the implemented features):
- Lost-property information on campus is scattered across notice boards, chat groups and a front desk, and is not searchable.
- Keyword search fails because two people describe the same object differently; Back2U compares photos as well as text.
- Handing an item to the wrong person is a risk; Back2U needs a staff-approved claim with written proof, and blurs found photos so a false claimant cannot copy identifying details.

**Target users** (roles implemented in code):
| Role | How identified in code | What they can do |
|---|---|---|
| Anonymous visitor | no token (`get_optional_user` returns `None`) | browse and search reports; sees found photos blurred |
| Registered user (student / staff member as a person) | Firebase ID token → `users` row (auto-created) | file lost/found reports, edit/delete own reports, see own matches, submit claims |
| Staff / admin | `users.is_admin == "true"` (set by `scripts/create_admin.py`) | dashboard overview, approve/deny claims, accept/reject candidate matches, list reports/items, trigger re-index |

**Supported item categories** (fixed set, `src/categories.py` `CANONICAL_CATEGORIES`): `laptop`, `mobile_phone`, `wallet`, `earphones`, `headphones`, `keys`, `book`.

---

## 2. Technology stack (exact versions)

Runtime versions on the development machine: **Python 3.14.2**, **Node.js v24.13.0**, OS Windows 11. `requirements.txt` states "tested with Python 3.14".

### 2.1 Backend + ML (Python, `requirements.txt`, all pinned with `==`)
| Area | Package | Version |
|---|---|---|
| Deep learning | torch | 2.14.0 |
| | torchvision | 0.29.0 |
| | transformers (Grounding DINO + SigLIP2) | 5.17.0 |
| | safetensors | 0.8.0 |
| Vector search | faiss-cpu | 1.15.1 |
| Classical ML (reranker / calibration) | scikit-learn | 1.9.1 |
| Numerics / images | numpy | 2.5.3 |
| | pillow | 12.3.0 |
| | pillow-heif (iPhone HEIC/HEIF) | 1.8.1 |
| Web API | fastapi | 0.141.1 |
| | uvicorn | 0.53.0 |
| | python-multipart | 0.0.32 |
| | pydantic | 2.13.5 |
| | pydantic-settings | 2.15.0 |
| Database | SQLAlchemy | 2.0.54 |
| | alembic | 1.20.0 |
| | psycopg2-binary (only for PostgreSQL) | 2.9.13 |
| Auth | firebase-admin | 7.7.0 |
| | PyJWT | 2.15.0 |
| Utilities | python-dotenv 1.2.3, requests 2.34.2, pandas 3.0.6, tqdm 4.70.1 | |
| Tests | pytest 9.1.1, httpx 0.28.1 | |
| Optional (not installed by default) | matplotlib; tensorflow + Objectron (dataset ingestion only) | |

Also used at runtime: OpenCV `cv2` 5.0.0 is installed in the environment but is **not** imported by the production code path.

### 2.2 Frontend (`frontend/package.json`)
| Package | Version spec |
|---|---|
| next | 14.2.35 (App Router) |
| react / react-dom | ^18 |
| typescript | ^5 |
| tailwindcss / @tailwindcss/postcss | ^4.3.3 |
| firebase (JS SDK, authentication) | ^12.19.0 |
| three (+ @types/three) | ^0.170.0 |
| gsap | ^3.15.0 |
| framer-motion | ^13.5.1 |
| lucide-react (icons) | ^1.49.0 |
| react-datepicker | ^9.1.0 |
| clsx ^2.1.1, tailwind-merge ^3.7.0 | |
| dev: eslint ^8, eslint-config-next 14.2.35, postcss ^8.5.28, autoprefixer ^10.6.1, @types/node ^20, @types/react ^18 | |

### 2.3 Pre-trained models (`src/inference/versioning.py`)
| Model | Identifier | Used for |
|---|---|---|
| SigLIP2 base | `google/siglip2-base-patch16-224` (768-d) | image & text embeddings, open-set gate, primary retrieval |
| DINOv2 ViT-S/14 | `facebookresearch/dinov2:dinov2_vits14` (torch hub) | frozen backbone for M4-C |
| M4-C projection head (trained in-project) | `models/checkpoints/m4_c/best_val_recall_at_1.pt` (384→512→256) | secondary visual embedding (stored, no longer used for the match score) |
| M2 category head (trained in-project) | `models/checkpoints/m2_category_head.pth` | optional classifier (`ML_CLASSIFY_MODE`) |
| Grounding DINO tiny | `IDEA-Research/grounding-dino-tiny` | object detector for crops (off by default) |
| Logistic-regression reranker | `models/reranker_calibration.pkl` | legacy scorer, used only when `ML_SCORER=reranker` |

### 2.4 Infrastructure
- Database: SQLite file `app.db` by default (`DATABASE_URL`), PostgreSQL supported via SQLAlchemy + psycopg2. Migrations: Alembic (`alembic/versions/f6cccf8e6c68_initial_schema.py`, `d4424d4d608c_add_matches_claims_embeddings_.py`).
- Vector store: FAISS inner-product indexes plus `.npy` matrices on disk (`data/gallery/`).
- Authentication provider: Firebase Authentication (Google sign-in, email/password, phone OTP via reCAPTCHA).

---

## 3. Folder structure (3 levels; `node_modules`, venvs, `.git`, caches, DB backups and generated data collapsed)

```text
LiveProject/
├── alembic/
│   ├── versions/
│   │   ├── d4424d4d608c_add_matches_claims_embeddings_.py
│   │   └── f6cccf8e6c68_initial_schema.py
│   ├── env.py
│   ├── README
│   └── script.py.mako
├── configs/
│   ├── campus_validation/
│   │   └── … (1 entries: generated data / assets)
│   ├── instance_score.json
│   ├── matching_thresholds.json
│   └── open_set_gate.json
├── data/
│   └── … (5 entries: generated data / assets)
├── docs/
│   ├── campus_validation/
│   │   ├── COLLECTION_READINESS_DECISIONS.md
│   │   ├── CONSENT_FORM.md
│   │   ├── EXECUTION_PLAN.md
│   │   └── PROTOCOL.md
│   ├── design/
│   │   ├── UI_DESIGN_SPEC.md
│   │   └── UI_IMPLEMENTATION_PLAN.md
│   ├── diagrams/
│   │   ├── 1_ml_pipeline_before.png
│   │   ├── 2_ml_pipeline_now.png
│   │   ├── 3_user_flow_before.png
│   │   ├── 4_user_flow_now.png
│   │   └── 5_architecture_before_vs_now.png
│   ├── planning/
│   │   ├── DATASET_STRATEGY.md
│   │   ├── IMPLEMENTATION_PLAN.md
│   │   ├── MASTER_PLAN.md
│   │   └── RESEARCH_PLAN.md
│   ├── presentation/
│   │   └── … (1 entries: generated data / assets)
│   ├── requirements/
│   │   ├── PRD.md
│   │   └── SRD.md
│   ├── DEVELOPMENT_LOG.md
│   ├── EXPERIMENT_LOG.md
│   ├── MATCHING_THRESHOLDS.md
│   ├── OPEN_SET_GATE.md
│   └── PRIVACY.md
├── frontend/
│   ├── public/
│   │   └── … (8 entries: generated data / assets)
│   ├── src/
│   │   ├── app/
│   │   ├── components/
│   │   ├── lib/
│   │   ├── services/
│   │   └── styles/
│   ├── .env.example
│   ├── next-env.d.ts
│   ├── next.config.mjs
│   ├── package-lock.json
│   ├── package.json
│   ├── postcss.config.js
│   ├── README.md
│   └── tsconfig.json
├── logs/
│   └── … (6 entries: generated data / assets)
├── models/
│   ├── checkpoints/
│   │   └── … (10 entries: generated data / assets)
│   ├── reranker_calibration.pkl
│   └── reranker_calibration_v2.pkl
├── reports/
│   └── … (12 entries: generated data / assets)
├── scripts/
│   ├── datasets/
│   │   ├── audit_dataset_metadata.py
│   │   ├── build_splits.py
│   │   ├── build_training_pairs.py
│   │   ├── co3d_pilot_acquire.py
│   │   ├── download_sample_images.py
│   │   ├── download_selected_data.py
│   │   ├── extract_sequence_views.py
│   │   ├── filter_clutter.py
│   │   ├── ingest_coil100.py
│   │   ├── ingest_custom.py
│   │   ├── ingest_data.py
│   │   ├── ingest_objectron_tfrecords.py
│   │   ├── ingest_unknown.py
│   │   ├── preprocess_object_crops.py
│   │   ├── regression_assets.py
│   │   └── seed_comprehensive_demo_data.py
│   ├── demo/
│   │   ├── create_demo_match.py
│   │   ├── interactive_search.py
│   │   ├── quick_inference.py
│   │   ├── run_multimodal_search.py
│   │   ├── run_text_search.py
│   │   └── verify_ownership.py
│   ├── evaluation/
│   │   ├── configs/
│   │   ├── public_datasets/
│   │   ├── templates/
│   │   ├── analyze_hard_negatives.py
│   │   ├── audit_real_world_data.py
│   │   ├── benchmark_latency.py
│   │   ├── benchmark_retrieval_methods.py
│   │   ├── build_phase2_manifest.py
│   │   ├── calibrate_match_threshold.py
│   │   ├── calibrate_open_set.py
│   │   ├── campus_eval.py
│   │   ├── campus_validation_plan.py
│   │   ├── category_hinted_detector_eval.py
│   │   ├── co3d_apply_qc.py
│   │   ├── co3d_aspect_diagnostics.py
│   │   ├── co3d_background_shortcut.py
│   │   ├── co3d_category_restricted_eval.py
│   │   ├── co3d_pilot_analysis.py
│   │   ├── co3d_pilot_contact_sheets.py
│   │   ├── co3d_qc_prepare.py
│   │   ├── evaluate_grounding_dino.py
│   │   ├── evaluate_m2b_gate.py
│   │   ├── evaluate_m2c_open_set.py
│   │   ├── evaluate_siamese.py
│   │   ├── measure_text_and_latency.py
│   │   ├── qualitative_audit_m4.py
│   │   ├── qualitative_audit_m4b.py
│   │   ├── qualitative_audit_m4d.py
│   │   ├── README.md
│   │   ├── run_final_evaluation.py
│   │   ├── run_manual_test_suite.py
│   │   └── run_preprocessing_eval.py
│   ├── training/
│   │   ├── run_baseline.py
│   │   ├── run_m2_perception.py
│   │   ├── run_m3_baseline.py
│   │   ├── run_m5_siglip.py
│   │   ├── run_m5_siglip2.py
│   │   ├── train.py
│   │   ├── train_calibrated_reranker.py
│   │   ├── train_m2_classifier.py
│   │   ├── train_m4.py
│   │   ├── train_m4b.py
│   │   ├── train_m4c.py
│   │   ├── train_m4d.py
│   │   ├── train_multiclass_m2_head.py
│   │   └── train_reranker_and_calibration.py
│   ├── windows/
│   │   └── keep_services_alive.ps1
│   ├── create_admin.py
│   ├── init_db.py
│   ├── normalize_report_categories.py
│   ├── reindex_reports.py
│   ├── rematch_open_reports.py
│   ├── remove_mock_data.py
│   ├── run_inference.py
│   └── seed_mock_data.py
├── src/
│   ├── api/
│   │   ├── routers/
│   │   ├── services/
│   │   ├── auth.py
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── main.py
│   │   ├── models.py
│   │   └── schemas.py
│   ├── app/
│   │   └── main.py
│   ├── data/
│   │   ├── adapters/
│   │   ├── __init__.py
│   │   ├── schema.py
│   │   └── triplet_dataset.py
│   ├── embeddings/
│   │   ├── __init__.py
│   │   ├── baseline_model.py
│   │   └── dinov2_model.py
│   ├── evaluation/
│   │   ├── campus/
│   │   ├── phase2/
│   │   ├── __init__.py
│   │   └── metrics.py
│   ├── inference/
│   │   ├── __init__.py
│   │   ├── crop.py
│   │   ├── open_set.py
│   │   └── versioning.py
│   ├── losses/
│   │   └── supcon.py
│   ├── models/
│   │   ├── m2_classifier.py
│   │   ├── m4_projection.py
│   │   └── siamese_network.py
│   ├── retrieval/
│   │   ├── __init__.py
│   │   ├── faiss_index.py
│   │   └── gallery_store.py
│   ├── __init__.py
│   └── categories.py
├── tests/
│   ├── api/
│   │   ├── conftest.py
│   │   ├── test_admin.py
│   │   ├── test_api.py
│   │   ├── test_description_match.py
│   │   ├── test_integration.py
│   │   ├── test_match_sharing.py
│   │   ├── test_phase1_backend.py
│   │   ├── test_pipeline_repair.py
│   │   └── test_report_delete_purge.py
│   ├── assets/
│   │   └── … (1 entries: generated data / assets)
│   ├── evaluation/
│   │   ├── __init__.py
│   │   ├── campus_fixtures.py
│   │   ├── test_campus_dataset.py
│   │   ├── test_campus_stats_sweep.py
│   │   ├── test_co3d_view_selection.py
│   │   ├── test_phase2_eval.py
│   │   └── test_phase2c.py
│   ├── ml/
│   │   ├── __init__.py
│   │   ├── fakes.py
│   │   ├── test_campus_eval.py
│   │   ├── test_categories.py
│   │   ├── test_crop.py
│   │   ├── test_gallery_store.py
│   │   ├── test_inference_crop_regression.py
│   │   ├── test_ml_service_api.py
│   │   └── test_real_models_regression.py
│   └── test_adapters.py
├── .env.example
├── alembic.ini
├── context.md
├── experiments.md
├── README.md
├── requirements.txt
└── start_local.sh
```

Roles of the main folders:
| Folder | Contents |
|---|---|
| `src/api/` | Backend API (FastAPI, port 8000): routers, ORM models, schemas, auth, services |
| `src/app/` | ML inference HTTP service (FastAPI, port 8001) |
| `scripts/run_inference.py` | ML pipeline classes `LiveModels` and `FinalInferencePipeline` (loaded by `src/app/main.py`) |
| `src/inference/` | open-set gate, crop policy, model versioning |
| `src/retrieval/` | persistent FAISS gallery (`gallery_store.py`) |
| `src/models/`, `src/embeddings/`, `src/losses/` | model definitions used in training (M2, M4 projection head, DINOv2 wrapper, SupCon loss) |
| `src/evaluation/`, `scripts/evaluation/` | evaluation and calibration tooling |
| `scripts/training/`, `scripts/datasets/` | training and dataset-ingestion scripts (research, not run by the app) |
| `configs/` | runtime thresholds: `open_set_gate.json`, `matching_thresholds.json`, `instance_score.json` |
| `frontend/` | Next.js web client (port 3000) |
| `tests/` | pytest suites: `api/`, `ml/`, `evaluation/` |
| `docs/` | requirements (PRD, SRD), plans, design spec, privacy, thresholds, campus-validation protocol |
| `reports/` | generated evaluation / calibration / benchmark reports |

---

## 4. Architecture

### 4.1 Components
```text
 Browser
   │  HTTPS/HTTP, JSON; Authorization: Bearer <Firebase ID token>
   ▼
 Frontend: Next.js 14 (frontend/, :3000)
   │  fetch() to http://127.0.0.1:8000/api/v1  (frontend/src/services/api.ts)
   │  Firebase JS SDK  ───────────────► Firebase Authentication (Google)
   ▼
 Backend API: FastAPI (src/api/, :8000)
   │  SQLAlchemy ─────────────────────► SQLite app.db  (or PostgreSQL)
   │  google.auth / firebase-admin ───► Google public certs (ID-token verification)
   │  requests, multipart/form-data
   ▼
 ML inference service: FastAPI (src/app/main.py + scripts/run_inference.py, :8001, bound to 127.0.0.1)
   │  SigLIP2, DINOv2 + M4-C, (Grounding DINO, optional)
   └──────────────────────────────────► Gallery store data/gallery/ (FAISS + .npy + images/)
```

### 4.2 How the parts communicate
| From → To | Protocol / format | Details |
|---|---|---|
| Browser → Frontend | HTTP | Next.js pages, client components (`'use client'`) |
| Frontend → Firebase | Firebase JS SDK | sign-in; returns an ID token (`frontend/src/lib/firebase/authService.ts`, `AuthContext.tsx`) |
| Frontend → Backend | REST/JSON over HTTP, base `http://127.0.0.1:8000/api/v1` (hard-coded) | token sent as `Authorization: Bearer …`; images sent as base64 `data:image/...` URLs inside JSON |
| Backend → DB | SQLAlchemy ORM | session per request (`get_db`) |
| Backend → ML | HTTP `multipart/form-data` via `requests` (`RealRetrievalService`, timeout 60 s) | `/api/add`, `/api/search`, `/api/items`, `DELETE /api/items/{id}`, `/api/health` |
| ML → Gallery | in-process | numpy/FAISS, manifest committed atomically with `os.replace` |
| Backend → Google | HTTPS | fetch Firebase signing certs (cached by `Cache-Control` max-age, 5 s timeout) |

### 4.3 Data ownership
- **The database is the source of truth.** The ML gallery is a derived index keyed by `item_instance_id`, image SHA-256 and eligibility (open lost/found reports). It can be rebuilt at any time (`scripts/reindex_reports.py`, `POST /api/v1/admin/reindex`, and a background sync at backend startup).
- Report photos are stored in the DB as base64 data URLs (`reports.image_reference`). The ML service keeps a content-addressed copy (`data/gallery/images/<sha256>.<ext>`) that is **not** served over HTTP.

---

## 5. Modules / features

| # | Module / feature | What it does | Implementing files |
|---|---|---|---|
| 1 | Authentication | Firebase sign-in (Google, email/password, phone OTP); backend verifies the ID token and auto-creates a `users` row | `frontend/src/lib/firebase/{config.ts,authService.ts,AuthContext.tsx}`, `frontend/src/app/login/page.tsx`, `frontend/src/components/ui/modern-animated-sign-in.tsx`, `src/api/auth.py` |
| 2 | Report filing (lost/found) | Form with category, description, location/date, photo; HEIC converted to JPEG; category normalised; new `ItemInstance` per report; triggers indexing + auto-match | `frontend/src/components/report/ReportFlow.tsx`, `frontend/src/app/report/{lost,found}/page.tsx`, `frontend/src/components/upload/PhotoDrop.tsx`, `src/api/routers/reports.py` (`create_report`, `index_and_auto_match`), `src/api/services/retrieval_service.py` (`to_browser_image`), `src/categories.py` |
| 3 | Edit / delete own report | Owner-only update (re-indexes the photo with `replace=True`) and hard delete with purge of matches, claims, embeddings and unused item instance | `src/api/routers/reports.py` (`update_report`, `_reindex_after_update`, `delete_report`), `src/api/services/report_cleanup.py`, `frontend/src/app/reports/page.tsx` |
| 4 | Search (image / text / image+text) | Ranks open reports of the opposite type; returns score, decision, evidence | `frontend/src/app/search/page.tsx`, `frontend/src/components/home/QuickSearch.tsx`, `src/api/routers/retrieval.py`, `src/app/main.py` (`/api/search`), `scripts/run_inference.py` |
| 5 | Direction / eligibility rules | lost ↔ found only, open only, never own report | `src/api/services/matching.py` |
| 6 | Open-set gate | Rejects photos of unsupported objects before retrieval | `src/inference/open_set.py`, `configs/open_set_gate.json` |
| 7 | Image embedding & gallery | SigLIP2 + M4-C embeddings, FAISS search, duplicate-photo detection, versioned persistence and quarantine | `scripts/run_inference.py` (`LiveModels`, `add_image_bytes`), `src/retrieval/gallery_store.py`, `src/retrieval/faiss_index.py` |
| 8 | Instance scoring | Rotation-robust SigLIP2 image probability (ML) fused with description-vs-description evidence (backend) | `scripts/run_inference.py` (`siglip_image_prob`, `infer_pil`), `src/api/services/description_match.py`, `configs/instance_score.json` |
| 9 | Automatic matching | Creates `CandidateMatch` rows when the policy allows | `src/api/routers/reports.py` (`index_and_auto_match`), `src/api/services/matching.py` (`should_auto_match`, `AutoMatchPolicy`), `configs/matching_thresholds.json`, `scripts/rematch_open_reports.py` |
| 10 | My reports & matches | Lists the user's reports with pending match counts; per-report match list | `src/api/routers/users.py`, `src/api/routers/reports.py` (`get_report_matches`), `frontend/src/app/reports/page.tsx`, `frontend/src/app/matches/page.tsx` |
| 11 | Item detail & compare | Shows a found item; side-by-side compare with the viewer's matched lost report; claim submission | `frontend/src/app/item/[id]/page.tsx`, `frontend/src/app/item/[id]/compare/page.tsx`, `frontend/src/components/FinderContact.tsx` |
| 12 | Claims | Submit a claim with proof on an open found report; list own claims | `src/api/routers/claims.py` |
| 13 | Staff dashboard | Overview counters, claim review, candidate review, reports, items, reindex | `frontend/src/app/staff/page.tsx`, `frontend/src/app/staff/login/page.tsx`, `src/api/routers/admin.py` |
| 14 | Found-photo privacy | Server-side blurred derivative unless viewer is finder, staff, matched lost owner or approved claimant; finder email shared with the same group | `src/api/services/privacy.py`, `docs/PRIVACY.md` |
| 15 | Index synchronisation | Startup background sync and manual re-index; removes stale/closed entries, re-adds missing ones, reports unindexable reports | `src/api/services/index_sync.py`, `scripts/reindex_reports.py`, `src/api/main.py` (`sync_ml_gallery_on_startup`) |
| 16 | Browse & campus map | Public list of reports; map page of report locations | `frontend/src/app/browse/page.tsx`, `frontend/src/app/map/page.tsx` |
| 17 | Marketing / landing UI | Animated homepage sections (three.js, GSAP) | `frontend/src/app/page.tsx`, `frontend/src/components/{hero,story,journey,portal,exchange,home}/…`, `frontend/src/lib/webgl.ts` |
| 18 | Operations | Local start script; Windows watchdog that restarts services; admin creation; DB init; mock-data removal | `start_local.sh`, `scripts/windows/keep_services_alive.ps1`, `scripts/create_admin.py`, `scripts/init_db.py`, `scripts/remove_mock_data.py` |
| 19 | Research / evaluation | Dataset ingestion, model training (M2, M4 variants, reranker), calibration of gate and thresholds, campus-validation tooling | `scripts/datasets/`, `scripts/training/`, `scripts/evaluation/`, `src/evaluation/` |

Placeholder pages (render static text only, no data): `frontend/src/app/notifications/page.tsx`, `frontend/src/app/profile/page.tsx`, `frontend/src/app/reports/[id]/page.tsx`.

---

## 6. API endpoints

All backend routes are under `http://127.0.0.1:8000`. Error bodies are JSON: `{"detail": {"code": "...", "message": "..."}}` (some older routes return `{"detail": "text"}`). Unhandled exceptions return `500 INTERNAL_ERROR` with no stack trace.

Auth column: **none** = public; **optional** = works anonymously, response depends on viewer; **user** = valid Firebase token; **admin** = token + `is_admin == "true"`.

### 6.1 Backend API (`src/api`)
| Method | Route | Auth | Purpose | Request | Response |
|---|---|---|---|---|---|
| GET | `/` | none | welcome message | — | `{"message": "Welcome to … API"}` |
| GET | `/health` | none | DB liveness (`SELECT 1`) | — | `{"status":"healthy","database":"connected"}` or 503 |
| GET | `/api/v1/retrieval/health` | none | ML service status via backend | — | `{status, model_version, service, gallery_entries}` (`status:"unavailable"` + `error` if ML is down) |
| POST | `/api/v1/retrieval/search` | optional | search open reports of the opposite type | `RetrievalQuery` JSON: `{image?: data-URL, text?: str, top_k: 1–50 (default 10), query_type: "lost"\|"found" (default "lost"), exclude_report_id?: str}` | `RetrievalResult`: `{model_version, status: OK\|UNSUPPORTED_ITEM\|NO_ELIGIBLE_ITEMS, message?, mode: image\|image_text\|text_only, perception?, results: [RetrievalResultItem]}`. Errors: 400 `EMPTY_QUERY`/`INVALID_IMAGE`, 503 `ML_UNAVAILABLE` |
| POST | `/api/v1/reports` | user | create report, index photo, auto-match | `ReportCreate`: `{report_type: "lost"\|"found", item_category?, description?, image_reference?: data-URL, attributes?: object, location?}` | 201 `ReportOut`. 400 `INVALID_REPORT_TYPE` |
| GET | `/api/v1/reports?report_type=&status=` | optional | list reports (privacy applied per viewer) | query filters | `[ReportOut]` |
| GET | `/api/v1/reports/{report_id}` | optional | one report | — | `ReportOut`; 404 `REPORT_NOT_FOUND` |
| PUT | `/api/v1/reports/{report_id}` | user (owner) | update report, re-index photo | `ReportCreate` | `ReportOut`; 403 if not owner |
| DELETE | `/api/v1/reports/{report_id}` | user (owner) | hard delete + purge + remove from gallery | — | 204; 403 if not owner |
| GET | `/api/v1/reports/{report_id}/matches` | user (owner) | pending candidate matches for own report | — | `[{match_id, similarity_score, report:{report_id, item_category, description, location, image_reference, created_at, finder_email?}}]` |
| GET | `/api/v1/users/me` | user | current profile | — | `{id, firebase_uid, email, display_name, created_at}` |
| GET | `/api/v1/users/me/reports` | user | own reports with pending match counts | — | `[ReportOut]` (`match_count` filled) |
| POST | `/api/v1/claims` | user | claim a found report | `{report_id, proof_text}` | 201 `{claim_id, report_id, status, proof_text}`. Errors: 404 `REPORT_NOT_FOUND`, 400 `NOT_A_FOUND_REPORT` / `OWN_REPORT` / `PROOF_REQUIRED`, 409 `REPORT_NOT_OPEN` / `DUPLICATE_CLAIM` |
| GET | `/api/v1/claims` | user | own claims | — | `[ClaimOut]` |
| GET | `/api/v1/admin/overview` | admin | dashboard counters | — | `{pending_claims, pending_matches, uncertain_matches (score < 0.8), recently_found, returned_items, open_lost_reports}` |
| GET | `/api/v1/admin/claims?status=` | admin | claims with report summary | — | `[{claim_id, report_id, claimer_user_id, status, proof_text, created_at, report:{…}}]` |
| PATCH | `/api/v1/admin/claims/{claim_id}` | admin | approve / deny claim | `{status: "approved"\|"denied"}` | `{claim_id, status, report_status}`; 409 `INVALID_STATUS_TRANSITION` / `REPORT_NOT_OPEN` |
| GET | `/api/v1/admin/candidates?status=&uncertain=` | admin | candidate matches (both reports still exist) | — | `[{match_id, lost_report_id, found_report_id, similarity_score, status, created_at, lost_report:{…}, found_report:{…}}]` |
| PATCH | `/api/v1/admin/candidates/{match_id}` | admin | accept / reject a match | `{status: "accepted"\|"rejected"}` | `{match_id, status}`; 409 on invalid transition |
| GET | `/api/v1/admin/reports?report_type=&status=` | admin | all reports | — | list of report rows |
| GET | `/api/v1/admin/items?resolved=` | admin | item instances | — | list of item-instance rows |
| POST | `/api/v1/admin/reindex` | admin | sync DB → ML gallery | — | per-report outcomes; 503 `ML_UNAVAILABLE` |

`ReportOut` fields: `report_id, report_type, item_category, description, image_reference, attributes, location, item_instance_id, status, created_at, match_count, image_blurred, finder_email?, finder_name?, viewer_lost_report_id?`.

`RetrievalResultItem` fields: `item_instance_id, similarity_score (final fused score), rank, decision (candidate|review|reject), visual_score, text_score, image_score (ML image probability before fusion), description_score (0–1), match_evidence (shared terms), report_id, report_type, item_category, location, image_reference (blurred for public), image_blurred, finder_email?, finder_name?, status`.

### 6.2 ML inference service (`src/app/main.py`, internal, 127.0.0.1:8001)
| Method | Route | Purpose | Request (multipart form) | Response |
|---|---|---|---|---|
| POST | `/api/search` | image, text or image+text search | `file?` (image ≤ 15 MB, `ML_MAX_UPLOAD_BYTES`), `text?`, `top_k` (1–50, default 5), `allowed_ids?` (JSON list) | `{model_version, status, mode, timings?, query_img, query_sha256, query_identical_to_items, perception, crop, results:[{item_instance_id, similarity_score, rank, visual_score, text_score, decision}]}`; 400 `EMPTY_QUERY` / `INVALID_IMAGE` / `INVALID_ALLOWED_IDS` |
| POST | `/api/add` | embed and store a gallery image | `item_id`, `category?`, `file`, `replace` (bool) | `{status:"success", message, status (added\|already_indexed), item_id, sha256, category, duplicate_of, crop, model_version}` |
| GET | `/api/items` | indexed items (used by sync) | — | `{model_version, item_ids, items:[{item_id, category, sha256:[…]}]}` |
| DELETE | `/api/items/{item_id}` | remove an item | — | `{status, message, remaining_entries}`; 404 `ITEM_NOT_INDEXED` |
| GET | `/api/health` | status, checkpoints, config | — | `{status: ready\|degraded, model_version, checkpoints, classifier_labels_raw, detector_prompt, crop_policy, detector_mode, open_set_gate, gallery}` |
| GET | `/data/uploads/queries/<file>` | static: query uploads only (gallery images are deliberately not served) | — | image file |

---

## 7. Database schema (`src/api/models.py`, SQLAlchemy declarative)

IDs are strings generated in Python as prefix + 8 hex chars of a UUID4.

### `users`
| Column | Type | Constraints / default |
|---|---|---|
| id | String | PK, default `usr_xxxxxxxx` |
| firebase_uid | String | unique, indexed, NOT NULL |
| email | String | nullable |
| display_name | String | nullable |
| is_admin | String | default `"false"` (`"true"` for staff) |
| created_at | DateTime(tz) | server default `now()` |
| updated_at | DateTime(tz) | on update `now()` |

### `item_instances`
| Column | Type | Constraints / default |
|---|---|---|
| item_instance_id | String | PK, default `item_xxxxxxxx` |
| created_at | DateTime(tz) | server default `now()` |
| resolved_at | DateTime(tz) | nullable; set when a claim is approved |

### `reports`
| Column | Type | Constraints / default |
|---|---|---|
| report_id | String | PK, default `rep_xxxxxxxx` |
| report_type | String | indexed; `lost` \| `found` |
| item_instance_id | String | FK → `item_instances.item_instance_id`, indexed, nullable |
| item_category | String | indexed, nullable; canonical category or NULL |
| description | Text | nullable |
| image_reference | String | nullable; base64 data URL (or legacy path) |
| attributes | Text | nullable; JSON string (keeps the user's original item name as `item_name`) |
| location | String | nullable (free text incl. date/time) |
| created_at | DateTime(tz) | server default `now()` |
| user_id | String | FK → `users.id`, indexed, nullable |
| status | String | default `open`; `open` \| `resolved` \| `closed` |

### `candidate_matches`
| Column | Type | Constraints / default |
|---|---|---|
| match_id | String | PK, default `match_xxxxxxxx` |
| lost_report_id | String | FK → `reports.report_id` ON DELETE SET NULL, indexed |
| found_report_id | String | FK → `reports.report_id` ON DELETE SET NULL, indexed |
| similarity_score | Float | NOT NULL (fused instance score at creation time) |
| status | String | default `pending`; `pending` \| `accepted` \| `rejected` |
| created_at | DateTime(tz) | server default `now()` |

### `claims`
| Column | Type | Constraints / default |
|---|---|---|
| claim_id | String | PK, default `claim_xxxxxxxx` |
| report_id | String | FK → `reports.report_id`, indexed, NOT NULL |
| claimer_user_id | String | FK → `users.id`, indexed, NOT NULL |
| status | String | default `pending`; `pending` \| `approved` \| `denied` |
| proof_text | Text | nullable at DB level; API requires non-empty |
| created_at | DateTime(tz) | server default `now()` |

### `report_embeddings`
| Column | Type | Constraints / default |
|---|---|---|
| embedding_id | String | PK, default `emb_xxxxxxxx` |
| report_id | String | FK → `reports.report_id`, indexed, NOT NULL |
| model_version | String | NOT NULL |
| created_at | DateTime(tz) | server default `now()` |

Note: this table records *that* a report was indexed with a given model version. The vectors themselves live in the ML gallery; the model comment says a `vector_data` column "will be added via pgvector".

Also present: `alembic_version` (Alembic bookkeeping).

### Gallery store (file-based, `data/gallery/`)
`manifest.json` (format 1, model_version, visual_dim 256, siglip_dim 768, generation, count, entries[{item_id, category, sha256, image_path, added_at, crop, duplicate_of}]), `visual.<gen>.npy` (N×256 float32), `siglip.<gen>.npy` (N×768 float32), `images/<sha256>.<ext>`.

---

## 8. Core algorithms

### 8.1 Image search request (end to end)
1. **Eligible set (backend, `matching.eligible_targets`)**: query type `lost` → all reports with `report_type="found"`, `status="open"`, an `item_instance_id`, excluding the query's own report (and vice versa for `found`). If empty, return `NO_ELIGIBLE_ITEMS` without calling ML.
2. **Call ML** `POST /api/search` with the image bytes, the description text and `allowed_ids` = eligible item ids.
3. **Decode (ML)**: verify the image with Pillow, reject > 40 megapixels, apply EXIF orientation, convert to RGB (HEIC supported by pillow-heif).
4. **Embed once**: SigLIP2 image embedding of the full photo (L2-normalised, 768-d).
5. **Open-set gate** (8.2). `UNSUPPORTED_ITEM` → stop, no results.
6. **Crop policy**: production default `full_image` (detector skipped). `confidence_aware` / `detector_crop` would run Grounding DINO and crop to the best valid box.
7. **Rotation views**: embed the photo rotated 90°, 180°, 270° as well (4 query vectors).
8. **Retrieve**: for each query vector, top `2×top_k` by inner product restricted to `allowed_ids` *before* ranking (so ineligible items cannot crowd out eligible ones); union of results.
9. **Score each candidate**: `s = max over the 4 rotations of cos(query_rot, gallery_siglip)`; image probability `p_img = 1 / (1 + e^(−25·(s − 0.86)))`. Decision: `candidate` if `p_img ≥ 0.65`, `reject` if `< 0.15`, else `review`; gate `UNCERTAIN` turns any `candidate` into `review`.
10. **Aggregate**: sort by score, keep one row per item (extra views counted as `supporting_views`), return top_k.
11. **Backend re-check and fusion** (`run_search`): drop any row that is no longer eligible in the DB; compare query description with the target report's description (8.4); fuse; recompute decision; apply privacy (blurred photo / finder contact); re-sort and re-rank.

### 8.2 Open-set gate (`src/inference/open_set.py`)
1. 7 supported categories × 2 prompts and 15 unsupported labels (backpack, water bottle, umbrella, mug, shoe, sunglasses, clothing, watch, bag, ID card, pen, charger, calculator, tablet, empty scene) with 1–2 prompts each are embedded by the SigLIP2 text encoder at startup.
2. Cosine between the image embedding and every prompt; averaged per label.
3. Probabilities `softmax(cos / T)` with calibrated `T = 0.00940` (`configs/open_set_gate.json`).
4. `UNSUPPORTED_ITEM` if the summed probability of unsupported labels ≥ 0.80 **and** the overall top label is unsupported.
5. else `SUPPORTED` if top-1 supported probability ≥ 0.30 and top-1 − top-2 ≥ 0.05.
6. else `UNCERTAIN` (searchable, never auto-matched).
Calibrated test metrics stored in the config: supported→correct SUPPORTED 0.885; unsupported accepted as SUPPORTED 0.014; held-out unsupported accepted 0.036; precision of SUPPORTED 0.931.

### 8.3 Text-only search (`FinalInferencePipeline.search_text`)
SigLIP2 text embedding vs. stored SigLIP2 *image* embeddings of eligible items; score `1 / (1 + e^(−15·(cos − 0.20)))`; every result's decision is `review`; text-only queries never auto-match.

### 8.4 Description evidence and fusion (`src/api/services/description_match.py`)
1. Tokenise (lowercase alphanumerics), light stemming (`stickers→sticker`).
2. Classify tokens and weight them: brand (with aliases, e.g. `victus→hp`, `macbook→apple`) = 3.0; identifying mark (sticker, logo, scratch, dent, case, charger, engraving, …) = 2.0; counted mark ("3 stickers") = 2.0; colour = 1.5; other content word = 1.0; stop-words and generic words ignored.
3. `score = Σ weight(shared terms) / max(min(total_weight_A, total_weight_B), 4.0)` (overlap against the shorter description, with a floor of two marks' worth so a single shared word is weak evidence).
4. Conflicts: both name brands and none overlap → brand conflict; both name colours and none overlap → colour conflict.
5. Fusion in log-odds: `z = logit(p_img) + 4.0·(score − 0.25) − 3.0·[brand conflict] − 1.0·[colour conflict]`; final = `sigmoid(z)`. If either description is missing, the image probability is used unchanged.
6. Decision thresholds as in 8.1 (0.65 / 0.15), with the gate rule.

### 8.5 Automatic matching on report creation (`index_and_auto_match`, `should_auto_match`)
1. Create `ItemInstance` and `Report`; commit.
2. If the report has a data-URL photo: `POST /api/add` to the ML service; record a `report_embeddings` row for the model version.
3. Run the search of 8.1 with the report's photo and description, opposite direction, excluding itself.
4. For each result create a `pending` `CandidateMatch` only if: query mode is not `text_only`; gate decision is `SUPPORTED` (or absent); decision is `candidate`; score ≥ `auto_match_min_score` (0.70 in `configs/matching_thresholds.json`, overridable by env `AUTO_MATCH_MIN_SCORE`); and the same lost/found pair does not already exist.
5. ML failures are logged and never fail report creation; the sync repairs the index later.

### 8.6 Claim workflow (`claims.py`, `admin.py`)
1. User submits `{report_id, proof_text}`: the report must exist, be `found`, be `open`, not be the user's own; proof non-empty; no existing pending/approved claim by the same user.
2. Staff `PATCH` allows only `pending → approved | denied` (`CLAIM_TRANSITIONS`); anything else → 409 with the allowed list.
3. On approval: report → `resolved`; item instance `resolved_at = now (UTC)`; other pending claims on that report → `denied`; pending matches to that report → `rejected`; commit; item removed from the ML gallery.
4. Candidate matches allow only `pending → accepted | rejected`; accepting a match does **not** establish ownership.

### 8.7 Authentication flow (`src/api/auth.py`)
1. Frontend signs in with Firebase and sends `Authorization: Bearer <ID token>`.
2. `verify_token`:
   - `ENVIRONMENT == "test"` and token starts with `TEST_TOKEN_` → test identity.
   - `GOOGLE_APPLICATION_CREDENTIALS` set → `firebase_admin.auth.verify_id_token`.
   - otherwise, in non-development environments → verify signature against Google's cached public certs, audience = project id, issuer = `https://securetoken.google.com/<project>`, expiry (10 s clock skew), non-empty subject.
   - `ENVIRONMENT == "development"` → decode **without** signature verification (local only).
   - any failure → 401 `Invalid authentication credentials`.
3. `get_current_user`: uid from `uid`/`user_id`/`sub`; find or auto-create the `users` row.
4. `get_admin_user`: 403 unless `is_admin == "true"`.
5. `get_optional_user`: returns `None` instead of failing (public endpoints whose output depends on the viewer).

### 8.8 Found-photo privacy (`src/api/services/privacy.py`)
`can_view_original` is true for lost reports; for found reports only for the finder, staff, the owner of a lost report with a `pending`/`accepted` match to it, or a user with an approved claim. Everyone else receives a derivative: EXIF-transposed, downscaled to 320 px longest side, Gaussian blur radius `max(8, 0.06 × longest side)`, JPEG quality 70, prefixed `BLURRED_`; results cached (LRU, 512 entries). If the image cannot be decoded, no image is returned (never the original). The finder's email/name is shared with the same group except the finder themself.

### 8.9 Gallery persistence and index sync
- **Add**: SHA-256 of the bytes; if the same item already has that hash → `already_indexed` (no work); store bytes content-addressed; embed (M4-C 256-d + SigLIP2 768-d); append; write new `.npy` generation and then the manifest atomically (`os.replace`). Identical photos under other items are reported as `duplicate_of`.
- **Load**: manifest model version and dimensions must match the running pipeline; a corrupt or incompatible store is moved aside (`<dir>.incompatible-<timestamp>`) and the service starts empty.
- **Sync** (`sync_reports_to_index`): every open lost/found report with a resolvable image must be in the gallery; closed/resolved/deleted ones are removed; changed photos replaced; unresolvable images listed with a reason (`no_image_reference`, `invalid_data_url`, `remote_url_not_fetched`, `image_file_not_found`). File paths are resolved only inside allowed roots (path-traversal guard).

### 8.10 Measured results recorded in the repository (`experiments.md`, `configs/*.json`)
| Dataset | Metric | Value |
|---|---|---|
| Objectron held-out (50 photos / 24 objects) | SigLIP2 full-image Recall@1 / R@5 / MRR | 0.94 / 1.00 / 0.97 (in-domain, small sample) |
| CO3D held-out (59 objects) | SigLIP2 R@1 / R@5 / MRR | 0.75 / 0.86 / 0.81 |
| CO3D | M4-C R@1 | 0.61 |
| CO3D test (156 queries), old reranker at 0.90 | precision / recall / open-set false-match rate | 0.91 / 0.13 / 0.006 |
| Wikimedia Commons (gate) | AUROC supported vs unsupported (MSP / energy / max-cos) | 0.996 / 0.998 / 0.998 |
| Latency (CPU, gallery 40) | warm query median, before → after skipping detector | 2.52 s → 0.13 s (before rotation views were added) |
| App photos 2026-11-23 (7 photos, same HP laptop in 3 sessions + 2 MacBooks + 1 backpack) | true pairs old → new score | 0.33→0.88, 0.16→0.74, 0.33→0.79; MacBook lookalike 0.58→0.11 |
The repository states these are not campus/real-world accuracy figures; campus data is "NOT COLLECTED".

---

## 9. Key code snippets

### 9.1 Direction rules and auto-match policy (`src/api/services/matching.py`, lines 60–111)
```python
def eligible_targets(db: Session, query_type: str, exclude_report_id: Optional[str] = None,
                     exclude_item_ids: Iterable[str] = ()) -> dict[str, models.Report]:
    """item_instance_id -> Report for every report a query of ``query_type`` may match."""
    q = db.query(models.Report).filter(
        models.Report.report_type == target_type_for(query_type),
        models.Report.status == OPEN,
        models.Report.item_instance_id.isnot(None),
    )
    if exclude_report_id:
        q = q.filter(models.Report.report_id != exclude_report_id)
    skip = set(exclude_item_ids)
    return {r.item_instance_id: r for r in q.all() if r.item_instance_id not in skip}

...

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
```

### 9.2 Rotation-robust retrieval and image scoring (`scripts/run_inference.py`, `infer_pil`, from line 379)
```python
        use_rotation = self.score_cfg.get("scorer") == "siglip_rotation"
        # The same object is often photographed turned round (a laptop lid upside down, a
        # wallet sideways). SigLIP2 is not rotation invariant, so the query is also embedded
        # rotated and each gallery item keeps its best rotation.
        query_sigs = [siglip_emb]
        if use_rotation:
            t0 = _t.perf_counter()
            for angle in self.score_cfg.get("image", {}).get("rotations", [0, 90, 180, 270]):
                if angle % 360:
                    query_sigs.append(self.models.embed_siglip_image(crop_img.rotate(angle, expand=True)))
            timings["rotation_s"] = round(_t.perf_counter() - t0, 4)

        # Primary retrieval: SigLIP2 baseline by default, or M4-C visual
        t0 = _t.perf_counter()
        if self.retrieval_mode == "siglip" or use_rotation:
            indices = []
            for q in query_sigs:
                _, idx = self.store.search_siglip(q, top_k * 2, allowed_ids=allowed_ids)
                indices.extend(i for i in idx if i >= 0 and i not in indices)
        else:
            _, indices = self.store.search(visual_emb, top_k * 2, allowed_ids=allowed_ids)
        ...
        for idx in indices:
            g = self.store.entries[idx]
            s_sim = max(float(np.dot(q, self.store.siglip[idx])) for q in query_sigs)
            ...
            if use_rotation:
                prob = siglip_image_prob(s_sim, self.score_cfg)
                if prob >= candidate_min:
                    decision = "candidate"
                elif prob < reject_below:
                    decision = "reject"
```

### 9.3 Image probability mapping (`scripts/run_inference.py`)
```python
def load_instance_score_config() -> dict:
    """Image scorer settings (configs/instance_score.json). Missing file -> old reranker."""
    path = Path(__file__).resolve().parents[1] / "configs" / "instance_score.json"
    try:
        cfg = json.loads(path.read_text())
    except Exception:
        return {"scorer": "reranker"}
    cfg["scorer"] = os.environ.get("ML_SCORER", cfg.get("scorer", "siglip_rotation"))
    return cfg


def siglip_image_prob(s_sim: float, cfg: dict) -> float:
    """Map a SigLIP2 image cosine to P(same item) with the provisional logistic in the config."""
    img = cfg.get("image", {})
    z = float(img.get("slope", 25.0)) * (float(s_sim) - float(img.get("center", 0.86)))
    return float(1.0 / (1.0 + np.exp(-z)))
```

### 9.4 Description comparison and fusion (`src/api/services/description_match.py`, lines 131–178)
```python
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
    return DescriptionScore(round(min(score, 1.0), 4), readable, brand_conflict, color_conflict)

def fuse(image_prob: float, desc: Optional[DescriptionScore], cfg: Optional[dict] = None) -> float:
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
```

### 9.5 Backend re-check, fusion and re-ranking (`src/api/routers/retrieval.py`, `run_search`)
```python
    perception_decision = (ml_result.perception or {}).get("decision")
    fuse_desc = description_match.fusion_enabled()
    enriched = []
    for item in ml_result.results:
        report = targets.get(item.item_instance_id)
        # Defence in depth: re-check against the live DB row, never trust the ML side alone.
        if not matching.is_eligible_target(report, query.query_type, query.exclude_report_id):
            continue
        # The image models recognise the kind of item; the descriptions identify the item.
        desc = description_match.compare(query.text, report.description) if fuse_desc else None
        score = description_match.fuse(item.similarity_score, desc)
        decision = (description_match.decide(score, item.decision, perception_decision)
                    if desc is not None else item.decision)
        image_ref, blurred = image_for_viewer(report, viewer, db)
        contact = finder_contact(report, viewer, db) or {}
        enriched.append(RetrievalResultItem(
            item_instance_id=item.item_instance_id,
            similarity_score=score,
            image_score=item.similarity_score,
            description_score=desc.score if desc else None,
            match_evidence=desc.shared if desc else None,
            decision=decision,
            ...
        ))

    enriched.sort(key=lambda r: r.similarity_score, reverse=True)
    for i, r in enumerate(enriched):
        r.rank = i + 1
```

### 9.6 Open-set decision (`src/inference/open_set.py`, lines 119–142)
```python
def decide(label_names: Sequence[str], label_cos: np.ndarray, config: GateConfig) -> dict:
    """Pure decision function (unit-tested without any model)."""
    supported_set = set(SUPPORTED_PROMPTS)
    probs = softmax(label_cos, config.temperature)
    sup_idx = [i for i, l in enumerate(label_names) if l in supported_set]
    uns_idx = [i for i, l in enumerate(label_names) if l not in supported_set]
    sup_probs = probs[sup_idx]
    order = np.argsort(-sup_probs)
    top1 = float(sup_probs[order[0]]) if len(order) else 0.0
    top2 = float(sup_probs[order[1]]) if len(order) > 1 else 0.0
    category = label_names[sup_idx[order[0]]] if len(order) else None
    unsupported_mass = float(probs[uns_idx].sum()) if uns_idx else 0.0
    best_uns = label_names[uns_idx[int(np.argmax(probs[uns_idx]))]] if uns_idx else None
    overall_top = label_names[int(np.argmax(probs))]

    if unsupported_mass >= config.unsupported_min_prob and overall_top not in supported_set:
        decision, reason = UNSUPPORTED_ITEM, f"looks like an unsupported item ({best_uns})"
    elif top1 >= config.min_prob and (top1 - top2) >= config.min_margin:
        decision, reason = SUPPORTED, "confident supported category"
    else:
        decision, reason = UNCERTAIN, "low confidence or ambiguous between categories"
```

### 9.7 Restricted vector search (`src/retrieval/gallery_store.py`, lines 276–298)
```python
    def search(self, vec: np.ndarray, k: int, index_type: str = "visual",
               allowed_ids: Optional[Iterable[str]] = None):
        """Top-k inner-product search. With ``allowed_ids`` only those items are ranked.

        Restricting *before* ranking (rather than filtering the global top-k afterwards) means
        an eligible item can never be pushed out of the result list by ineligible ones.
        """
        with self.lock:
            q = np.asarray(vec, dtype=np.float32).reshape(1, -1)
            rows = self.allowed_rows(allowed_ids)
            if rows is not None:
                if rows.size == 0:
                    return [], []
                mat = self.siglip if index_type == "siglip" else self.visual
                sims = mat[rows] @ q[0]
                order = np.argsort(-sims, kind="stable")[: min(k, rows.size)]
                return sims[order].tolist(), rows[order].tolist()
            k = min(k, len(self.entries))
            if k == 0:
                return [], []
            idx = self.siglip_index if index_type == "siglip" else self.index
            sims, out_idx = idx.search(q, k)
            return sims[0].tolist(), out_idx[0].tolist()
```

### 9.8 Auto-match on report creation (`src/api/routers/reports.py`, `index_and_auto_match`, from line 82)
```python
    outcome = {"indexed": False, "matches_created": 0, "status": None}
    service = get_retrieval_service()
    image = db_report.image_reference
    has_image = bool(image and image.startswith("data:image"))
    try:
        if has_image:
            record_indexed(db, db_report, service.index_report(db_report, image))
            db.commit()
            outcome["indexed"] = True
    except Exception:
        log.exception("Indexing report %s failed; the startup/reindex sync will retry", db_report.report_id)

    if not has_image and not db_report.description:
        return outcome
    try:
        result = run_search(RetrievalQuery(image=image if has_image else None, text=db_report.description,
                                           top_k=5, query_type=db_report.report_type,
                                           exclude_report_id=db_report.report_id), service, db)
    except Exception:
        log.exception("Auto-match search for report %s failed", db_report.report_id)
        return outcome
    outcome["status"] = result.status
    policy = AutoMatchPolicy.load()
    perception_decision = (result.perception or {}).get("decision")
    for item in result.results:
        if not should_auto_match(item.similarity_score, item.decision, result.mode or "image",
                                 perception_decision, policy):
            continue
        lost_id, found_id = ((db_report.report_id, item.report_id) if db_report.report_type == "lost"
                             else (item.report_id, db_report.report_id))
        exists = db.query(models.CandidateMatch).filter(
            models.CandidateMatch.lost_report_id == lost_id,
            models.CandidateMatch.found_report_id == found_id).first()
        if not exists:
            db.add(models.CandidateMatch(lost_report_id=lost_id, found_report_id=found_id,
                                         similarity_score=item.similarity_score, status="pending"))
            outcome["matches_created"] += 1
    db.commit()
```

### 9.9 Claim approval (`src/api/routers/admin.py`, `update_claim`, from line 77)
```python
    claim = db.query(models.Claim).filter(models.Claim.claim_id == claim_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail={"code": "CLAIM_NOT_FOUND", "message": "Claim not found"})
    if update.status not in CLAIM_TRANSITIONS.get(claim.status, set()):
        _bad_transition("claim", claim.status, update.status, CLAIM_TRANSITIONS)
    claim.status = update.status
    removed_from_gallery = None
    if update.status == "approved":
        report = claim.report
        if report is None or report.status != "open":
            raise HTTPException(status_code=409, detail={
                "code": "REPORT_NOT_OPEN", "message": "The found report is no longer open."})
        report.status = "resolved"
        if report.item_instance is not None:
            report.item_instance.resolved_at = datetime.now(timezone.utc)
        for other in db.query(models.Claim).filter(models.Claim.report_id == report.report_id,
                                                   models.Claim.claim_id != claim.claim_id,
                                                   models.Claim.status == "pending"):
            other.status = "denied"
        for m in db.query(models.CandidateMatch).filter(models.CandidateMatch.found_report_id == report.report_id,
                                                        models.CandidateMatch.status == "pending"):
            m.status = "rejected"
        removed_from_gallery = report.item_instance_id
    db.commit()
    db.refresh(claim)
    if removed_from_gallery:
        from src.api.routers.retrieval import get_retrieval_service
        get_retrieval_service().remove_report(removed_from_gallery)  # never raises
```

### 9.10 Photo privacy rule and blur (`src/api/services/privacy.py`)
```python
def blur_image_bytes(data: bytes) -> bytes:
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    radius = max(8.0, BLUR_FRACTION * max(img.size))
    img = img.filter(ImageFilter.GaussianBlur(radius))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=70)
    return out.getvalue()

def can_view_original(report: models.Report, viewer: Optional[models.User], db=None) -> bool:
    if report.report_type != "found":
        return True
    if viewer is None:
        return False
    if viewer.is_admin == "true" or (report.user_id and report.user_id == viewer.id):
        return True
    # the owner of a lost report the system matched to this item compares against the real photo
    if viewer_match(report, viewer, db) is not None:
        return True
    return _has_approved_claim(report, viewer, db)

def image_for_viewer(report: models.Report, viewer: Optional[models.User], db=None) -> tuple[Optional[str], bool]:
    """(image_reference to send, is_blurred)."""
    ref = report.image_reference
    if not ref:
        return None, False
    if can_view_original(report, viewer, db):
        return ref, False
    return blurred_reference(ref), True
```

### 9.11 Firebase token verification (`src/api/auth.py`, `_verify_firebase_id_token` and `verify_token`)
```python
def _verify_firebase_id_token(token: str, project_id: str) -> dict:
    """Signature (Google's keys), audience, issuer and expiry checks for a Firebase ID token."""
    claims = google_jwt.decode(token, certs=_firebase_certs(), audience=project_id, clock_skew_in_seconds=10)
    if claims.get("iss") != f"https://securetoken.google.com/{project_id}":
        raise ValueError("wrong token issuer")
    if not claims.get("sub"):
        raise ValueError("token has no subject")
    return claims

def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials
    try:
        if token.startswith("TEST_TOKEN_") and settings.ENVIRONMENT == "test":
            return {"uid": token.replace("TEST_TOKEN_", "TEST_UID_"), "email": "test@example.com"}
        if os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
            decoded_token = firebase_auth.verify_id_token(token)
            return decoded_token
        else:
            project_id = os.getenv("FIREBASE_PROJECT_ID", "liveproject-12091")
            if settings.ENVIRONMENT not in ["development", "test"]:
                return _verify_firebase_id_token(token, project_id)
            decoded_token = jwt.decode(token, options={"verify_signature": False})
            ...
            return decoded_token
    except Exception as e:
        logger.error(f"Firebase auth error: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
```

### 9.12 M4-C projection head (`src/models/m4_projection.py`)
```python
class M4ProjectionHead(nn.Module):
    """
    MLP Projection Head for M4 instance re-identification.
    Projects frozen backbone embeddings to a compact, normalized metric space.

    Architecture:
    Input (e.g., 384 for DINOv2 ViT-S)
    -> Linear(input_dim, hidden_dim)
    -> GELU
    -> Dropout(p)
    -> Linear(hidden_dim, output_dim)
    -> L2 Normalization
    """
    def __init__(self, input_dim: int = 384, hidden_dim: int = 512, output_dim: int = 256, dropout: float = 0.1):
        super().__init__()
        self.fc1 = nn.Linear(input_dim, hidden_dim)
        self.gelu = nn.GELU()
        self.dropout = nn.Dropout(dropout)
        self.fc2 = nn.Linear(hidden_dim, output_dim)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.fc1(x)
        x = self.gelu(x)
        x = self.dropout(x)
        x = self.fc2(x)
        # L2 Normalization for cosine similarity metric space
        x = F.normalize(x, p=2, dim=1)
        return x
```

---

## 10. Security measures and configuration

### 10.1 Measures implemented
| Measure | Where |
|---|---|
| Firebase ID-token verification (signature, audience, issuer, expiry); Google certs cached with fallback to last good copy | `src/api/auth.py` |
| Role check for staff endpoints (`get_admin_user` → 403) | `src/api/auth.py`, `src/api/routers/admin.py` |
| Ownership checks on update/delete/matches of reports (403) | `src/api/routers/reports.py` |
| Claim validation (found + open + not own + proof + no duplicate) and strict status transitions (409) | `src/api/routers/claims.py`, `src/api/routers/admin.py` |
| Found-photo blur baked into pixels server-side; original only for finder/staff/matched owner/approved claimant | `src/api/services/privacy.py` |
| Finder email shared only with matched owner, approved claimant or staff (prevents harvesting by random searches) | `src/api/services/privacy.py` (`finder_contact`) |
| ML gallery images not exposed over HTTP; only query uploads are served | `src/app/main.py` (static mount), test `test_gallery_images_are_not_served_by_url` |
| Upload size limit (15 MB), pixel limit (40 MP), image verification, server-generated file names (no client path) | `src/app/main.py`, `scripts/run_inference.py` |
| Path-traversal guard when resolving image paths | `src/api/services/index_sync.py` (`resolve_report_image`) |
| Results re-checked against the DB before returning (defence in depth) | `src/api/routers/retrieval.py` |
| Structured error responses without stack traces (both services) | `src/api/main.py`, `src/app/main.py` |
| CORS restricted to an allow-list (`ALLOWED_ORIGINS`) | `src/api/main.py` |
| Both Python services bind to `127.0.0.1` | `start_local.sh` |
| Hard delete purges dependent rows (no orphan matches/claims/embeddings) | `src/api/services/report_cleanup.py` |
| Matches are suggestions only; ownership requires an approved claim | `src/api/services/matching.py`, `admin.py` |

### 10.2 Environment variables (names only)
| Variable | Read in | Purpose |
|---|---|---|
| `DATABASE_URL` | `src/api/config.py` | DB connection (default `sqlite:///./app.db`) |
| `ML_SERVICE_URL` | `src/api/config.py` | ML service base URL (default `http://127.0.0.1:8001`) |
| `ENVIRONMENT` | `src/api/config.py` (`Settings`, default `production`) | `production` / `development` / `test` behaviour in auth |
| `ALLOWED_ORIGINS` | `src/api/main.py` | CORS origins (comma-separated) |
| `GOOGLE_APPLICATION_CREDENTIALS` | `src/api/auth.py` | path to Firebase service-account JSON (optional) |
| `FIREBASE_PROJECT_ID` | `src/api/auth.py` | Firebase project id for token audience/issuer |
| `BACKEND_INDEX_SYNC_ON_STARTUP` | `src/api/main.py` | `1` (default) runs background gallery sync at startup |
| `REPORT_IMAGE_ROOTS` | `src/api/services/index_sync.py` | allowed folders for file-path image references |
| `AUTO_MATCH_MIN_SCORE` | `src/api/services/matching.py` | overrides the auto-match threshold |
| `DESCRIPTION_FUSION` | `src/api/services/description_match.py` | `0` disables description fusion |
| `ML_SCORER` | `scripts/run_inference.py` | `siglip_rotation` (default from config) or `reranker` |
| `ML_CROP_POLICY` | `scripts/run_inference.py` | `full_image` (default) / `confidence_aware` / `detector_crop` |
| `ML_DETECTOR_MODE` | `scripts/run_inference.py` | `auto` (default) / `always` |
| `ML_RETRIEVAL_MODE` | `scripts/run_inference.py` | `siglip` (default) or M4-C visual |
| `ML_CLASSIFY_MODE` | `scripts/run_inference.py` | `siglip` (default) or M2 head |
| `ML_GALLERY_DIR` | `scripts/run_inference.py` | gallery directory (default `data/gallery`) |
| `ML_DATA_DIR` | `src/app/main.py` | data directory (default `data`) |
| `ML_MAX_UPLOAD_BYTES` | `src/app/main.py` | upload limit (default 15 MB) |
| `ML_OPEN_SET_CONFIG` | `src/inference/open_set.py` | path to gate config |
| `SKIP_REAL_MODELS` | tests | run tests with fake models only |
| `NEXT_PUBLIC_FIREBASE_API_KEY`, `NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN`, `NEXT_PUBLIC_FIREBASE_PROJECT_ID`, `NEXT_PUBLIC_FIREBASE_STORAGE_BUCKET`, `NEXT_PUBLIC_FIREBASE_MESSAGING_SENDER_ID`, `NEXT_PUBLIC_FIREBASE_APP_ID`, `NEXT_PUBLIC_FIREBASE_MEASUREMENT_ID` | `frontend/src/lib/firebase/config.ts` | Firebase web-client configuration |

Templates: `.env.example` (root: `DATABASE_URL`, `ML_SERVICE_URL`, `ENVIRONMENT`) and `frontend/.env.example` (the seven `NEXT_PUBLIC_FIREBASE_*` keys).

---

## 11. Testing

### 11.1 Existing automated tests (pytest)
Run on 2026-11-23 with `SKIP_REAL_MODELS=1 python -m pytest -q`: **259 collected → 243 passed, 13 skipped, 3 failed**. The 3 failures are in `tests/evaluation/test_campus_dataset.py` (symlink-based tests that fail on Windows) and were failing before the latest changes.

| File | Test functions | Area |
|---|---:|---|
| `tests/api/test_pipeline_repair.py` | 27 | direction rules, auto-match policy, gate effects, structured errors, index sync, privacy blur, end-to-end claim flow |
| `tests/api/test_phase1_backend.py` | 14 | category normalisation, model version reporting, ML down, indexing, restart survival, path traversal, HEIC |
| `tests/api/test_description_match.py` | 8 | description extraction, overlap, conflicts, fusion, decision |
| `tests/api/test_admin.py` | 4 | admin overview, claims, candidates, unauthorised access |
| `tests/api/test_api.py` | 4 | basic API |
| `tests/api/test_match_sharing.py` | 4 | matched owner sees original photo & finder email; others don't |
| `tests/api/test_integration.py` | 3 | integration |
| `tests/api/test_report_delete_purge.py` | 3 | delete purges dependants; non-owner cannot delete |
| `tests/ml/test_ml_service_api.py` | 11 | upload safety, duplicates, invalid uploads, restart, text-only search, gallery not served |
| `tests/ml/test_inference_crop_regression.py` | 10 | crop policy / detector skipping |
| `tests/ml/test_gallery_store.py` | 9 | persistence, quarantine, dimension checks, concurrency, removal |
| `tests/ml/test_real_models_regression.py` | 8 | real checkpoints on licensed Commons photos (slow, ~40 s) |
| `tests/ml/test_crop.py` | 6 | box validation, clamping, fallback |
| `tests/ml/test_categories.py` | 5 | canonical categories and aliases |
| `tests/ml/test_campus_eval.py` | 5 | campus evaluation bookkeeping |
| `tests/evaluation/*` | 75 | campus dataset validation, statistics, CO3D view selection, phase-2 evaluation |
| `tests/test_adapters.py` | 4 | dataset adapters |

### 11.2 Test-case table (derived from the code; each row matches current behaviour)
| ID | Module | Input | Expected output |
|---|---|---|---|
| TC01 | Reports | `POST /api/v1/reports` with `report_type:"stolen"` | 400, `code: INVALID_REPORT_TYPE` |
| TC02 | Reports | `POST /api/v1/reports` without `Authorization` header | 401/403 (HTTPBearer rejects missing credentials) |
| TC03 | Reports | create report with `item_category:"MacBook"` | stored `item_category:"laptop"`, `attributes.item_name:"MacBook"` |
| TC04 | Reports | `PUT /api/v1/reports/{id}` by a different user | 403 "Not authorized to modify this report" |
| TC05 | Reports | owner `DELETE /api/v1/reports/{id}` that has matches and claims | 204; report, its matches, claims, embeddings removed; item removed from gallery |
| TC06 | Search | `POST /retrieval/search` with neither image nor text | 400 `EMPTY_QUERY` |
| TC07 | Search | lost query while no open found reports exist | 200, `status:"NO_ELIGIBLE_ITEMS"`, `results: []` |
| TC08 | Search | `query_type:"found"` | results contain only open *lost* reports, never the query's own report |
| TC09 | Search | image that is not a decodable image | 400 `INVALID_IMAGE` |
| TC10 | Search | ML service stopped | 503 `ML_UNAVAILABLE` |
| TC11 | Gate | photo of a backpack | `status:"UNSUPPORTED_ITEM"`, no results, no auto-match |
| TC12 | Gate | gate decision `UNCERTAIN`, score 0.95 | decision `review`, no `CandidateMatch` created |
| TC13 | Auto-match | text-only lost report, score above threshold | no `CandidateMatch` (text-only never auto-matches) |
| TC14 | Auto-match | image report, gate SUPPORTED, decision `candidate`, score 0.88 | one `pending` `CandidateMatch` with `similarity_score` 0.88 |
| TC15 | Description | lost "it has a v logo it is of hp brand…" vs found "has a v logo in center and also stickers…" | `description_score` ≈ 0.67, `match_evidence` includes `logo`, `v`; no brand conflict |
| TC16 | Description | "dell laptop" vs "hp laptop" with image prob 0.9 | brand conflict; fused score < 0.5 |
| TC17 | Privacy | anonymous `GET /api/v1/reports/{found_id}` with a photo | `image_blurred: true`, `image_reference` starts with `BLURRED_data:image/jpeg`; no `finder_email` |
| TC18 | Privacy | owner of a lost report with a pending match views the matched found report | original photo, `image_blurred:false`, `finder_email` present, `viewer_lost_report_id` set |
| TC19 | Claims | claim on own found report | 400 `OWN_REPORT` |
| TC20 | Claims | second claim by the same user on the same report | 409 `DUPLICATE_CLAIM` |
| TC21 | Admin | staff approves a pending claim | claim `approved`; report `resolved`; item `resolved_at` set; other pending claims `denied`; pending matches `rejected`; gallery entry removed |
| TC22 | Admin | `PATCH /admin/claims/{id}` from `approved` to `denied` | 409 `INVALID_STATUS_TRANSITION`, `allowed: []` |
| TC23 | Admin | non-admin calls `GET /admin/overview` | 403 "Admin access required" |
| TC24 | ML service | same image added twice for the same item | second call `status:"already_indexed"`, no new vectors |
| TC25 | ML service | `GET /data/gallery/images/<sha>.jpg` | 404 (gallery not served) |

---

## 12. How to run, build and deploy

### 12.1 Prerequisites
Python 3.14 (tested), Node.js (v24 used), internet access on first start (SigLIP2 and Grounding DINO are downloaded from Hugging Face, DINOv2 from torch hub), the trained checkpoints under `models/checkpoints/`, and a Firebase project for authentication.

### 12.2 Local run (all services)
```bash
./start_local.sh          # creates venv, installs requirements and frontend deps if missing, then starts:
                          #   ML service  uvicorn src.app.main:app --host 127.0.0.1 --port 8001
                          #   Backend     uvicorn src.api.main:app --host 127.0.0.1 --port 8000
                          #   Frontend    (cd frontend && npm run dev)   -> next dev -p 3000
```
Manual equivalent:
```bash
pip install -r requirements.txt
cp .env.example .env                     # set DATABASE_URL, ML_SERVICE_URL, ENVIRONMENT
cp frontend/.env.example frontend/.env.local   # Firebase web config
alembic upgrade head                     # or: python scripts/init_db.py (Base.metadata.create_all)
python -m uvicorn src.app.main:app --host 127.0.0.1 --port 8001
python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
cd frontend && npm install && npm run dev
```
Windows: `powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File scripts\windows\keep_services_alive.ps1` health-checks the three services every 15 s and restarts any that are down (stop with `logs\STOP`; disable one with `logs\DISABLE_ml|api|web`).

URLs: frontend `http://localhost:3000`, API docs (Swagger) `http://localhost:8000/docs`, ML health `http://localhost:8001/api/health`.

### 12.3 Administration
| Task | Command |
|---|---|
| make a user staff | `python scripts/create_admin.py <firebase_uid> [email] [display_name]` (creates or updates the user with `is_admin="true"`) |
| check / sync / rebuild the ML gallery | `python scripts/reindex_reports.py --check \| --dry-run \| (sync) \| --rebuild` (backs up `app.db` and the gallery first) |
| re-run auto-matching for open reports | `python scripts/rematch_open_reports.py [--apply]` |
| remove seeded mock accounts | `python scripts/remove_mock_data.py [--apply]` |
| normalise historical categories | `python scripts/normalize_report_categories.py` |

### 12.4 Tests
```bash
SKIP_REAL_MODELS=1 python -m pytest -q                         # fakes only
python -m pytest -q tests/ml/test_real_models_regression.py    # real checkpoints
```

### 12.5 Build / deployment
- Frontend production build: `cd frontend && npm run build && npm start`.
- Backend/ML: run with `uvicorn` as above; no Dockerfile, CI configuration or cloud deployment manifest exists in the repository. Deployment is local (single machine).
- For PostgreSQL set `DATABASE_URL=postgresql://…` (psycopg2-binary is included) and run `alembic upgrade head`.

---

## 13. Known limitations, TODOs and future work

### 13.1 Limitations found in the code and docs
1. **No campus validation data.** `experiments.md`: campus photos "NOT COLLECTED". All accuracy numbers are from Objectron, CO3D or Wikimedia Commons and are not real-deployment figures.
2. **Instance scoring is provisional.** `configs/instance_score.json` constants (centre 0.86, slope 25, description weight 4.0) and the auto-match threshold 0.70 were hand-set on 7 photos on 2026-11-23, not calibrated.
3. **Image models identify the kind of item, not the specific item, across photo sessions.** On the app's photos a different laptop scored close to (once above) the true laptop on image similarity alone; crops, DINOv2 patch matching and SIFT did not separate them. Matching therefore depends on users writing identifying details.
4. **Only 7 categories.** Backpacks, bottles, ID cards, etc. are rejected as `UNSUPPORTED_ITEM`.
5. **Legacy reranker** (`models/reranker_calibration.pkl`) was trained on 254 same-video Objectron crops and on category names instead of real descriptions; it is kept only for rollback (`ML_SCORER=reranker`).
6. **Images stored as base64 data URLs in the `reports` table**, which grows the database quickly; `report_embeddings` has no vector column (pgvector not implemented).
7. **`is_admin` is a string** (`"true"/"false"`) rather than a boolean or role table.
8. **Frontend API base URL is hard-coded** (`http://127.0.0.1:8000/api/v1` in `frontend/src/services/api.ts`, also in `AuthContext.tsx`, `reports/page.tsx`, `brand/primitives.tsx`).
9. **Development mode skips token signature verification** (`ENVIRONMENT=development`).
10. **ML weight downloads disable SSL verification** (`ssl._create_unverified_context` in `src/app/main.py` and `scripts/run_inference.py`); `torch.load` runs with `weights_only=False` (FutureWarning in logs).
11. **No pagination** on `GET /api/v1/reports` (docstring mentions it, code returns all rows); no rate limiting.
12. **Editing a report re-indexes its photo but does not re-run auto-matching** (`_reindex_after_update`).
13. **Placeholder pages**: notifications, profile and report-detail pages show static text; the README lists notifications as a feature.
14. **README says detection + cropping is used**; production default is `full_image` (detector skipped) because crops lowered Recall@1 by 6–12 points on Objectron.
15. **SQLite runs without foreign-key enforcement** (stated in `report_cleanup.py`), so purges are done in application code.
16. **Deprecated APIs in use**: FastAPI `@app.on_event` and Pydantic `orm_mode` (warnings at runtime).
17. **Single-process ML service on CPU**; the rotation views add three extra SigLIP2 passes per image query.
18. **3 tests fail on Windows** (symlink tests in `tests/evaluation/test_campus_dataset.py`).
19. **No deployment artefacts** (Docker, CI) in the repository.

### 13.2 TODO markers
No `TODO`/`FIXME` comments were found in `src/`, `scripts/run_inference.py` or `frontend/src`. Deferred work is written as comments, e.g. "vector_data will be added via pgvector" (`models.py`), "Proper fix (Phase 2+): a single shared OpenMP runtime" (`gallery_store.py`).

### 13.3 Sensible future work (follows from the limitations)
1. Collect the campus validation set (protocol, consent form and evaluation script already exist in `docs/campus_validation/` and `scripts/evaluation/campus_eval.py`) and refit the image curve, description weights and auto-match threshold on it.
2. Add an instance-level verifier for the top results (e.g. learned local-feature matching on detector crops) and/or fine-tune an embedding on cross-session pairs.
3. Structured attribute fields in the report form (brand, colour, distinguishing marks) instead of free text only.
4. Extend the category set (backpack, bottle, ID card) with a product decision and gate recalibration.
5. Move images to object storage and vectors to pgvector/PostgreSQL.
6. Real notifications (e-mail/push) when a match is created or a claim is decided.
7. Configurable API base URL (`NEXT_PUBLIC_API_URL`), pagination, rate limiting, role table.
8. Re-run auto-matching after report edits; periodic re-matching for older reports.
9. Containerise the three services and add CI running the fast test suite.

---

## 14. Data for diagrams

### 14.1 ER diagram
**Entities and attributes:** see section 7 (`users`, `item_instances`, `reports`, `candidate_matches`, `claims`, `report_embeddings`).

**Relationships:**
| From | To | Cardinality | Via |
|---|---|---|---|
| User | Report | 1 : N (a user files many reports; a report has 0..1 user) | `reports.user_id` |
| User | Claim | 1 : N | `claims.claimer_user_id` |
| ItemInstance | Report | 1 : N in schema (the API creates exactly one new ItemInstance per report) | `reports.item_instance_id` |
| Report (found) | Claim | 1 : N | `claims.report_id` (cascade delete-orphan in ORM) |
| Report (lost) | CandidateMatch | 1 : N | `candidate_matches.lost_report_id` |
| Report (found) | CandidateMatch | 1 : N | `candidate_matches.found_report_id` |
| Report | ReportEmbedding | 1 : N (one per model version) | `report_embeddings.report_id` |
| CandidateMatch | — | associative entity linking one lost Report and one found Report (many-to-many between lost and found reports) | |
| Report ↔ GalleryEntry (outside DB) | 1 : N gallery vectors keyed by `item_instance_id` | ML gallery manifest |

### 14.2 Main user flow (flowchart)
```text
Start
 → Sign in (Firebase: Google / email / phone)
 → Choose: "I lost something" | "I found something" | "Search"
   ├─ Lost/Found → fill form (category, description, location/date, photo)
   │     → Backend saves Report + ItemInstance
   │     → Photo? ─yes→ ML indexes photo
   │     → ML gate: UNSUPPORTED_ITEM? ─yes→ no matching; report stays listed for staff
   │     → Search opposite-type open reports → fuse image + description score
   │     → score ≥ 0.70 AND decision candidate AND gate SUPPORTED AND not text-only?
   │           ─yes→ create pending CandidateMatch → owner sees it in "Matches"
   │           ─no→  report waits; later reports may match it
   ├─ Search → upload photo and/or text → ranked results (found photos blurred unless allowed)
   │
 → Owner opens matched found item → compare side by side (original photo + finder contact)
 → Submit claim with proof (must be open, not own, proof non-empty, no duplicate)
 → Staff dashboard: review claim
   ├─ Approve → report resolved, item resolved_at set, other claims denied, matches rejected,
   │            item removed from gallery → item handed back → End
   └─ Deny → item stays open → End
```

### 14.3 Sequence diagram: creating a lost report with a photo (auto-match)
```text
Participants: User, Frontend (Next.js), Firebase Auth, Backend API, Database, ML Service, Gallery Store

1.  User → Frontend: fill lost-report form, attach photo, submit
2.  Frontend → Firebase Auth: getIdToken()
3.  Firebase Auth → Frontend: ID token
4.  Frontend → Backend: POST /api/v1/reports {report_type:"lost", item_category, description, image_reference:data-URL, location}
                         Authorization: Bearer <token>
5.  Backend: verify_token (Google certs: signature, audience, issuer, expiry) → get_current_user (find/create users row)
6.  Backend → Database: INSERT item_instances; INSERT reports; COMMIT
7.  Backend → ML Service: POST /api/add (item_id, category, file)
8.  ML Service: decode + EXIF fix → SHA-256 → embed (SigLIP2 768-d, M4-C 256-d)
9.  ML Service → Gallery Store: append vectors, save .npy generation, replace manifest atomically
10. ML Service → Backend: {status:"added", sha256, duplicate_of, model_version}
11. Backend → Database: INSERT report_embeddings (report_id, model_version); COMMIT
12. Backend → Database: SELECT open found reports (eligible set, excluding own report)
13. Backend → ML Service: POST /api/search (file, text=description, allowed_ids=[eligible item ids])
14. ML Service: SigLIP2 embedding → open-set gate (SUPPORTED/UNCERTAIN/UNSUPPORTED_ITEM)
15. ML Service: embed 90°/180°/270° rotations → restricted search in Gallery Store → p_img per item
16. ML Service → Backend: {status, mode:"image_text", perception, results:[{item_instance_id, similarity_score, decision}]}
17. Backend: per result: re-check eligibility in DB → compare descriptions → fuse score → decision → privacy (blur / finder contact) → re-rank
18. Backend: should_auto_match? (not text-only, gate SUPPORTED, decision candidate, score ≥ 0.70)
19. Backend → Database: INSERT candidate_matches (pending) for qualifying pairs not already present; COMMIT
20. Backend → Frontend: 201 ReportOut
21. Frontend → User: confirmation; matches appear under "Matches" (GET /api/v1/reports/{id}/matches)
```
