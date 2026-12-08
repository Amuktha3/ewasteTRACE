-- E-WasteTrace: queries that surface the seeded edge cases (MySQL 8 syntax; also runs on SQLite 3.44+)
-- Tolerances used by the generator: stage quantity 1.0 %, processing mass balance 2.0 %.

-- Q1. "Where Did It Go?" - stage totals per batch and the first stage where the quantity changes (try 'EWB-26-1002', 'EWB-26-1003')
WITH stage AS (
  SELECT e.batch_id, e.event_type,
         CASE e.event_type WHEN 'COLLECTION' THEN 1 WHEN 'TRANSPORTATION' THEN 2 WHEN 'RECEIVING' THEN 3 END AS seq,
         SUM(e.quantity) AS qty, MIN(e.event_timestamp) AS first_ts,
         GROUP_CONCAT(DISTINCT e.organization_id) AS orgs
  FROM LIFECYCLE_EVENT e JOIN BATCH b ON b.batch_id = e.batch_id AND e.unit = b.unit
  WHERE e.event_type IN ('COLLECTION','TRANSPORTATION','RECEIVING')
  GROUP BY e.batch_id, e.event_type),
diff AS (
  SELECT s.*, LAG(qty) OVER (PARTITION BY batch_id ORDER BY seq) AS prev_qty FROM stage s)
SELECT batch_id, event_type, prev_qty, qty, qty - prev_qty AS change_kg,
       ROUND((qty - prev_qty) / prev_qty * 100, 2) AS change_pct, orgs
FROM diff
WHERE prev_qty IS NOT NULL AND ABS(qty - prev_qty) / prev_qty > 0.01
ORDER BY batch_id, seq;

-- Q2. Full lineage of a batch (ancestors), with a cycle guard (try 'EWB-26-1027' and 'EWB-26-1028')
WITH RECURSIVE anc AS (
  SELECT r.child_batch_id AS start_id, r.parent_batch_id AS batch_id, r.relationship_type, r.transferred_quantity, 1 AS depth,
         CAST(CONCAT(',', r.child_batch_id, ',', r.parent_batch_id, ',') AS CHAR(2000)) AS path, 0 AS is_cycle
  FROM BATCH_RELATIONSHIP r WHERE r.child_batch_id = 'EWB-26-1027'
  UNION ALL
  SELECT a.start_id, r.parent_batch_id, r.relationship_type, r.transferred_quantity, a.depth + 1,
         CONCAT(a.path, r.parent_batch_id, ','),
         CASE WHEN INSTR(a.path, CONCAT(',', r.parent_batch_id, ',')) > 0 THEN 1 ELSE 0 END
  FROM anc a JOIN BATCH_RELATIONSHIP r ON r.child_batch_id = a.batch_id
  WHERE a.is_cycle = 0 AND a.depth < 10)
SELECT * FROM anc ORDER BY depth;

-- Q3. Split/merge balance: children received vs parent available
SELECT r.parent_batch_id, r.relationship_type, SUM(r.transferred_quantity) AS transferred,
       (SELECT SUM(e.quantity) FROM LIFECYCLE_EVENT e WHERE e.batch_id = r.parent_batch_id AND e.event_type = 'RECEIVING') AS parent_received
FROM BATCH_RELATIONSHIP r
GROUP BY r.parent_batch_id, r.relationship_type;

-- Q4. Processing mass balance (input vs all recovery outputs incl. residue)
SELECT p.batch_id, p.q_in, r.q_out, ROUND((p.q_in - r.q_out) / p.q_in * 100, 2) AS unexplained_pct
FROM (SELECT batch_id, SUM(quantity) AS q_in FROM LIFECYCLE_EVENT WHERE event_type = 'PROCESSING' GROUP BY batch_id) p
JOIN (SELECT batch_id, SUM(quantity) AS q_out FROM LIFECYCLE_EVENT WHERE event_type = 'RECOVERY' GROUP BY batch_id) r ON r.batch_id = p.batch_id
WHERE ABS(p.q_in - r.q_out) / p.q_in > 0.02
ORDER BY unexplained_pct DESC;

-- Q5. Facility capacity utilisation per month (SC27 over, SC28 exactly at 100 %)
SELECT f.facility_id, f.facility_name, SUBSTR(e.event_timestamp, 1, 7) AS month,
       SUM(e.quantity) AS received_kg, f.capacity_kg_per_month,
       ROUND(SUM(e.quantity) / f.capacity_kg_per_month * 100, 1) AS utilisation_pct
FROM LIFECYCLE_EVENT e JOIN FACILITY f ON f.facility_id = e.facility_id
WHERE e.event_type = 'RECEIVING' AND e.unit = 'KG'
GROUP BY f.facility_id, f.facility_name, SUBSTR(e.event_timestamp, 1, 7), f.capacity_kg_per_month
HAVING SUM(e.quantity) >= 0.9 * f.capacity_kg_per_month
ORDER BY utilisation_pct DESC;

-- Q6. Material category not authorized / facility authorization expired at the time of receiving
SELECT e.batch_id, e.event_timestamp, b.material_category, f.facility_name, f.authorized_material_category, f.authorization_valid_until
FROM LIFECYCLE_EVENT e JOIN BATCH b ON b.batch_id = e.batch_id JOIN FACILITY f ON f.facility_id = e.facility_id
WHERE e.event_type = 'RECEIVING' AND e.quantity > 0
  AND (b.material_category <> f.authorized_material_category OR DATE(e.event_timestamp) > f.authorization_valid_until);

-- Q7. Certificates: over-claimed, claimed more than once, or claimed while expired/revoked
SELECT c.certificate_id, c.certificate_number, c.issuing_organization_id, c.status, c.certified_quantity,
       COUNT(cl.claim_id) AS n_claims, COUNT(DISTINCT cl.batch_id) AS n_batches,
       SUM(CASE WHEN cl.claim_status <> 'REJECTED' THEN cl.claimed_quantity ELSE 0 END) AS live_claimed
FROM EPR_CERTIFICATE c JOIN CERTIFICATE_CLAIM cl ON cl.certificate_id = c.certificate_id
GROUP BY c.certificate_id, c.certificate_number, c.issuing_organization_id, c.status, c.certified_quantity
HAVING live_claimed > c.certified_quantity OR COUNT(cl.claim_id) > COUNT(DISTINCT cl.batch_id)
    OR c.status IN ('EXPIRED','REVOKED');

-- Q8. Certificate numbers reused by different issuers
SELECT certificate_number, COUNT(DISTINCT issuing_organization_id) AS issuers
FROM EPR_CERTIFICATE GROUP BY certificate_number HAVING COUNT(DISTINCT issuing_organization_id) > 1;

-- Q9. Evidence: same file on several batches, failed integrity, and receiving events with no evidence
SELECT sha256_hash, COUNT(*) AS copies, GROUP_CONCAT(batch_id) AS batches FROM EVIDENCE
GROUP BY sha256_hash HAVING COUNT(DISTINCT batch_id) > 1;
SELECT evidence_id, batch_id, document_type, integrity_status, last_verified_at FROM EVIDENCE WHERE integrity_status = 'MISMATCH';
SELECT e.batch_id, e.event_id, e.event_timestamp FROM LIFECYCLE_EVENT e
WHERE e.event_type = 'RECEIVING' AND NOT EXISTS (SELECT 1 FROM EVIDENCE v WHERE v.event_id = e.event_id);

-- Q10. Timestamp problems: receiving before transport, events in the future, events before batch creation
SELECT r.batch_id, t.event_timestamp AS transport_ts, r.event_timestamp AS receiving_ts
FROM LIFECYCLE_EVENT r JOIN LIFECYCLE_EVENT t ON t.batch_id = r.batch_id AND t.event_type = 'TRANSPORTATION'
WHERE r.event_type = 'RECEIVING' AND r.event_timestamp < t.event_timestamp AND r.facility_id = t.facility_id;
SELECT batch_id, event_type, event_timestamp, recorded_at FROM LIFECYCLE_EVENT WHERE event_timestamp > recorded_at;
SELECT e.batch_id, e.event_type, e.event_timestamp, b.created_at FROM LIFECYCLE_EVENT e JOIN BATCH b ON b.batch_id = e.batch_id
WHERE e.event_timestamp < b.created_at AND TIMESTAMPDIFF(HOUR, e.event_timestamp, b.created_at) > 12;  -- SQLite: (julianday(b.created_at)-julianday(e.event_timestamp))*24 > 12

-- Q11. Vehicle used on overlapping trips
WITH trips AS (
  SELECT t.batch_id, t.vehicle_number, t.event_timestamp AS dep,
         (SELECT MIN(r.event_timestamp) FROM LIFECYCLE_EVENT r WHERE r.batch_id = t.batch_id AND r.event_type = 'RECEIVING'
            AND r.event_timestamp >= t.event_timestamp) AS arr
  FROM LIFECYCLE_EVENT t WHERE t.event_type = 'TRANSPORTATION' AND t.vehicle_number IS NOT NULL)
SELECT a.vehicle_number, a.batch_id, a.dep, a.arr, b.batch_id AS other_batch, b.dep AS other_dep
FROM trips a JOIN trips b ON a.vehicle_number = b.vehicle_number AND a.batch_id < b.batch_id
WHERE a.dep < b.arr AND b.dep < a.arr;

-- Q12. Unit mismatch between a batch and its events
SELECT e.batch_id, b.unit AS batch_unit, e.event_type, e.unit AS event_unit, e.quantity
FROM LIFECYCLE_EVENT e JOIN BATCH b ON b.batch_id = e.batch_id
WHERE e.unit <> b.unit AND e.event_type IN ('COLLECTION','TRANSPORTATION','RECEIVING');

-- Q13. Latest risk per batch with derived category (view v_risk_assessment)
SELECT v.batch_id, v.risk_score, v.risk_category, v.delay_probability, v.predicted_delay_days, v.model_version, v.assessed_at
FROM v_risk_assessment v
WHERE v.assessed_at = (SELECT MAX(x.assessed_at) FROM RISK_ASSESSMENT x WHERE x.batch_id = v.batch_id)
ORDER BY v.risk_score DESC LIMIT 25;

-- Q14. Stakeholder history: share of a transporter's batches with a quantity finding
SELECT o.organization_id, o.org_name, COUNT(DISTINCT t.batch_id) AS batches,
       COUNT(DISTINCT CASE WHEN f.finding_id IS NOT NULL THEN t.batch_id END) AS batches_with_qty_finding,
       ROUND(COUNT(DISTINCT CASE WHEN f.finding_id IS NOT NULL THEN t.batch_id END) * 100.0 / COUNT(DISTINCT t.batch_id), 1) AS pct
FROM LIFECYCLE_EVENT t JOIN ORGANIZATION o ON o.organization_id = t.organization_id
LEFT JOIN RECONCILIATION_FINDING f ON f.batch_id = t.batch_id AND f.finding_type = 'QUANTITY_MISMATCH'
WHERE t.event_type = 'TRANSPORTATION' AND o.org_type = 'TRANSPORTER'
GROUP BY o.organization_id, o.org_name ORDER BY pct DESC;

-- Q15. Batches with no events / no risk assessment yet (SC52) and stalled batches (SC46, SC47)
SELECT b.batch_id, b.status, b.created_at FROM BATCH b
WHERE NOT EXISTS (SELECT 1 FROM LIFECYCLE_EVENT e WHERE e.batch_id = b.batch_id)
   OR NOT EXISTS (SELECT 1 FROM RISK_ASSESSMENT r WHERE r.batch_id = b.batch_id);
SELECT b.batch_id, b.status, MAX(e.event_timestamp) AS last_event, b.expected_processing_days
FROM BATCH b JOIN LIFECYCLE_EVENT e ON e.batch_id = b.batch_id
WHERE b.status IN ('IN_TRANSIT','RECEIVED') GROUP BY b.batch_id, b.status, b.expected_processing_days
HAVING MAX(e.event_timestamp) < '2026-10-20';

-- Q16. Users who can still act for suspended/inactive organizations
SELECT u.user_id, u.full_name, u.is_active, o.org_name, o.status FROM `USER` u JOIN ORGANIZATION o ON o.organization_id = u.organization_id
WHERE u.is_active = 1 AND o.status <> 'ACTIVE';
