"""INVESTIGATE module: the "Where Did It Go?" trace and batch lineage."""
from collections import defaultdict

from .. import config

STAGES = ['COLLECTION', 'TRANSPORTATION', 'RECEIVING', 'PROCESSING', 'RECOVERY', 'CERTIFICATION']
DOC_FIELDS_STAGE = {'COLLECTION_RECEIPT', 'TRANSPORT_MANIFEST', 'E_WAY_BILL', 'WEIGHBRIDGE_SLIP', 'RECEIVING_REPORT'}


def lineage(db, bid, max_depth=10):
    """Ancestors and descendants of a batch (breadth-first, cycle safe)."""
    nodes, edges, seen_edges = {}, [], set()
    frontier, depth = [bid], 0
    visited = {bid}
    while frontier and depth < max_depth:
        ph = ','.join(['%s'] * len(frontier))
        rels = db.all(f'SELECT * FROM BATCH_RELATIONSHIP WHERE parent_batch_id IN ({ph}) OR child_batch_id IN ({ph})',
                      frontier + frontier)
        nxt = []
        for r in rels:
            if r['relationship_id'] not in seen_edges:
                seen_edges.add(r['relationship_id'])
                edges.append({k: r[k] for k in ('relationship_id', 'parent_batch_id', 'child_batch_id', 'relationship_type',
                                                'transferred_quantity', 'relationship_date')})
            for x in (r['parent_batch_id'], r['child_batch_id']):
                if x not in visited:
                    visited.add(x)
                    nxt.append(x)
        frontier, depth = nxt, depth + 1
    if visited:
        ph = ','.join(['%s'] * len(visited))
        for b in db.all(f'SELECT batch_id, material_category, description, initial_quantity, unit, status, source_organization_id '
                        f'FROM BATCH WHERE batch_id IN ({ph})', list(visited)):
            nodes[b['batch_id']] = b
    parents = defaultdict(set)
    for e in edges:
        parents[e['child_batch_id']].add(e['parent_batch_id'])
    cycle = False
    for e in edges:  # simple cycle detection: an edge whose reverse path exists
        stack, seen = [e['parent_batch_id']], set()
        while stack:
            n = stack.pop()
            if n == e['child_batch_id']:
                cycle = True
                break
            if n in seen:
                continue
            seen.add(n)
            stack.extend(parents[n])
        if cycle:
            break
    return {'root': bid, 'nodes': list(nodes.values()), 'edges': edges, 'has_cycle': cycle}


def where_did_it_go(db, store, bid):
    b = db.one('SELECT b.*, o.org_name AS source_org FROM BATCH b JOIN ORGANIZATION o '
               'ON o.organization_id = b.source_organization_id WHERE b.batch_id = %s', (bid,))
    if not b:
        return None
    evs = db.all('SELECT e.*, o.org_name, o.org_type, f.facility_name FROM LIFECYCLE_EVENT e '
                 'JOIN ORGANIZATION o ON o.organization_id = e.organization_id '
                 'LEFT JOIN FACILITY f ON f.facility_id = e.facility_id '
                 'WHERE e.batch_id = %s ORDER BY e.event_timestamp, e.event_id', (bid,))
    evid = db.all('SELECT * FROM EVIDENCE WHERE batch_id = %s ORDER BY evidence_id', (bid,))
    ev_by_event = defaultdict(list)
    for x in evid:
        doc_qty = None
        if store is not None and x['document_type'] in DOC_FIELDS_STAGE:
            doc = store.get(x['mongo_document_id']) or {}
            rev = ((doc.get('ocr') or {}).get('reviewed_fields') or {})
            doc_qty = rev.get('quantity')
        ev_by_event[x['event_id']].append({'evidence_id': x['evidence_id'], 'document_type': x['document_type'],
                                           'sha256_hash': x['sha256_hash'], 'integrity_status': x['integrity_status'],
                                           'ocr_status': x['ocr_status'], 'document_quantity': doc_qty})
    stages = []
    for st in STAGES:
        se = [e for e in evs if e['event_type'] == st]
        if not se:
            stages.append({'stage': st, 'present': False})
            continue
        same_unit = [e for e in se if e['unit'] == b['unit']] if st != 'RECOVERY' else se
        stages.append({
            'stage': st, 'present': True, 'events': len(se),
            'quantity': round(sum(e['quantity'] for e in same_unit), 3),
            'unit': b['unit'] if st not in ('RECOVERY', 'CERTIFICATION') else 'KG',
            'organizations': sorted({e['org_name'] for e in se}),
            'facilities': sorted({e['facility_name'] for e in se if e['facility_name']}),
            'vehicles': sorted({e['vehicle_number'] for e in se if e['vehicle_number']}),
            'first_at': se[0]['event_timestamp'], 'last_at': se[-1]['event_timestamp'],
            'unit_mismatch': any(e['unit'] != b['unit'] for e in se if st not in ('RECOVERY', 'CERTIFICATION')),
            'evidence': [d for e in se for d in ev_by_event.get(e['event_id'], [])],
            'fractions': {e['output_fraction']: e['quantity'] for e in se if e['output_fraction']} if st == 'RECOVERY' else None,
        })
    flow = [s for s in stages if s['present'] and s['stage'] in ('COLLECTION', 'TRANSPORTATION', 'RECEIVING', 'PROCESSING')]
    tol = config.QTY_TOLERANCE_PCT
    first_change, prev = None, None
    for s in flow:
        if prev is not None and prev['quantity'] > 0:
            s['change'] = round(s['quantity'] - prev['quantity'], 3)
            s['change_pct'] = round(s['change'] / prev['quantity'] * 100, 2)
            s['beyond_tolerance'] = abs(s['change_pct']) > tol
            if s['beyond_tolerance'] and first_change is None:
                first_change = {'from_stage': prev['stage'], 'to_stage': s['stage'], 'change': s['change'],
                                'change_pct': s['change_pct'], 'handed_over_by': prev['organizations'],
                                'recorded_by': s['organizations']}
        prev = s
    proc = next((s for s in stages if s['stage'] == 'PROCESSING' and s['present']), None)
    recov = next((s for s in stages if s['stage'] == 'RECOVERY' and s['present']), None)
    mass = None
    if proc and recov and proc['quantity'] > 0:
        gap = round(proc['quantity'] - recov['quantity'], 3)
        mass = {'input': proc['quantity'], 'output': recov['quantity'], 'gap': gap,
                'gap_pct': round(gap / proc['quantity'] * 100, 2)}

    involved = sorted({e['organization_id'] for e in evs})
    history = []
    for oid in involved:
        row = db.one(
            "SELECT o.organization_id, o.org_name, o.org_type, COUNT(DISTINCT e.batch_id) AS batches_handled, "
            "COUNT(DISTINCT CASE WHEN f.finding_id IS NOT NULL THEN e.batch_id END) AS batches_with_findings "
            "FROM ORGANIZATION o JOIN LIFECYCLE_EVENT e ON e.organization_id = o.organization_id "
            "LEFT JOIN RECONCILIATION_FINDING f ON f.batch_id = e.batch_id AND f.status <> 'DISMISSED' "
            "AND f.finding_type IN ('QUANTITY_MISMATCH','MASS_BALANCE','EVIDENCE_HASH_MISMATCH') AND f.batch_id <> %s "
            "WHERE o.organization_id = %s GROUP BY o.organization_id, o.org_name, o.org_type", (bid, oid))
        if row:
            row['issue_rate_pct'] = round(row['batches_with_findings'] / row['batches_handled'] * 100, 1) if row['batches_handled'] else 0
            history.append(row)
    findings = db.all('SELECT * FROM RECONCILIATION_FINDING WHERE batch_id = %s ORDER BY detected_at', (bid,))

    story = []
    if not evs:
        story.append('No lifecycle events have been recorded for this batch yet.')
    for s in flow:
        story.append(f"{s['stage'].title()}: {s['quantity']:g} {s['unit']} recorded by {', '.join(s['organizations'])}"
                     + (f" ({s['change']:+g}, {s['change_pct']:+.2f}%)" if 'change' in s else '') + '.')
    if first_change:
        story.append(f"The quantity first changes beyond the {tol}% tolerance between {first_change['from_stage']} "
                     f"({', '.join(first_change['handed_over_by'])}) and {first_change['to_stage']} "
                     f"({', '.join(first_change['recorded_by'])}): {first_change['change']:+g} {b['unit']}.")
        doc_vals = [d for s in flow if s['stage'] == first_change['to_stage'] for d in s['evidence'] if d['document_quantity']]
        if doc_vals:
            story.append('Supporting documents at that stage show: ' + ', '.join(
                f"{d['document_type'].replace('_', ' ').lower()} {d['document_quantity']}" for d in doc_vals) + '.')
        elif flow:
            story.append('No document with a quantity is attached at that stage; request one.')
    elif len(flow) > 1:
        story.append(f'All recorded stage quantities agree within the {tol}% tolerance.')
    if mass and abs(mass['gap_pct']) > config.MASS_BALANCE_TOLERANCE_PCT:
        story.append(f"Processing mass balance leaves {mass['gap']:g} kg ({mass['gap_pct']:+.2f}%) unexplained.")
    if any(x['integrity_status'] == 'MISMATCH' for x in evid):
        story.append('At least one evidence file no longer matches its stored SHA-256 hash.')
    story.append('This locates where the discrepancy appears in the records; it does not by itself prove the physical cause.')
    return {'batch': b, 'stages': stages, 'first_change': first_change, 'mass_balance': mass,
            'stakeholder_history': history, 'findings': findings, 'lineage': lineage(db, bid), 'narrative': story}
