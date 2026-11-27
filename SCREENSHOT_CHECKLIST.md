# Screenshot checklist: Back2U project report

**Status (2026-11-23): 4 of 35 done.** The finished figures are already in `report_screenshots/`:

| Done | File |
|---|---|
| Fig 5.1 Landing page | `fig_5_1_landing.png` |
| Fig 5.2 Sign-in page | `fig_5_2_login.png` |
| Fig 5.14 Staff dashboard, empty claims queue | `fig_5_14_staff_no_claims.png` |
| Fig 5.19 Landing page, mobile | `fig_5_19_landing_mobile.png` |

This checklist covers the **31 remaining figures** (+1 optional), in **capture order** so you can do them in one pass:

**Prep → VS Code → browser (finder → logged out → owner → API docs) → terminal → staff → DB GUI**

The chapter index at the end lists every figure in chapter order.

---

## Capture rules

**Browser**
- Chrome at **100 % zoom** (`Ctrl+0`), window maximised, **1920×1080** screen if possible.
- Hide the bookmarks bar (`Ctrl+Shift+B`) and extension icons. Use a fresh Chrome profile or a guest window so no personal tabs, avatars or autofill appear.
- **Light mode.** The app has one light colour scheme. The navigation turns dark on purpose over the search "scanning" screen; that is not a theme.
- Capture the browser **viewport only**, not the address bar, unless a figure says **[show URL]**. Use DevTools → `Ctrl+Shift+P` → "Capture screenshot" (viewport) or "Capture full size screenshot" (whole page).
- **Mobile** figures: DevTools → device toolbar (`Ctrl+Shift+M`) → **iPhone 12 Pro (390×844)**, then "Capture screenshot" from the device-toolbar ⋮ menu.
- **The landing-page 3D objects take a few seconds to appear.** Wait for them on any page with a 3D scene.

**Data**
- The owner and finder are your real accounts (`notkrish19@gmail.com`, `anika.bin@gmail.com`), so these addresses will be visible in some figures (the finder contact card, settings, staff views). Make sure Anika is fine with her email appearing in the report.
- Never show a password, phone number, Firebase UID, ID token or API key.
- Every form uses the exact wording given below. No "test123".
- Scores in figures must be whatever the live system produces. The expected values are guides; if a number differs, keep the real one.

**VS Code / terminal**
- Font size about 16 (`"editor.fontSize": 16`, `"terminal.integrated.fontSize": 16`), light theme ("Light Modern").
- Close unrelated tabs, the minimap, chat panels and notifications.
- Never have `.env`, `.env.local` or `data/uploads/.demo_accounts.json` open on screen.

**Files**
- **PNG** only, in `report_screenshots/`, named `fig_<chapter>_<n>_<short_name>.png` (names are in the index at the end).
- Don't crop away error states or failures that are part of a figure's point.

---

## Prep

### Already done (don't repeat)
- **Demo database `demo_screenshots.db` created**, separate from your real `app.db`, which is untouched. It holds one user: the staff account below, already an admin.
- **Demo gallery** `data\gallery_demo\` created, separate from `data\gallery\`.
- **Demo photos copied** to `screenshot_inputs\`: `found_hp_laptop_lab.jpg`, `found_macbook_library.jpg`, `lost_hp_laptop_owner.jpg`, `lost_backpack.jpg`.
- **Staff account created in Firebase:** `frontdesk@back2u.com`. This is a **temporary** email/password account, and its password is in `data\uploads\.demo_accounts.json` (git-ignored; don't screenshot it). Delete it afterwards (see [After capturing](#after-capturing)).
- **Code fixes made today (uncommitted):**
  - Text-only search results are labelled "review" instead of "candidate".
  - The staff area works again: its sign-in provider was restored, and `/users/me` now returns `is_admin`. Before this, the staff dashboard was stuck on "Verifying credentials…" for everyone.

### Accounts

| Role | Account | How to sign in |
|---|---|---|
| Finder (files found reports) | `anika.bin@gmail.com` | `/login` → **Continue with Google** |
| Owner (lost the laptop) | `notkrish19@gmail.com` | `/login` → **Continue with Google** |
| Staff | `frontdesk@back2u.com` | `/staff/login` → email + password from `.demo_accounts.json` → **ACCESS OPERATIONS CENTER** |

Use **one Chrome profile per person**, so you don't have to keep signing in and out. Chrome profile menu → Add → "Continue without an account", named e.g. *Anika (finder)*, *Krish (owner)*, *Staff*, *Logged out*.

> ⚠️ **Do not run `scripts/init_db.py`.** It calls `drop_all()` first and would wipe whichever database `DATABASE_URL` points at (by default your real `app.db`).
> ⚠️ **Do not use** `scripts/seed_mock_data.py` or `scripts/datasets/seed_comprehensive_demo_data.py`: fake users and synthetic images. All demo content is entered through the real UI so every score is genuine.

### P1. Restart the services in VS Code (needed for Fig 3.4)
The demo services may still be running in the background from my session. Stop them, then start them in three VS Code terminals (PowerShell, project root) so Fig 3.4 can show them:
```powershell
Get-NetTCPConnection -LocalPort 3000,8000,8001 -State Listen -ErrorAction SilentlyContinue |
  ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
```
```powershell
# Terminal 1 - ML service (demo gallery)
clear; $env:ML_GALLERY_DIR = "data\gallery_demo"; python -m uvicorn src.app.main:app --host 127.0.0.1 --port 8001
# Terminal 2 - backend API (demo database)
clear; $env:DATABASE_URL = "sqlite:///./demo_screenshots.db"; python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
# Terminal 3 - frontend
clear; cd frontend; npm run dev
```
- Wait for `Application startup complete` in terminal 1 (20–60 s).
- **Open each page once before capturing it.** The Next.js dev server compiles a page the first time it is opened, which can take 10–20 s (e.g. `/staff/login`).

### P2. DevTools
Open DevTools (`F12`) → ⋮ → Dock side → **Undock into separate window**. The page then stays full-size while DevTools is open, which Figs 5.9 and 6.5 need.

---

## Pass A: VS Code and terminal

### Fig 3.1: Project folder structure
- **Chapter:** Ch 3 Methodology
- **Caption:** *Fig 3.1 – Back2U project structure in Visual Studio Code: Next.js frontend (`frontend/`), FastAPI backend (`src/api/`), ML inference service (`src/app/`, `scripts/run_inference.py`), configuration (`configs/`) and tests (`tests/`).*
- **Where:** VS Code → Explorer.
- **Set up:**
  - Collapse everything.
  - Expand `src/` (then `api/`, `api/routers/`, `api/services/`), `frontend/src/` (then `app/`), `configs/`, `tests/`.
  - Leave `data/`, `logs/`, `reports/`, `screenshot_inputs/`, `node_modules` collapsed.
- **View:** desktop (crop to the Explorer pane plus a little editor).

### Fig 3.2: Dependencies
- **Chapter:** Ch 3 Methodology
- **Caption:** *Fig 3.2 – Pinned dependencies: Python packages in `requirements.txt` (left: PyTorch 2.14, Transformers 5.17, FAISS 1.15, FastAPI 0.141, SQLAlchemy 2.0) and frontend packages in `frontend/package.json` (right: Next.js 14.2.35, React 18, Firebase 12, Tailwind CSS 4).*
- **Where:** VS Code split editor (`Ctrl+\`): `requirements.txt` left, `frontend/package.json` right, both scrolled to the top.
- **View:** desktop.

### Fig 3.3: Environment templates
- **Chapter:** Ch 3 Methodology
- **Caption:** *Fig 3.3 – Configuration templates: backend `.env.example` (database URL, ML service URL, environment) and frontend `frontend/.env.example` (Firebase web keys left blank). Real values are kept out of version control.*
- **Where:** VS Code split editor: `.env.example` left, `frontend/.env.example` right.
- **Set up:** open **only** these two `.example` files (placeholders only). Check that the tab titles end in `.example`.
- **View:** desktop.

### Fig 3.4: Services running
- **Chapter:** Ch 3 Methodology (also cited in Ch 5)
- **Caption:** *Fig 3.4 – Running the system locally: the ML inference service (port 8001, loading SigLIP2 and the M4-C model), the FastAPI backend (port 8000) and the Next.js frontend (port 3000), each started with a single command.*
- **Where:** the three terminals from P1. Split the terminal panel into three, or capture the ML terminal and stack the other two.
- **Set up:** each must show its command and its "running" line:
  - ML: `Loading Perception Models...`, `Loading SigLIP2 Semantic Model...`, `Application startup complete`, `Uvicorn running on http://127.0.0.1:8001`.
  - API: `Uvicorn running on http://127.0.0.1:8000`.
  - Web: `Local: http://localhost:3000`.
- **View:** desktop, terminal panel maximised.

### Fig 6.1: Automated tests passing
- **Chapter:** Ch 6 Testing & Results
- **Caption:** *Fig 6.1 – Automated test run (pytest 9.1): backend API and ML service suites pass with fake models (`SKIP_REAL_MODELS=1`). The real-model regression suite runs separately against the trained checkpoints.*
- **Where:** a fourth VS Code terminal.
- **Set up:**
  ```powershell
  clear
  $env:SKIP_REAL_MODELS = "1"; python -m pytest tests/api tests/ml -q -p no:warnings
  Remove-Item Env:SKIP_REAL_MODELS; python -m pytest tests/ml/test_real_models_regression.py -q -p no:warnings
  ```
  - With today's fixes the first run should report **161 passed, 11 skipped** (about 1–3 minutes).
  - Capture both summaries in one shot.
  - Tests use `test_app.db` and temporary galleries, so the demo data is unaffected.
- **Honesty note:** the **full** suite (`python -m pytest -q`) also runs `tests/evaluation/`, where 3 symlink tests fail on Windows (`test_campus_dataset.py`). If you show the full run, keep the failures visible and explain them in the caption.
- **View:** desktop.

### Fig 6.8 (optional): Coverage report
- **Chapter:** Ch 6 Testing & Results
- **Caption:** *Fig 6.8 – Line coverage of the backend (`src/api`) and ML pipeline (`src/inference`, `src/retrieval`) measured with pytest-cov.*
- **Exists?** No. `pytest-cov` is not installed. Skip this figure, or install it (an environment change, not a code change):
  ```powershell
  pip install pytest-cov
  $env:SKIP_REAL_MODELS = "1"; python -m pytest tests/api tests/ml -q -p no:warnings --cov=src/api --cov=src/inference --cov=src/retrieval --cov-report=term
  ```
- **View:** desktop.

---

## Pass B: Browser, finder (Anika)

In the *Anika (finder)* Chrome profile, open `http://localhost:3000/login` → **Continue with Google** → `anika.bin@gmail.com`. Then open **Report found** (`http://localhost:3000/report/found`).

### Fig 5.4: Validation error
- **Chapter:** Ch 5 Implementation (key state: validation error)
- **Caption:** *Fig 5.4 – Client-side validation on the found-item form: the report cannot be sent until a location and a date are given.*
- **Where:** `/report/found`
- **Set up:**
  1. Upload `screenshot_inputs\found_hp_laptop_lab.jpg`.
  2. Item: `Laptop`.
  3. Details: `Black HP laptop found on a desk in Lab 03. V logo in the centre of the lid and three stickers on it`
  4. Leave **location and date empty** and click the submit button.

  **"Please add a location before continuing."** and **"Please add a date before continuing."** appear. Capture with both errors visible.
- **View:** desktop.

### Fig 5.3: Found-item form completed
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.3 – Filing a found report: photo, item name, identifying details, location and date/time. The submit button shows the form is complete.*
- **Where:** same form.
- **Set up:**
  - Location: `Lab 03, 5th Floor, Block B`
  - Date: **21 Nov 2026, 2:20 PM**
  - The errors disappear and the button reads "Ready". Capture **before** submitting; use a full-size capture if the form is taller than the screen.
- **View:** desktop.

### Fig 5.5: Success message
- **Chapter:** Ch 5 Implementation (key state: success)
- **Caption:** *Fig 5.5 – Confirmation after a found report is submitted: the item is stored, indexed by the ML service and checked against open lost reports.*
- **Where:** submit the form from Fig 5.3.
- **Set up:** capture the confirmation screen **"Nice. It's on the campus radar."**
- **View:** desktop.

### Fig 5.20: Report form, mobile
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.20 – The found-item form on a phone: photo upload and fields stack vertically.*
- **Where:** `/report/found` again (second found report), device toolbar → iPhone 12 Pro, reload.
- **Set up:**
  - Upload `screenshot_inputs\found_macbook_library.jpg`.
  - Item: `MacBook`.
  - Details: `Silver Apple MacBook with a cartoon sticker near the bottom edge of the lid`
  - Location: `Central Library, 2nd floor`
  - Date: **22 Nov 2026, 11:00 AM**
  - Capture the filled form, then **submit**. This report is the look-alike for Fig 6.4.
- **View:** mobile.

**Third found report (no screenshot; gives the browse page variety).** Back on desktop:
- Report found, **no photo**.
- Item: `Wallet`.
- Details: `Brown leather wallet with a college ID card slot, no cash inside`
- Location: `Main Canteen`
- Date: **22 Nov 2026, 1:15 PM**
- Submit.

---

## Pass C: Browser, logged out (privacy)

Use the *Logged out* Chrome profile.

### Fig 5.6: Browse found items (public view, photos blurred)
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.6 – Public browse page of open found reports. Found-item photos are blurred on the server for anyone who is not the finder, staff, or a matched or verified owner, so identifying details cannot be copied into a false claim.*
- **Where:** `http://localhost:3000/browse`
- **Set up:** "All reports" selected. It shows "3 open found reports": two blurred laptop photos and one "No photo on file" wallet.
- **View:** desktop.

### Fig 5.7: Campus hotspots
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.7 – Campus hotspots: open found reports grouped by location.*
- **Where:** `http://localhost:3000/map`
- **Set up:** if a hotspot is selectable, click "Lab 03, 5th Floor, Block B" first.
- **View:** desktop.

---

## Pass D: Browser, owner (Krish), the core flow

In the *Krish (owner)* profile, open `/login` → **Continue with Google** → `notkrish19@gmail.com`. In the undocked DevTools window (P2), open **Network**, tick **Preserve log**, and set throttling to **Slow 4G**.

### Fig 5.8: Lost-item search form completed
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.8 – Lost-item search: the owner gives a photo and a description. The same form files the lost report and searches open found reports.*
- **Where:** `http://localhost:3000/search`
- **Set up:**
  - Upload `screenshot_inputs\lost_hp_laptop_owner.jpg`.
  - Item: `Laptop`.
  - Description: `Black HP Victus laptop with a V logo on the lid, three stickers and a few scratches near the hinge`
  - Location: `Labs, 5th floor`
  - Date: **21 Nov 2026, 1:30 PM**
  - Keep the privacy note ("Found-item photos are blurred until ownership is verified.") in frame. Capture **before** searching.
- **View:** desktop.

### Fig 5.9: Loading state
- **Chapter:** Ch 5 Implementation (key state: loading)
- **Caption:** *Fig 5.9 – Loading state while the ML service embeds the photo, checks the item category and ranks candidates ("Searching — waiting for the server").*
- **Where:** click search.
- **Set up:** Slow 4G holds the scanning screen for a few seconds. Capture it from the DevTools window (`Ctrl+Shift+P` → "Capture screenshot").
- **View:** desktop.

### Fig 6.4: Matching result (AI output)
- **Chapter:** Ch 6 Testing & Results
- **Caption:** *Fig 6.4 – Ranked search result for the lost HP laptop. The same laptop, photographed by the finder in a different room, is the top candidate with a high match score; the look-alike MacBook ranks far below. The found photo stays blurred until ownership is verified.*
- **Where:** the results view. Set throttling back to **No throttling**.
- **Set up:**
  - Expected: HP laptop around **0.85–0.90** (computed from the real scoring code with these descriptions); MacBook near 0 (brand and colour conflict).
  - Capture the top-candidate view, with the "other candidates" list if it fits; otherwise use a full-size capture.
- **View:** desktop.

### Fig 6.5: API response behind the result (DevTools)
- **Chapter:** Ch 6 Testing & Results
- **Caption:** *Fig 6.5 – JSON response of `POST /api/v1/retrieval/search` for the lost laptop. For each candidate it shows the final fused score (`similarity_score`), the image score from the ML service (`image_score`), the description-overlap score (`description_score`), the shared identifying terms (`match_evidence`, e.g. "hp", "v", "logo", "3 sticker") and the decision.*
- **Where:** DevTools → Network → the `search` request → **Preview** tab.
- **Set up:**
  - Expand `results` → `0`, and `1` if there's room.
  - Collapse the long base64 `image_reference`.
  - **Never capture the Headers tab:** it contains your ID token.
- **View:** desktop (crop to the DevTools pane).

### Fig 5.21: Results, mobile
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.21 – Search results on a phone-sized screen.*
- **Where:** same results page, device toolbar → iPhone 12 Pro. **Don't reload**; that would lose the results.
- **Set up:** scroll so the top candidate and its score are visible.
- **View:** mobile.

### Fig 5.10: My reports
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.10 – "My reports": the owner's lost report with the number of pending matches found by the system.*
- **Where:** back to desktop, then `http://localhost:3000/reports`.
- **Set up:** the lost laptop report shows 1 match.
- **View:** desktop.

### Fig 5.11: Matches for a lost report
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.11 – Automatic match suggested for the lost laptop. It was created because the photo was a supported item, the decision was "candidate" and the score passed the auto-match threshold (0.70).*
- **Where:** click the report's matches button (`/matches?report_id=…`).
- **View:** desktop.

### Fig 5.12: Matched owner sees the original photo and the finder's contact
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.12 – The same found item viewed by the matched owner: the original photo and the finder's contact are now shown (compare with the blurred public view in Fig 5.6).*
- **Where:** click the match → `/item/<found report id>`.
- **Set up:** the photo is sharp, and the finder contact card shows Anika's name and email.
- **View:** desktop.

### Fig 5.13: Claim submitted
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.13 – Side-by-side comparison and ownership claim. The owner describes details only they would know; the claim goes to staff for approval.*
- **Where:** compare button → `/item/<id>/compare`.
- **Set up:**
  - Under "Provide Proof of Ownership", type: `There is a purple holographic sticker on the top-left of the lid and a small cat-and-girl sticker in the middle. The charger is a black HP adapter, and there are light scratches next to the right hinge.`
  - Click **Submit Claim**, then capture **"Your claim has been submitted to the admin for review!"** with both photos visible.
- **View:** desktop.

### Fig 6.6: Unsupported item rejected by the open-set gate
- **Chapter:** Ch 6 Testing & Results
- **Caption:** *Fig 6.6 – Open-set gate result: a photo of a backpack (not one of the seven supported categories) is recognised as unsupported, and the system says so instead of returning wrong matches.*
- **Where:** `http://localhost:3000/search`
- **Set up:**
  - Upload `screenshot_inputs\lost_backpack.jpg`.
  - Item: `Backpack`.
  - Description: `Black Nike backpack with a laptop sleeve`
  - Location: `Central Library entrance`
  - Date: **22 Nov 2026, 4:00 PM**
  - Search, then capture **"We can't match this kind of item yet."** This also files a lost report for the backpack, which is expected.
- **View:** desktop.

### Fig 5.18: Settings
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.18 – Account settings: contact details and notification preferences.*
- **Where:** account menu → Settings (`/settings`).
- **Set up:** "Display name" and "Email address" come from your Google account. The "Mobile number" field only appears for phone sign-ins, so it won't show here.
- **View:** desktop.

---

## Pass E: Browser, API documentation (Swagger UI)

Any profile.

### Fig 4.1: Backend REST API
- **Chapter:** Ch 4 System Design
- **Caption:** *Fig 4.1 – REST API of the Back2U backend (FastAPI, auto-generated OpenAPI documentation): retrieval, reports, users, claims and admin endpoints under `/api/v1`.*
- **Where:** `http://127.0.0.1:8000/docs` **[show URL]**.
- **Set up:** all groups collapsed. Use a full-size capture if they don't fit, or 80 % zoom as the one exception to the 100 % rule.
- **View:** desktop.

### Fig 6.2: Successful API request
- **Chapter:** Ch 6 Testing & Results
- **Caption:** *Fig 6.2 – Successful API call: `POST /api/v1/retrieval/search` with a text-only query returns HTTP 200 with ranked found reports, scores, the matching evidence and the decision "review" (text-only results always go to a person).*
- **Where:** Swagger → `POST /api/v1/retrieval/search` → **Try it out**.
- **Set up:**
  - Body:
    ```json
    {"text": "black HP laptop with a V logo and three stickers on the lid", "top_k": 3, "query_type": "lost"}
    ```
  - Click **Execute**. Capture the body, the `200` code and the top of the response (`mode: "text_only"`, `results[0]` with `similarity_score`, `description_score`, `match_evidence`, `decision: "review"`).
  - Run this **before** staff approves the claim (Pass G); after that the laptop report is resolved and drops out of results.
- **View:** desktop.

### Fig 6.3: Unauthorized request
- **Chapter:** Ch 6 Testing & Results
- **Caption:** *Fig 6.3 – A protected endpoint called without a Firebase ID token is rejected with HTTP 401 `{"detail": "Not authenticated"}`.*
- **Where:** Swagger → `GET /api/v1/users/me` → **Try it out** → **Execute**. Do **not** click "Authorize".
- **Set up:** capture the URL, the `401` code and the response body.
- **View:** desktop.

---

## Pass F: Terminal, matching scores

### Fig 6.7: Matching scores for every open report
- **Chapter:** Ch 6 Testing & Results
- **Caption:** *Fig 6.7 – Matching run over all open reports (dry run). Each line shows the query report, the candidate, the fused score and the decision; pairs that meet the auto-match policy are marked `[AUTO-MATCH]`. The true laptop pair scores high, the look-alike MacBook is rejected, and the backpack query is stopped by the open-set gate.*
- **Where:** VS Code terminal.
- **Set up:**
  ```powershell
  clear
  $env:DATABASE_URL = "sqlite:///./demo_screenshots.db"
  python scripts\rematch_open_reports.py 2>$null
  ```
  - A dry run changes nothing.
  - Run it **before** Pass G, while the found laptop is still open.
- **View:** desktop.

---

## Pass G: Browser, staff (review and approval)

In the *Staff* profile: `http://localhost:3000/staff/login` → email `frontdesk@back2u.com` + the password from `data\uploads\.demo_accounts.json` → **ACCESS OPERATIONS CENTER**.

Known cosmetic issue: on the staff page the overview counters and tab labels have no spacing (e.g. "Pending Claims1"), because its styles were lost in the restructure. That is how the page currently looks.

### Fig 5.15: Staff dashboard and candidate matches
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.15 – Staff dashboard: overview counters (pending claims, pending matches, uncertain matches below 80 %, open lost and found reports, returned items) and the candidate-match queue with lost and found photos side by side and the similarity score.*
- **Where:** `http://localhost:3000/staff`, **Candidate Matches** tab.
- **Set up:** expect 1 pending match and 1 pending claim. Use a full-size capture if needed.
- **View:** desktop.

### Fig 5.16: Pending claim
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.16 – Claims queue: the owner's claim with his proof text, awaiting a staff decision.*
- **Where:** **Claims** tab. Capture before clicking anything.
- **View:** desktop.

### Fig 5.17: Item returned
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.17 – After the claim is approved, the found report is marked resolved, the item gets a return date, competing claims and pending matches are closed, and the item is removed from the search index.*
- **Where:** in the Claims tab click **Approve** (not **Deny**), then open the **Returned Items** tab and capture it.
- **View:** desktop.

---

## Pass H: Database GUI

SQLite, not MongoDB. Use **DB Browser for SQLite** (free, sqlitebrowser.org) or the VS Code "SQLite Viewer" extension. Open `demo_screenshots.db` **read-only**, not `app.db`.

### Fig 4.2: Database schema
- **Chapter:** Ch 4 System Design
- **Caption:** *Fig 4.2 – Relational schema of the Back2U database: users, reports, item_instances, candidate_matches, claims and report_embeddings, with their columns and types.*
- **Where:** DB Browser → **Database Structure** tab.
- **Set up:** expand the six tables (not the indexes) and widen the "Schema" column.
- **View:** desktop.

### Fig 5.22: One record of each main model
- **Chapter:** Ch 5 Implementation
- **Caption:** *Fig 5.22 – A complete record across the main tables: the approved claim, the claimant (users), the lost and found reports, the candidate match with its score, and the returned item instance.*
- **Where:** DB Browser → **Execute SQL**. Run (`F5`):
  ```sql
  SELECT c.claim_id, c.status AS claim_status, cu.display_name AS claimant,
         fr.report_id AS found_report, fr.item_category, fr.status AS found_status,
         lr.report_id AS lost_report, lr.status AS lost_status,
         m.match_id, ROUND(m.similarity_score, 3) AS match_score, m.status AS match_status,
         ii.item_instance_id, ii.resolved_at,
         fu.display_name AS finder
  FROM claims c
  JOIN users cu            ON cu.id = c.claimer_user_id
  JOIN reports fr          ON fr.report_id = c.report_id
  JOIN users fu            ON fu.id = fr.user_id
  LEFT JOIN candidate_matches m ON m.found_report_id = fr.report_id
  LEFT JOIN reports lr     ON lr.report_id = m.lost_report_id
  JOIN item_instances ii   ON ii.item_instance_id = fr.item_instance_id;
  ```
  - The query leaves out emails, Firebase UIDs and the base64 image column.
  - `match_status = rejected` is correct: approving a claim closes the pending matches on that report.
  - If `display_name` is empty for Google users, use `cu.email` / `fu.email` instead, or set the names first with a SQL `UPDATE` in the demo DB.
- **View:** desktop.

---

## After capturing

1. Stop the three services (`Ctrl+C` in each terminal) and start the app normally in **new** terminals, without the `$env:` lines. Your real `app.db` and `data\gallery\` were never used.
2. **Delete the temporary staff account:** Firebase Console → Authentication → Users → `frontdesk@back2u.com` → ⋮ → Delete account. Then delete `data\uploads\.demo_accounts.json`.
3. Optional cleanup: delete `demo_screenshots.db`, `data\gallery_demo\`, `screenshot_inputs\` and `logs\demo\`.
4. The code fixes from today (text-only label, staff dashboard, `is_admin`) are uncommitted. Review them with `git diff` and commit if you're happy.

---

## Index by chapter

| Fig | File name | Chapter | Where | View | Status |
|---|---|---|---|---|---|
| 3.1 | `fig_3_1_project_structure.png` | Ch 3 | VS Code Explorer | desktop | to do |
| 3.2 | `fig_3_2_dependencies.png` | Ch 3 | VS Code: requirements.txt, package.json | desktop | to do |
| 3.3 | `fig_3_3_env_examples.png` | Ch 3 | VS Code: both `.env.example` | desktop | to do |
| 3.4 | `fig_3_4_services_running.png` | Ch 3 (+Ch 5) | VS Code terminals | desktop | to do |
| 4.1 | `fig_4_1_api_endpoints.png` | Ch 4 | `127.0.0.1:8000/docs` | desktop | to do |
| 4.2 | `fig_4_2_db_schema.png` | Ch 4 | DB Browser, Database Structure | desktop | to do |
| 5.1 | `fig_5_1_landing.png` | Ch 5 | `/` | desktop | **done** |
| 5.2 | `fig_5_2_login.png` | Ch 5 | `/login` | desktop | **done** |
| 5.3 | `fig_5_3_report_found_form.png` | Ch 5 | `/report/found` | desktop | to do |
| 5.4 | `fig_5_4_validation_error.png` | Ch 5 | `/report/found` | desktop | to do |
| 5.5 | `fig_5_5_report_success.png` | Ch 5 | `/report/found` (after submit) | desktop | to do |
| 5.6 | `fig_5_6_browse_blurred.png` | Ch 5 | `/browse` (logged out) | desktop | to do |
| 5.7 | `fig_5_7_campus_hotspots.png` | Ch 5 | `/map` | desktop | to do |
| 5.8 | `fig_5_8_search_form.png` | Ch 5 | `/search` | desktop | to do |
| 5.9 | `fig_5_9_search_loading.png` | Ch 5 | `/search` (scanning) | desktop | to do |
| 5.10 | `fig_5_10_my_reports.png` | Ch 5 | `/reports` | desktop | to do |
| 5.11 | `fig_5_11_matches.png` | Ch 5 | `/matches?report_id=…` | desktop | to do |
| 5.12 | `fig_5_12_item_matched_owner.png` | Ch 5 | `/item/<id>` | desktop | to do |
| 5.13 | `fig_5_13_claim_submitted.png` | Ch 5 | `/item/<id>/compare` | desktop | to do |
| 5.14 | `fig_5_14_staff_no_claims.png` | Ch 5 | `/staff`, Claims (empty) | desktop | **done** |
| 5.15 | `fig_5_15_staff_dashboard.png` | Ch 5 | `/staff`, Candidate Matches | desktop | to do |
| 5.16 | `fig_5_16_staff_claims.png` | Ch 5 | `/staff`, Claims | desktop | to do |
| 5.17 | `fig_5_17_staff_returned.png` | Ch 5 | `/staff`, Returned Items | desktop | to do |
| 5.18 | `fig_5_18_settings.png` | Ch 5 | `/settings` | desktop | to do |
| 5.19 | `fig_5_19_landing_mobile.png` | Ch 5 | `/` | **mobile** | **done** |
| 5.20 | `fig_5_20_report_form_mobile.png` | Ch 5 | `/report/found` | **mobile** | to do |
| 5.21 | `fig_5_21_results_mobile.png` | Ch 5 | `/search` results | **mobile** | to do |
| 5.22 | `fig_5_22_db_record.png` | Ch 5 | DB Browser, Execute SQL | desktop | to do |
| 6.1 | `fig_6_1_tests_passing.png` | Ch 6 | VS Code terminal | desktop | to do |
| 6.2 | `fig_6_2_api_success.png` | Ch 6 | Swagger: POST /retrieval/search | desktop | to do |
| 6.3 | `fig_6_3_api_unauthorized.png` | Ch 6 | Swagger: GET /users/me | desktop | to do |
| 6.4 | `fig_6_4_match_result.png` | Ch 6 | `/search` results | desktop | to do |
| 6.5 | `fig_6_5_search_response_json.png` | Ch 6 | DevTools, Network, Preview | desktop | to do |
| 6.6 | `fig_6_6_unsupported_item.png` | Ch 6 | `/search` (backpack) | desktop | to do |
| 6.7 | `fig_6_7_matching_scores_terminal.png` | Ch 6 | VS Code terminal | desktop | to do |
| 6.8 | `fig_6_8_coverage.png` *(optional)* | Ch 6 | VS Code terminal | desktop | optional |

**Not included, on purpose:**
- The notifications, profile and report-detail pages (`/notifications`, `/profile`, `/reports/[id]`): placeholders with static text.
- A MongoDB/Compass figure: the project uses SQLite.
- Postman: Swagger UI is built in. The same requests work in Postman if your guide insists on it.
