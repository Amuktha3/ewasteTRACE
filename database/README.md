# E-WasteTrace synthetic dataset

Seeded, reproducible data for all 14 relational tables plus the MongoDB evidence collection. Reference "now" is **2026-11-19 12:00 IST**; data covers Dec-2025 to Nov-2026.

## Files

| File | What it is |
|---|---|
| `01_schema.sql` | MySQL 8 DDL: 14 tables, enums, FKs, CHECK constraints, `v_risk_assessment` view (risk_category derived, not stored) |
| `02_seed_data.sql` | INSERTs for every table, in FK order, one transaction |
| `03_edge_case_queries.sql` | 21 queries that surface the seeded edge cases (Where-Did-It-Go, lineage CTE, capacity, certificates, hashes, vehicles, risk) |
| `csv/*.csv` | Same data, one CSV per table (handy for Pandas / scikit-learn) |
| `mongodb_evidence_documents.json` | One document per EVIDENCE row: `_id` = `EVIDENCE.mongo_document_id`, file body, Tesseract OCR raw text, extracted vs reviewed fields, corrections |
| `scenarios.json` | Machine-readable list of the edge-case scenarios below |
| `generator/` | `gen.py` + `schema_spec.py` - rerun with `python generator/gen.py .` from this folder to regenerate identically |
| `sqlite_schema.sql` | SQLite copy of the schema, used only by the offline demo mode |

## Loading
```bash
mysql -u root -p < 01_schema.sql
mysql -u root -p < 02_seed_data.sql
mongoimport --db ewastetrace --collection evidence_documents --jsonArray --file mongodb_evidence_documents.json
```

## Row counts

| Table | Rows |
|---|---:|
| ORGANIZATION | 17 |
| USER | 24 |
| FACILITY | 11 |
| BATCH | 476 |
| LIFECYCLE_EVENT | 5,106 |
| BATCH_RELATIONSHIP | 14 |
| EVIDENCE | 2,630 |
| EPR_CERTIFICATE | 400 |
| CERTIFICATE_CLAIM | 337 |
| RECONCILIATION_FINDING | 199 |
| INVESTIGATION | 182 |
| RISK_ASSESSMENT | 961 |
| RECOMMENDATION | 194 |
| AUDIT_LOG | 15,166 |

## How the data is built

**Background batches** (`EWB-26-0001` to `EWB-26-0165`) follow realistic routes (Bengaluru/Chennai/Mysuru/Pune collectors -> transporters -> Hosur, Patancheru, Chakan, Greater Noida plants) with realistic quantities per material, transit times by distance, weighbridge noise (~0.3%), queueing and process losses. The same verification rules the system would run were applied to them, so every finding is consistent with the events:

- Stage quantity difference > **1.0%** -> `QUANTITY_MISMATCH` (MEDIUM <= 3%, HIGH <= 6%, CRITICAL above)
- Processing input vs all recovery outputs (incl. residue) > **2.0%** -> `MASS_BALANCE`
- Document not uploaded within 48 h of its event -> `MISSING_EVIDENCE` (some later resolved by a late upload, which is present in EVIDENCE)
- Finding status, investigation outcome and recommendation status follow the finding's age (old ones closed, recent ones open)

**Stakeholder signal for analytics/ML** (deliberate, so the Random Forest has something to learn): Coromandel Carriers (org 7) loses material in transit far more often; Vasudha Patancheru (facility 6) has more mass-balance gaps and slower processing; Sri Lakshmi & Sons (org 3) misses documents more often. Risk scores are computed from point-in-time features (no look-ahead) and the feature snapshot is stored in `contributing_factors`. Model versions change rf-v1.0 -> v1.1 (Jun) -> v1.2 (Nov).

**Evidence integrity**: `EVIDENCE.sha256_hash` = SHA-256 of the Mongo document's `file_body` at upload. Recomputing it reproduces the stored hash for every row except the two `MISMATCH` rows, whose `file_body` was altered afterwards.

## Edge-case scenarios (`EWB-26-1001` onward)

| Code | Scenario | Batches | What to expect |
|---|---|---|---|
| SC01 | Happy path - every stage matches, full evidence, certified and claimed | EWB-26-1001 | No findings. All evidence integrity MATCH. Certificate FULLY_CLAIMED. Latest risk_score = 0.0000 (LOW boundary). |
| SC02 | Headline 30 kg discrepancy (500 -> 500 -> 470) | EWB-26-1002 | QUANTITY_MISMATCH HIGH on the RECEIVING event, difference -30.000; investigation IN_PROGRESS; risk history rises across three assessments. |
| SC03 | Discrepancy first appears at the TRANSPORTATION stage (800 -> 760 -> 760) | EWB-26-1003 | Where-Did-It-Go should point to TRANSPORTATION, not RECEIVING. Finding ESCALATED. |
| SC04 | Variance inside tolerance (1200 -> 1195.500, 0.375%) | EWB-26-1004 | Negative control: NO finding should be raised. |
| SC05 | Exactly at the 1.000% tolerance boundary (1000 -> 990) | EWB-26-1005 | Rule is "difference > 1%", so NO finding. Latest risk_score = 0.3500 -> MEDIUM (boundary of the view). |
| SC06 | Quantity GAIN - more received than shipped (+24 kg) | EWB-26-1006 | Verifier must use absolute difference; finding RESOLVED as tare error. |
| SC07 | Missing lifecycle stage - collection jumps straight to receiving | EWB-26-1007 | MISSING_EVENT MEDIUM, OPEN. Latest risk_score = 0.6500 -> HIGH (boundary). |
| SC08 | Receiving timestamp earlier than transport departure (AM/PM error) | EWB-26-1008 | TIMESTAMP_INCONSISTENCY, RESOLVED as DATA_ENTRY_ERROR; audit log carries old/new JSON. |
| SC09 | Future-dated event (processing on 2026-12-02) | EWB-26-1009 | TIMESTAMP_INCONSISTENCY LOW. Status logic must ignore events after NOW. |
| SC10 | Event recorded before the batch was created (late registration) | EWB-26-1010 | Finding DISMISSED - legitimate. |
| SC11 | Balanced split 500 -> 300 + 200 | EWB-26-1011, EWB-26-1012, EWB-26-1013 | Lineage sums match; parent status SPLIT; children have no COLLECTION events of their own. |
| SC12 | Split with unaccounted quantity 1000 -> 600 + 350 | EWB-26-1014, EWB-26-1015, EWB-26-1016 | INVALID_LINEAGE HIGH, -50.000. |
| SC13 | Merge of two batches from different collectors (249.4 + 179.8 -> 429.2) | EWB-26-1017, EWB-26-1018, EWB-26-1019 | Merged batch source_organization_id is the recycler (9) - it was created at the plant. Lineage balanced. |
| SC14 | Merge transfers more than the parent holds (320 of 300) | EWB-26-1020, EWB-26-1021, EWB-26-1022 | INVALID_LINEAGE CRITICAL, OPEN. |
| SC15 | Multi-level lineage: split, then one child merged with another batch | EWB-26-1023, EWB-26-1024, EWB-26-1025, EWB-26-1026, EWB-26-1027 | Recursive CTE from the grandchild must reach both original collected batches. |
| SC16 | Lineage cycle (A -> B -> A) | EWB-26-1028, EWB-26-1029 | Recursive lineage queries need a cycle guard. INVALID_LINEAGE HIGH. |
| SC17 | Mass-balance gap at processing (~60 kg unexplained) | EWB-26-1030 | MASS_BALANCE HIGH. |
| SC18 | Clean mass balance (0.5% process loss) | EWB-26-1031 | Negative control: NO MASS_BALANCE finding. |
| SC19 | Recovery exceeds input (impossible mass balance) | EWB-26-1032 | MASS_BALANCE CRITICAL, positive difference. |
| SC20 | One certificate claimed for two batches, total > certified quantity | EWB-26-1033, EWB-26-1034 | Both claims retained; second FLAGGED. DUPLICATE_CERTIFICATE_CLAIM + CERTIFICATE_OVERCLAIM. |
| SC21 | Exact duplicate claim row (double submit) | EWB-26-1035 | Duplicate retained with REJECTED status; finding DISMISSED. |
| SC22 | Claim against an expired certificate (issued before the data window) | EWB-26-1036 | INVALID_CERTIFICATE; cert issue_date 2025-06-10. |
| SC23 | Claim against a revoked certificate | EWB-26-1037 | INVALID_CERTIFICATE HIGH, ESCALATED. |
| SC24 | Same certificate number from two different issuers | EWB-26-1038, EWB-26-1039 | Allowed by UNIQUE(certificate_number, issuing_organization_id); flagged for review. |
| SC25 | One certificate covering two batches; claims sum EXACTLY to certified (1200 + 800 = 2000) | EWB-26-1040, EWB-26-1041 | Boundary: NO overclaim finding. Certificate FULLY_CLAIMED. |
| SC26 | Single claim exceeds certified quantity | EWB-26-1042 | CERTIFICATE_OVERCLAIM HIGH. |
| SC27 | Facility capacity exceeded across three batches in one month | EWB-26-1043, EWB-26-1044, EWB-26-1045 | Aggregate RECEIVING at facility 7 for Oct-2026 > 2000 kg. Finding on the batch that crossed the limit. |
| SC28 | Facility load EXACTLY at capacity (1200 + 800 = 2000 kg in Sep-2026) | EWB-26-1046, EWB-26-1047 | Boundary: NO capacity finding. |
| SC29 | Material category not authorized at the receiving facility (batteries at ITEW plant) | EWB-26-1048 | Two RECEIVING events (wrong facility, then right one) and an internal transfer with NULL vehicle by the recycler itself. |
| SC30 | Batch received at a facility after its authorization expired | EWB-26-1049, EWB-26-1050 | EWB-26-1049 (April) is valid; EWB-26-1050 (August) is not -> EXPIRED_AUTHORIZATION, batch ON_HOLD. |
| SC31 | Batch created by an active user of a SUSPENDED organization | EWB-26-1051 | SUSPENDED_STAKEHOLDER; user-created (source USER) recommendation. |
| SC32 | Evidence file modified after upload (SHA-256 mismatch) | EWB-26-1052 | Recompute sha256(file_body) from MongoDB != EVIDENCE.sha256_hash. integrity_status MISMATCH. CRITICAL. |
| SC33 | Receiving event with no supporting evidence | EWB-26-1053 | MISSING_EVIDENCE MEDIUM, recommendation PENDING. |
| SC34 | OCR value disagrees with recorded event; OCR misreads corrected by reviewer | EWB-26-1054 | Mongo: extracted_fields.quantity='4B5', reviewed_fields.quantity='485', corrections[] populated. |
| SC35 | OCR failed on a handwritten receipt - fields entered manually | EWB-26-1055 | ocr_status FAILED; Mongo ocr.reviewed_fields filled, extracted_fields empty. |
| SC36 | Evidence linked to the batch only (event_id NULL) | EWB-26-1056 | Two evidence rows with NULL event_id; PHOTO has ocr_status NOT_APPLICABLE. |
| SC37 | Same document re-used for two batches (identical SHA-256) | EWB-26-1057, EWB-26-1058 | GROUP BY sha256_hash HAVING COUNT(DISTINCT batch_id) > 1. |
| SC38 | Unit-of-measure inconsistency (UNITS vs KG) | EWB-26-1059 | Quantity comparisons must check unit first. |
| SC39 | Very small batch (0.850 kg) | EWB-26-1060 | Precision at 3 decimals end to end; certificate issued for 0.850 kg (no flooring below 1 kg). |
| SC40 | Very large batch moved on three trucks (18,500 kg CRT) | EWB-26-1061 | Several TRANSPORTATION/RECEIVING events per batch - verification must SUM by stage. Two partial claims. |
| SC41 | Three-decimal quantities (1234.567 -> 1233.982) | EWB-26-1062 | DECIMAL(12,3) round-trip; 0.047% difference, no finding. |
| SC42 | Two events with IDENTICAL timestamps (collection = transport) | EWB-26-1063 | Ordering rule must be <=, not <. No finding. |
| SC43 | Lifecycle crosses the year boundary (31-Dec 23:48 -> 01-Jan) | EWB-26-1064 | Monthly/annual reports must not drop or double count it. |
| SC44 | Transport record without a vehicle number; batch with zero evidence | EWB-26-1065 | INCOMPLETE_RECORD + MISSING_EVIDENCE; recommendation EXPIRED (older than 14 days, no action). |
| SC45 | Same vehicle in two places at overlapping times | EWB-26-1066, EWB-26-1067 | VEHICLE_CONFLICT HIGH. Latest risk_score = 0.8500 -> CRITICAL (boundary). |
| SC46 | Batch stalled in transit for ~40 days | EWB-26-1068 | Status IN_TRANSIT; high delay_probability; OVERDUE_STAGE. |
| SC47 | Received but not processed - predicted delay | EWB-26-1069 | delay_probability 0.91, predicted_delay_days > 0, risk MEDIUM: delay != fraud risk. |
| SC48 | Large shortfall (22%) - suspected diversion, batch ON_HOLD | EWB-26-1070 | CRITICAL; latest risk_score = 1.0000 (upper bound). |
| SC49 | False positives: one RESOLVED (calibration, root cause at COLLECTION), one DISMISSED | EWB-26-1071, EWB-26-1072 | root_cause_stage can differ from the stage where the mismatch appeared. Rejected recommendation. |
| SC50 | Investigation reassigned, closed inconclusive, then reopened | EWB-26-1073 | Three INVESTIGATION rows for one finding; first assignee is now inactive. |
| SC51 | Zero-quantity receiving (load rejected) and return trip | EWB-26-1074 | quantity = 0 allowed by CHECK (>= 0); batch REJECTED. |
| SC52 | Batch just created - no events, no evidence, no risk assessment yet | EWB-26-1075 | LEFT JOINs must handle NULLs. |
| SC53 | Clean Li-ion battery batch with BLACK_MASS and HAZARDOUS_RESIDUE outputs | EWB-26-1076 | Hazardous fractions; no findings. |

## Master-data edge cases

- Admin users with `organization_id` NULL (users 1, 2); an independent auditor with no organization (user 24)
- Inactive users: retired admin (2), auditor who left mid-year (21, still the first assignee in SC50), driver company that shut down (12)
- Active user of a SUSPENDED organization (user 7, UrbanBin) - used in SC31
- Two different people both named **Amit Kumar** (17 and 18), apostrophe (Meera D'Souza), diacritic (Zoë Fernandes), very long hyphenated name (22)
- User 22 was created recently and has never logged in (`last_login_at` NULL, phone NULL)
- Organization 17 (Kolkata) registered this month: no GSTIN, no phone, no users, facilities or batches
- Producers (13-15) have no users - their claims arrive through the system (AUDIT_LOG user_id NULL)
- Organization status INACTIVE (8) and SUSPENDED (4) with their facility suspended; facility 10 SUSPENDED with no events at all
- Facility 8 authorization expired 30-06-2026 (used in SC30); facility 7 has a very small capacity (2,000 kg/month)
- AUDIT_LOG includes 6 failed logins from an unfamiliar IP followed by ACCOUNT_LOCKED, a role change, deactivations, status changes, and a correction note with old/new JSON

## Notes

- Quantities are DECIMAL(12,3); batches in `UNITS` exist (SC38) so always compare units before quantities.
- `CERTIFICATE_CLAIM` has no unique constraint on purpose - duplicates are retained for investigation. `EPR_CERTIFICATE` is unique on (certificate_number, issuing_organization_id).
- A future-dated event exists (SC09); status logic in the generator ignores events after "now".
- Organization names, registration numbers, GSTINs, vehicle numbers and people are fictional.
