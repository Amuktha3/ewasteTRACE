"""ANALYZE module: dashboard aggregates and named SQL reports."""
from collections import defaultdict

from ..audit import now
from ..db import parse_json

ACTIVE_EXCLUDE = ('CERTIFIED', 'REJECTED', 'CLOSED', 'SPLIT', 'MERGED')

LATEST_RISK = ('SELECT r.batch_id, r.risk_score, r.delay_probability, r.predicted_delay_days, r.model_version, r.assessed_at, '
               'b.status, b.material_category, b.initial_quantity, b.unit, '
               "CASE WHEN r.risk_score >= 0.85 THEN 'CRITICAL' WHEN r.risk_score >= 0.65 THEN 'HIGH' "
               "WHEN r.risk_score >= 0.35 THEN 'MEDIUM' ELSE 'LOW' END AS risk_category "
               'FROM RISK_ASSESSMENT r JOIN (SELECT batch_id, MAX(assessment_id) AS mid FROM RISK_ASSESSMENT GROUP BY batch_id) x '
               'ON x.mid = r.assessment_id JOIN BATCH b ON b.batch_id = r.batch_id ')


def dashboard(db):
    k = db.one(
        "SELECT COUNT(*) AS batches, "
        "SUM(CASE WHEN status NOT IN ('CERTIFIED','REJECTED','CLOSED','SPLIT','MERGED') THEN 1 ELSE 0 END) AS active_batches, "
        "SUM(CASE WHEN status IN ('UNDER_INVESTIGATION','ON_HOLD') THEN 1 ELSE 0 END) AS held_batches FROM BATCH")
    q = {r['event_type']: r['qty'] for r in db.all(
        "SELECT event_type, SUM(quantity) AS qty FROM LIFECYCLE_EVENT WHERE unit = 'KG' GROUP BY event_type")}
    f = db.one("SELECT SUM(CASE WHEN status IN ('OPEN','UNDER_INVESTIGATION','ESCALATED') THEN 1 ELSE 0 END) AS open_findings, "
               "SUM(CASE WHEN status IN ('OPEN','UNDER_INVESTIGATION','ESCALATED') AND severity IN ('HIGH','CRITICAL') THEN 1 ELSE 0 END) AS open_high, "
               "COUNT(*) AS total_findings FROM RECONCILIATION_FINDING")
    e = db.one("SELECT COUNT(*) AS evidence, SUM(CASE WHEN integrity_status = 'MISMATCH' THEN 1 ELSE 0 END) AS integrity_failures, "
               "SUM(CASE WHEN ocr_status IN ('PENDING','EXTRACTED') THEN 1 ELSE 0 END) AS awaiting_review FROM EVIDENCE")
    inv = db.scalar("SELECT COUNT(*) FROM INVESTIGATION WHERE status IN ('ASSIGNED','IN_PROGRESS','AWAITING_EVIDENCE')")
    cert = db.one("SELECT COUNT(*) AS certificates, SUM(certified_quantity) AS certified_kg FROM EPR_CERTIFICATE")
    kpis = {**k, **f, **e, 'open_investigations': inv, **cert,
            'collected_kg': q.get('COLLECTION', 0), 'received_kg': q.get('RECEIVING', 0),
            'processed_kg': q.get('PROCESSING', 0), 'recovered_kg': q.get('RECOVERY', 0)}
    kpis = {a: (b or 0) for a, b in kpis.items()}

    monthly = defaultdict(lambda: {'collected_kg': 0, 'processed_kg': 0, 'batches': 0})
    for r in db.all("SELECT SUBSTR(event_timestamp, 1, 7) AS month, event_type, SUM(quantity) AS qty, COUNT(DISTINCT batch_id) AS n "
                    "FROM LIFECYCLE_EVENT WHERE unit = 'KG' AND event_type IN ('COLLECTION','PROCESSING') "
                    "GROUP BY SUBSTR(event_timestamp, 1, 7), event_type"):
        m = str(r['month'])[:7]
        if r['event_type'] == 'COLLECTION':
            monthly[m]['collected_kg'] = round(r['qty'], 1)
            monthly[m]['batches'] = r['n']
        else:
            monthly[m]['processed_kg'] = round(r['qty'], 1)
    monthly = [{'month': m, **v} for m, v in sorted(monthly.items()) if m <= now().strftime('%Y-%m')]

    by_type = db.all("SELECT finding_type, "
                     "SUM(CASE WHEN status IN ('OPEN','UNDER_INVESTIGATION','ESCALATED') THEN 1 ELSE 0 END) AS open_count, "
                     "SUM(CASE WHEN status IN ('RESOLVED','DISMISSED') THEN 1 ELSE 0 END) AS closed_count "
                     "FROM RECONCILIATION_FINDING GROUP BY finding_type ORDER BY COUNT(*) DESC")
    severity = db.all("SELECT severity, COUNT(*) AS n FROM RECONCILIATION_FINDING "
                      "WHERE status IN ('OPEN','UNDER_INVESTIGATION','ESCALATED') GROUP BY severity")
    status = db.all('SELECT status, COUNT(*) AS n FROM BATCH GROUP BY status ORDER BY COUNT(*) DESC')

    month = db.scalar("SELECT MAX(SUBSTR(event_timestamp, 1, 7)) FROM LIFECYCLE_EVENT WHERE event_type = 'RECEIVING' "
                      "AND event_timestamp <= %s", (now(),))
    month = str(month)[:7] if month else now().strftime('%Y-%m')
    util = db.all("SELECT f.facility_id, f.facility_name, f.capacity_kg_per_month, f.authorized_material_category, "
                  "COALESCE(SUM(CASE WHEN SUBSTR(e.event_timestamp, 1, 7) = %s THEN e.quantity END), 0) AS received_kg "
                  "FROM FACILITY f LEFT JOIN LIFECYCLE_EVENT e ON e.facility_id = f.facility_id AND e.event_type = 'RECEIVING' "
                  "AND e.unit = 'KG' WHERE f.facility_type IN ('RECYCLING','DISMANTLING') "
                  "GROUP BY f.facility_id, f.facility_name, f.capacity_kg_per_month, f.authorized_material_category "
                  "ORDER BY f.facility_id", (month,))
    for u in util:
        u['utilisation_pct'] = round(u['received_kg'] / u['capacity_kg_per_month'] * 100, 1)

    # transporter performance: transport-leg loss per batch
    legs = defaultdict(lambda: {'tr': 0.0, 'rec': 0.0, 'org': None, 'fac': None})
    for r in db.all("SELECT e.batch_id, e.event_type, e.organization_id, e.facility_id, e.quantity FROM LIFECYCLE_EVENT e "
                    "JOIN BATCH b ON b.batch_id = e.batch_id AND b.unit = e.unit "
                    "WHERE e.event_type IN ('TRANSPORTATION','RECEIVING') ORDER BY e.event_timestamp, e.event_id"):
        L = legs[r['batch_id']]
        if r['event_type'] == 'TRANSPORTATION' and L['org'] is None:
            L['org'], L['fac'] = r['organization_id'], r['facility_id']
        if r['event_type'] == 'TRANSPORTATION' and r['facility_id'] == L['fac']:
            L['tr'] += r['quantity']
        if r['event_type'] == 'RECEIVING' and r['facility_id'] == L['fac']:
            L['rec'] += r['quantity']
    orgs = {o['organization_id']: o['org_name'] for o in db.all("SELECT organization_id, org_name FROM ORGANIZATION WHERE org_type = 'TRANSPORTER'")}
    perf = defaultdict(lambda: {'batches': 0, 'with_loss': 0, 'moved_kg': 0.0, 'lost_kg': 0.0})
    for L in legs.values():
        if L['org'] in orgs and L['tr'] > 0 and L['rec'] > 0:
            p = perf[L['org']]
            p['batches'] += 1
            p['moved_kg'] += L['tr']
            p['lost_kg'] += max(L['tr'] - L['rec'], 0)
            p['with_loss'] += int((L['tr'] - L['rec']) / L['tr'] > 0.01)
    transporters = [{'organization_id': o, 'org_name': orgs[o], **v, 'moved_kg': round(v['moved_kg'], 1),
                     'lost_kg': round(v['lost_kg'], 1), 'loss_rate_pct': round(v['with_loss'] / v['batches'] * 100, 1)}
                    for o, v in perf.items()]
    transporters.sort(key=lambda x: -x['loss_rate_pct'])

    top_risk = db.all(LATEST_RISK + "WHERE b.status NOT IN ('CERTIFIED','REJECTED','CLOSED','SPLIT','MERGED') "
                      'ORDER BY r.risk_score DESC, r.delay_probability DESC LIMIT 10')
    risk_mix = db.all("SELECT risk_category, COUNT(*) AS n FROM (" + LATEST_RISK +
                      "WHERE b.status NOT IN ('CERTIFIED','REJECTED','CLOSED','SPLIT','MERGED')) t GROUP BY risk_category")
    fractions = db.all("SELECT output_fraction, SUM(quantity) AS kg FROM LIFECYCLE_EVENT WHERE event_type = 'RECOVERY' "
                       'GROUP BY output_fraction ORDER BY SUM(quantity) DESC')
    return {'kpis': kpis, 'stage_flow': [{'stage': s, 'kg': round(q.get(s, 0), 1)} for s in
                                         ('COLLECTION', 'TRANSPORTATION', 'RECEIVING', 'PROCESSING', 'RECOVERY')],
            'monthly': monthly, 'findings_by_type': by_type, 'open_by_severity': severity, 'batch_status': status,
            'facility_utilisation': {'month': month, 'facilities': util}, 'transporters': transporters,
            'top_risk': top_risk, 'risk_mix': risk_mix, 'recovered_fractions': fractions}


REPORTS = {
    'stage_discrepancies': ('Where did it go - stage quantity changes > 1%', 'Investigate', """
        SELECT s.batch_id, s.event_type AS stage, s.prev_qty, s.qty, ROUND(s.qty - s.prev_qty, 3) AS change_qty,
               ROUND((s.qty - s.prev_qty) / s.prev_qty * 100, 2) AS change_pct
        FROM (SELECT t.*, LAG(t.qty) OVER (PARTITION BY t.batch_id ORDER BY t.seq) AS prev_qty
              FROM (SELECT e.batch_id, e.event_type,
                           CASE e.event_type WHEN 'COLLECTION' THEN 1 WHEN 'TRANSPORTATION' THEN 2 ELSE 3 END AS seq,
                           SUM(e.quantity) AS qty
                    FROM LIFECYCLE_EVENT e JOIN BATCH b ON b.batch_id = e.batch_id AND b.unit = e.unit
                    WHERE e.event_type IN ('COLLECTION','TRANSPORTATION','RECEIVING')
                    GROUP BY e.batch_id, e.event_type) t) s
        WHERE s.prev_qty IS NOT NULL AND ABS(s.qty - s.prev_qty) / s.prev_qty > 0.01
        ORDER BY ABS(s.qty - s.prev_qty) / s.prev_qty DESC"""),
    'mass_balance': ('Processing mass balance gaps > 2%', 'Verify', """
        SELECT p.batch_id, p.q_in AS processed_kg, r.q_out AS recovered_kg, ROUND(p.q_in - r.q_out, 3) AS gap_kg,
               ROUND((p.q_in - r.q_out) / p.q_in * 100, 2) AS gap_pct
        FROM (SELECT batch_id, SUM(quantity) AS q_in FROM LIFECYCLE_EVENT WHERE event_type = 'PROCESSING' GROUP BY batch_id) p
        JOIN (SELECT batch_id, SUM(quantity) AS q_out FROM LIFECYCLE_EVENT WHERE event_type = 'RECOVERY' GROUP BY batch_id) r
          ON r.batch_id = p.batch_id
        WHERE ABS(p.q_in - r.q_out) / p.q_in > 0.02 ORDER BY gap_pct DESC"""),
    'capacity': ('Facility capacity utilisation by month (>= 80%)', 'Verify', """
        SELECT f.facility_name, SUBSTR(e.event_timestamp, 1, 7) AS month, ROUND(SUM(e.quantity), 1) AS received_kg,
               f.capacity_kg_per_month, ROUND(SUM(e.quantity) / f.capacity_kg_per_month * 100, 1) AS utilisation_pct
        FROM LIFECYCLE_EVENT e JOIN FACILITY f ON f.facility_id = e.facility_id
        WHERE e.event_type = 'RECEIVING' AND e.unit = 'KG'
        GROUP BY f.facility_name, SUBSTR(e.event_timestamp, 1, 7), f.capacity_kg_per_month
        HAVING SUM(e.quantity) >= 0.8 * f.capacity_kg_per_month ORDER BY utilisation_pct DESC"""),
    'facility_authorization': ('Receipts outside facility authorization (category or validity)', 'Verify', """
        SELECT e.batch_id, e.event_timestamp, b.material_category, f.facility_name, f.authorized_material_category,
               f.authorization_valid_until
        FROM LIFECYCLE_EVENT e JOIN BATCH b ON b.batch_id = e.batch_id JOIN FACILITY f ON f.facility_id = e.facility_id
        WHERE e.event_type = 'RECEIVING' AND e.quantity > 0
          AND (b.material_category <> f.authorized_material_category OR e.event_timestamp > f.authorization_valid_until)"""),
    'certificate_claims': ('EPR certificates over-claimed, re-claimed, expired or revoked', 'Verify', """
        SELECT c.certificate_number, o.org_name AS issuer, c.status, c.certified_quantity, COUNT(cl.claim_id) AS claims,
               COUNT(DISTINCT cl.batch_id) AS batches,
               SUM(CASE WHEN cl.claim_status <> 'REJECTED' THEN cl.claimed_quantity ELSE 0 END) AS live_claimed_kg
        FROM EPR_CERTIFICATE c JOIN CERTIFICATE_CLAIM cl ON cl.certificate_id = c.certificate_id
        JOIN ORGANIZATION o ON o.organization_id = c.issuing_organization_id
        GROUP BY c.certificate_id, c.certificate_number, o.org_name, c.status, c.certified_quantity
        HAVING SUM(CASE WHEN cl.claim_status <> 'REJECTED' THEN cl.claimed_quantity ELSE 0 END) > c.certified_quantity
            OR COUNT(cl.claim_id) > COUNT(DISTINCT cl.batch_id) OR c.status IN ('EXPIRED','REVOKED')"""),
    'certificate_summary': ('EPR certificate claim summary by producer', 'Analyze', """
        SELECT p.org_name AS producer, COUNT(DISTINCT c.certificate_id) AS certificates,
               ROUND(SUM(c.certified_quantity), 1) AS certified_kg,
               SUM(CASE WHEN c.status = 'FULLY_CLAIMED' THEN 1 ELSE 0 END) AS fully_claimed
        FROM EPR_CERTIFICATE c JOIN ORGANIZATION p ON p.organization_id = c.producer_organization_id
        GROUP BY p.org_name ORDER BY certified_kg DESC"""),
    'duplicate_evidence': ('Same document attached to more than one batch', 'Verify', """
        SELECT sha256_hash, COUNT(*) AS copies, COUNT(DISTINCT batch_id) AS batches, MIN(batch_id) AS first_batch,
               MAX(batch_id) AS last_batch
        FROM EVIDENCE GROUP BY sha256_hash HAVING COUNT(DISTINCT batch_id) > 1"""),
    'integrity_failures': ('Evidence files whose SHA-256 no longer matches', 'Verify', """
        SELECT v.evidence_id, v.batch_id, v.document_type, v.file_name, v.sha256_hash, v.last_verified_at
        FROM EVIDENCE v WHERE v.integrity_status = 'MISMATCH'"""),
    'missing_evidence': ('Collection / transport / receiving events with no document', 'Verify', """
        SELECT e.batch_id, e.event_id, e.event_type, e.event_timestamp, o.org_name
        FROM LIFECYCLE_EVENT e JOIN ORGANIZATION o ON o.organization_id = e.organization_id
        WHERE e.event_type IN ('COLLECTION','TRANSPORTATION','RECEIVING')
          AND NOT EXISTS (SELECT 1 FROM EVIDENCE v WHERE v.event_id = e.event_id) ORDER BY e.event_timestamp DESC"""),
    'transporter_history': ('Stakeholder history - transporters', 'Analyze', """
        SELECT o.org_name, COUNT(DISTINCT t.batch_id) AS batches,
               COUNT(DISTINCT CASE WHEN f.finding_id IS NOT NULL THEN t.batch_id END) AS batches_with_qty_finding,
               ROUND(COUNT(DISTINCT CASE WHEN f.finding_id IS NOT NULL THEN t.batch_id END) * 100.0 / COUNT(DISTINCT t.batch_id), 1) AS pct
        FROM LIFECYCLE_EVENT t JOIN ORGANIZATION o ON o.organization_id = t.organization_id
        LEFT JOIN RECONCILIATION_FINDING f ON f.batch_id = t.batch_id AND f.finding_type = 'QUANTITY_MISMATCH' AND f.status <> 'DISMISSED'
        WHERE t.event_type = 'TRANSPORTATION' AND o.org_type = 'TRANSPORTER'
        GROUP BY o.org_name ORDER BY pct DESC"""),
    'stakeholder_findings': ('Open findings by organization involved', 'Analyze', """
        SELECT o.org_name, o.org_type, COUNT(DISTINCT f.finding_id) AS open_findings,
               SUM(CASE WHEN f.severity IN ('HIGH','CRITICAL') THEN 1 ELSE 0 END) AS high_or_critical
        FROM RECONCILIATION_FINDING f JOIN LIFECYCLE_EVENT e ON e.event_id = f.event_id
        JOIN ORGANIZATION o ON o.organization_id = e.organization_id
        WHERE f.status IN ('OPEN','UNDER_INVESTIGATION','ESCALATED')
        GROUP BY o.org_name, o.org_type ORDER BY open_findings DESC"""),
    'latest_risk': ('Latest risk score per active batch', 'Predict', LATEST_RISK +
                    "WHERE b.status NOT IN ('CERTIFIED','REJECTED','CLOSED','SPLIT','MERGED') ORDER BY r.risk_score DESC"),
    'stalled': ('Batches stalled in transit or awaiting processing', 'Track', """
        SELECT b.batch_id, b.status, b.material_category, MAX(e.event_timestamp) AS last_event, b.expected_processing_days
        FROM BATCH b JOIN LIFECYCLE_EVENT e ON e.batch_id = b.batch_id
        WHERE b.status IN ('COLLECTED','IN_TRANSIT','RECEIVED','UNDER_INVESTIGATION','ON_HOLD')
        GROUP BY b.batch_id, b.status, b.material_category, b.expected_processing_days ORDER BY last_event"""),
    'recovered_materials': ('Recovered material by fraction and facility', 'Analyze', """
        SELECT f.facility_name, e.output_fraction, ROUND(SUM(e.quantity), 1) AS kg, COUNT(DISTINCT e.batch_id) AS batches
        FROM LIFECYCLE_EVENT e JOIN FACILITY f ON f.facility_id = e.facility_id
        WHERE e.event_type = 'RECOVERY' GROUP BY f.facility_name, e.output_fraction ORDER BY f.facility_name, kg DESC"""),
    'investigations': ('Investigation outcomes', 'Investigate', """
        SELECT COALESCE(i.outcome, '(open)') AS outcome, i.status, COUNT(*) AS investigations
        FROM INVESTIGATION i GROUP BY COALESCE(i.outcome, '(open)'), i.status ORDER BY investigations DESC"""),
    'recommendations': ('Recommendations and corrective-action status', 'Recommend', """
        SELECT recommendation_type, status, COUNT(*) AS n FROM RECOMMENDATION
        GROUP BY recommendation_type, status ORDER BY recommendation_type, status"""),
    'inactive_org_users': ('Active users whose organization is not active', 'Security', """
        SELECT u.user_id, u.full_name, u.email, o.org_name, o.status AS org_status FROM `USER` u
        JOIN ORGANIZATION o ON o.organization_id = u.organization_id WHERE u.is_active = 1 AND o.status <> 'ACTIVE'"""),
    'failed_logins': ('Failed logins and lockouts', 'Security', """
        SELECT logged_at, action, entity_id AS user_id, ip_address FROM AUDIT_LOG
        WHERE action IN ('LOGIN_FAILED','ACCOUNT_LOCKED') ORDER BY logged_at DESC"""),
}


def run_report(db, key, limit=500):
    title, module, sql = REPORTS[key]
    rows = db.all(sql)
    return {'key': key, 'title': title, 'module': module, 'columns': list(rows[0].keys()) if rows else [],
            'rows': rows[:limit], 'total_rows': len(rows), 'sql': ' '.join(sql.split())}


def risk_history(db, bid):
    rows = db.all('SELECT * FROM RISK_ASSESSMENT WHERE batch_id = %s ORDER BY assessed_at, assessment_id', (bid,))
    for r in rows:
        r['contributing_factors'] = parse_json(r['contributing_factors'])
    return rows
