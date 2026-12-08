# E-WasteTrace — working prototype

Intelligent lifecycle management and decision support for e-waste.
**Track → Verify → Investigate → Analyze → Predict → Recommend**, running on the synthetic dataset
(476 batches, 5,100 lifecycle events, 2,630 evidence documents, 53 edge-case scenarios).

| Layer | What is used |
|---|---|
| Frontend | React 18 + Vite, Chart.js |
| Backend | Python FastAPI (REST, JWT auth, role-based access) |
| Relational DB | MySQL 8: the 14 normalized tables (3NF) + `v_risk_assessment` view |
| Document DB | MongoDB: evidence files, OCR text, extracted vs reviewed fields |
| Intelligence | Tesseract OCR, SHA-256 integrity, scikit-learn Random Forest (risk + delay), Pandas/NumPy |

```
ewastetrace/
├── backend/            FastAPI app (app/), scripts/, requirements.txt, .env.example
├── frontend/           React app (src/pages, src/components)
├── database/           01_schema.sql, 02_seed_data.sql, 03_edge_case_queries.sql, CSVs, MongoDB JSON, generator
└── docker-compose.yml  optional: MySQL 8 + MongoDB 7 in containers
```

---

## Quick start on Windows

1. Install **Python 3.10+** and **Node.js 18+ LTS** (tick "Add to PATH").
2. Double-click **`setup.bat`** (once). It creates the Python venv, installs packages, runs `npm install` and creates `backend\.env`.
3. Double-click **`start.bat`**. It opens the API and UI windows and the browser at http://localhost:5173.

It works even if MySQL or MongoDB are not installed, stopped, or have the wrong password: the API then runs on a built-in
offline copy of the same data, and the login page and API window say so (e.g. `MySQL skipped: Database login failed`).
To use MySQL, set `MYSQL_PASSWORD` in `backend\.env`, load the two SQL files (section 2) and restart. The ML models
train automatically the first time the API starts.

## 1. Install the tools (once)

* **Python 3.10+** and **Node.js 18+** (LTS).
* **MySQL 8.0** (MySQL Installer on Windows) and **MongoDB Community 7** (+ MongoDB Compass to look at documents).
  Docker Desktop users can instead run `docker compose up -d` in this folder.
* **Tesseract OCR** for reading uploaded slips. Windows installer: UB Mannheim build. After installing, put its path in
  `backend/.env` → `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe`.
  Without Tesseract everything else works; uploads are just marked OCR *Failed* and you type the values in.

No GPU is needed: the Random Forest trains in a few seconds on a normal laptop CPU.

## 2. Load the databases

```bash
# MySQL: schema, then data (run from the ewastetrace folder)
mysql -u root -p < database/01_schema.sql
mysql -u root -p < database/02_seed_data.sql
```
On Windows PowerShell, `<` does not work; use `cmd /c "mysql -u root -p < database\01_schema.sql"` or run both files from MySQL Workbench (File → Run SQL Script).

```bash
# MongoDB: evidence documents
cd backend
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env   then set MYSQL_PASSWORD
python scripts/seed_mongo.py
```

## 3. Run it

```bash
# terminal 1 — API on http://localhost:8000  (interactive docs at /docs)
cd backend
.venv\Scripts\activate
uvicorn app.main:app --reload

# terminal 2 — UI on http://localhost:5173
cd frontend
npm install
npm run dev
```

**Demo accounts** — every seeded user's password is `Demo@1234` (buttons on the login page fill them in):

| Role | Email |
|---|---|
| Admin | priya.raghavan@ewastetrace.in |
| Auditor | nandini.rao@sterlingaudit.in |
| Collection agency | anand.kumar@greenloop.in |
| Transporter | ravi.teja@swifthaul.in |
| Recycler | deepa.iyer@ecoreclaim.in |
| Blocked (suspended organization) | sneha.kulkarni@urbanbin.in |

**Single server for the final demo:** `npm run build` in `frontend/`, then just run uvicorn and open http://localhost:8000. FastAPI serves the built UI.

### Offline mode (no MySQL / MongoDB installed)
For practising at home or as a backup on demo day. Same data, same code paths, stored in local files:
```bash
cd backend
python scripts/init_offline.py      # builds data/ewastetrace.db (SQLite) + data/evidence_store.json
# in .env:  DB_BACKEND=sqlite   DOC_BACKEND=file
uvicorn app.main:app --reload
```
Re-run `init_offline.py` (or reload the two SQL files and `seed_mongo.py`) to reset to clean seed data.

### If sign-in fails
The login page shows the server status under the password box. What each message means:

| Message | Fix |
|---|---|
| *Backend API is not reachable* | The FastAPI server is not running. Open a second terminal: `cd backend`, activate the venv, `uvicorn app.main:app --reload`. Keep it open while `npm run dev` runs. |
| *Cannot connect to MySQL* | Start the MySQL service (Windows: Services → MySQL80 → Start), or use offline mode. |
| *Database login failed* | Wrong `MYSQL_USER` / `MYSQL_PASSWORD` in `backend/.env`. |
| *Database ewastetrace not found* / *Tables missing* | Load `database/01_schema.sql` then `02_seed_data.sql`. |
| *Cannot connect to MongoDB* | Start MongoDB, or set `DOC_BACKEND=file` and run `python scripts/init_offline.py`. |
| *Missing Python package* | `pip install -r requirements.txt` inside the activated venv. |
| *Offline database is empty* | `python scripts/init_offline.py` |

The full error is always printed in the uvicorn terminal.

---

## 4. A 10-minute demo script

1. **Login security**: try a wrong password (generic message), then the suspended user (blocked). Five wrong attempts lock an account for 15 minutes.
2. **Dashboard** (auditor): material flow, monthly trend, open findings by severity, facility capacity, transporter loss rates, highest-risk batches.
3. **Where Did It Go?**: open `EWB-26-1002` → *Where did it go?* tab: 500 → 500 → 470 kg, first change at **Receiving**, who handled it, documents at that stage, stakeholder history. Compare `EWB-26-1003` (loss appears at **Transportation**).
4. **Live verification**: log in as the collection agency → *New batch* (try invalid values first to show validation) → record **Collection**; transporter records **Transportation** (vehicle number validated); recycler records **Receiving** with a lower quantity → a *Quantity mismatch* finding appears immediately.
5. **Evidence + OCR + SHA-256**: as the recycler, upload `backend/scripts/sample_weighbridge_slip.png` → OCR fills quantity/vehicle/date → review and save. *Verify hash* shows **Match**; on `EWB-26-1052` the weighbridge slip shows **Mismatch** (file changed after upload).
6. **Investigation**: auditor opens the finding → assign → close with an outcome; the finding and its recommendations update, and the audit log records it.
7. **EPR certificates**: `EWB-26-1033/1034` show one certificate claimed twice beyond its quantity. Record a claim on an expired certificate → rejected.
8. **Risk & ML**: *Retrain models* → cross-validated metrics, confusion matrix, feature importance → *Score all active batches* → open a batch's *Risk* tab to see why it scored high.
9. **Verification engine**: run all rules with the SHA-256 integrity check (0 new findings on clean seed data: the seed and the rules agree).
10. **Reports**: 18 named SQL reports with *Show SQL* and CSV export. **Audit log**: before/after values for every change.

Scenario batches `EWB-26-1001`–`EWB-26-1076` each show one edge case; `database/README.md` lists them all.

---

## 5. How it maps to the lab rubrics

| Rubric item | Where it is in the prototype |
|---|---|
| **C6 Normalization (1NF–3NF/BCNF)** | `database/01_schema.sql`: 14 tables, every non-key attribute depends only on its key; `risk_category` derived in a view, not stored; role kept in `USER` (one role per user); duplicate certificate claims retained by design. |
| **C7/C9 ER diagram, schema, query reports** | 18 reports in the UI (*Reports* → *Show SQL*), plus `database/03_edge_case_queries.sql` (window functions, recursive CTE for lineage). |
| **C9 Integration of SQL and NoSQL** | MySQL holds structured records, MongoDB holds the files and OCR data, linked by `EVIDENCE.mongo_document_id`. Hash verification reads the file from MongoDB and compares with the hash stored in MySQL. |
| **C8 Modern tools** | FastAPI (auto-generated OpenAPI docs at `/docs`), React + Vite, Chart.js, scikit-learn, Tesseract, PyMongo, PyMySQL, PyJWT. |
| **C8 Front end design** | Role-based navigation, dashboards, tabs, modals, inline validation messages, toasts for live findings. |
| **C8 Security** | PBKDF2-SHA256 password hashing (200k iterations), JWT sessions with expiry, role-based access on every endpoint, data scoping (stakeholders see only their batches), account lockout, suspended-organization block, parameterized SQL everywhere, upload type checked from file bytes plus a size limit, HTML stripped from text input, CORS whitelist, security headers, no stack traces returned to clients, full audit trail with IP. |
| **C8 Validation** | Client side (forms) and server side: Pydantic field rules (ranges, formats, vehicle-number pattern, password strength) plus business rules (role vs event type, facility ownership, stage order, no future timestamps, plausible quantities, certificate/batch category match, investigation closing requires an outcome). |
| **C9/C11 Demonstration** | Section 4 above. |
| **C10 Societal concern** | Material diversion and informal dumping of e-waste; EPR certificate fraud; traceable recycling. |
| **C10 Recent trends** | Machine learning (Random Forest risk + delay), OCR, cryptographic hashing for evidence integrity. |
| **C10 Automation** | Verification engine runs automatically on every event, upload, review and claim (21 finding types, idempotent), auto-generated recommendations, auto-issued EPR certificates, risk re-scoring. |

## 6. Notes and honest limitations

* The ML models are trained on synthetic data. Cross-validated ROC-AUC is about 0.68 (risk) and 0.66 (delay): useful for prioritising, not for proof. Features use only what was known when a batch was received, so there is no look-ahead.
* A SHA-256 match shows a file is unchanged since upload; it does not prove the original document was genuine.
* A finding means the records disagree; it does not by itself prove theft or fraud. Recommendations are suggestions; people decide.
* `USER.password_hash` is `VARCHAR(255)` to hold PBKDF2 hashes; the 14-table design is otherwise unchanged.
* `backend/scripts/smoke_test.py` runs about 45 API checks (login, RBAC, validation, OCR, hashing, investigations, ML, reports). It changes data, so re-seed afterwards.
