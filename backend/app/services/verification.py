"""Automated record verification (the VERIFY module).

Every rule reads the current records, compares them across stages / stakeholders / documents and
writes a RECONCILIATION_FINDING (plus a system RECOMMENDATION) for anything new. Rules are
idempotent: a finding that already exists for the same batch, type and referenced record is not
duplicated, so the engine can run on every write and as a scheduled job.
"""
import datetime as dt
import hashlib
from collections import defaultdict

from .. import config
from ..audit import now, log
from ..db import parse_json

QTY_STAGES = ('COLLECTION', 'TRANSPORTATION', 'RECEIVING')
DOC_QTY_TYPES = ('WEIGHBRIDGE_SLIP', 'RECEIVING_REPORT', 'COLLECTION_RECEIPT', 'TRANSPORT_MANIFEST', 'E_WAY_BILL')

REC_FOR = {
    'QUANTITY_MISMATCH': ('RECHECK_QUANTITY', 'Re-weigh or reconcile the {stage} quantity of {b} against weighbridge records.'),
    'MASS_BALANCE': ('INVESTIGATE_DISCREPANCY', 'Review recovery records and residue logs for {b}.'),
    'MISSING_EVENT': ('REQUEST_EVIDENCE', 'Ask the stakeholder to record the missing lifecycle stage for {b}.'),
    'TIMESTAMP_INCONSISTENCY': ('VERIFY_TIMESTAMPS', 'Verify event times for {b} against gate registers and GPS logs.'),
    'OVERDUE_STAGE': ('PRIORITIZE_BATCH', 'Follow up on {b}: the current stage has exceeded its expected duration.'),
    'INVALID_LINEAGE': ('RECHECK_QUANTITY', 'Correct split/merge quantities for {b} before further processing.'),
    'CAPACITY_VIOLATION': ('REALLOCATE_FACILITY', 'Route new batches away from this facility for the rest of the month.'),
    'UNAUTHORIZED_MATERIAL': ('REALLOCATE_FACILITY', 'Move {b} to a facility authorized for its material category.'),
    'EXPIRED_AUTHORIZATION': ('CORRECTIVE_ACTION', 'Stop processing {b} until the facility authorization is renewed.'),
    'SUSPENDED_STAKEHOLDER': ('CORRECTIVE_ACTION', 'Review {b}: created by a suspended organization.'),
    'DUPLICATE_CERTIFICATE_CLAIM': ('INVESTIGATE_CLAIM', 'Verify certificate claims recorded against {b}.'),
    'DUPLICATE_CERTIFICATE_NUMBER': ('INVESTIGATE_CLAIM', 'Confirm the certificate issuer for {b}.'),
    'CERTIFICATE_OVERCLAIM': ('INVESTIGATE_CLAIM', 'Claims exceed certified quantity; verify the claim on {b}.'),
    'INVALID_CERTIFICATE': ('INVESTIGATE_CLAIM', 'Claim made against an expired or revoked certificate for {b}.'),
    'MISSING_EVIDENCE': ('REQUEST_EVIDENCE', 'Request the missing {stage} document for {b}.'),
    'EVIDENCE_HASH_MISMATCH': ('INVESTIGATE_DISCREPANCY', 'Evidence file for {b} changed after upload; obtain the original.'),
    'EVIDENCE_VALUE_MISMATCH': ('RECHECK_QUANTITY', 'Document and recorded quantity disagree for {b}; confirm the correct value.'),
    'DUPLICATE_EVIDENCE': ('REQUEST_EVIDENCE', 'Same document attached to another batch; request the original for {b}.'),
    'UNIT_INCONSISTENCY': ('CORRECTIVE_ACTION', 'Record quantities for {b} in a single unit of measure.'),
    'INCOMPLETE_RECORD': ('REQUEST_EVIDENCE', 'Add the missing vehicle number for the transport of {b}.'),
    'VEHICLE_CONFLICT': ('INVESTIGATE_DISCREPANCY', 'Verify vehicle assignment for {b} with trip sheets and GPS.'),
}
PRIO = {'LOW': 'LOW', 'MEDIUM': 'MEDIUM', 'HIGH': 'HIGH', 'CRITICAL': 'URGENT'}


def qty_severity(pct):
    return 'MEDIUM' if pct <= 3 else ('HIGH' if pct <= 6 else 'CRITICAL')


class Snapshot:
    """All records the rules need, loaded once."""

    def __init__(self, db):
        self.batches = {b['batch_id']: b for b in db.all('SELECT * FROM BATCH')}
        self.events = defaultdict(list)
        for e in db.all('SELECT * FROM LIFECYCLE_EVENT ORDER BY event_timestamp, event_id'):
            self.events[e['batch_id']].append(e)
        self.evidence = db.all('SELECT * FROM EVIDENCE ORDER BY evidence_id')
        self.ev_by_event = defaultdict(list)
        for x in self.evidence:
            if x['event_id']:
                self.ev_by_event[x['event_id']].append(x)
        self.findings = defaultdict(list)
        for f in db.all('SELECT * FROM RECONCILIATION_FINDING'):
            self.findings[f['batch_id']].append(f)
        self.fac = {f['facility_id']: f for f in db.all('SELECT * FROM FACILITY')}
        self.org = {o['organization_id']: o for o in db.all('SELECT * FROM ORGANIZATION')}
        self.rels = db.all('SELECT * FROM BATCH_RELATIONSHIP ORDER BY relationship_date')
        self.certs = {c['certificate_id']: c for c in db.all('SELECT * FROM EPR_CERTIFICATE')}
        self.claims = db.all('SELECT * FROM CERTIFICATE_CLAIM ORDER BY claim_date, claim_id')
        self.suspended_at = {}
        for a in db.all("SELECT entity_id, new_value, logged_at FROM AUDIT_LOG WHERE action = 'UPDATE_STATUS' "
                        "AND entity_type = 'ORGANIZATION' ORDER BY logged_at"):
            nv = parse_json(a['new_value']) or {}
            if nv.get('status') == 'SUSPENDED':
                self.suspended_at.setdefault(int(a['entity_id']), a['logged_at'])


class Engine:
    def __init__(self, db, store=None, user_id=None, ip=None, at=None):
        self.db, self.store, self.user_id, self.ip = db, store, user_id, ip
        self.now = at or now()
        self.s = Snapshot(db)
        self.new = []

    # ------------------------------------------------------------------ helpers
    def _exists(self, bid, ftype, **refs):
        for f in self.s.findings[bid]:
            if f['finding_type'] != ftype:
                continue
            if all(f.get(k) is None or v is None or f.get(k) == v for k, v in refs.items()):
                return True
        return False

    def emit(self, bid, ftype, sev, desc, exp=None, recv=None, event=None, evidence=None, claim=None,
             facility=None, stage=''):
        refs = dict(event_id=event['event_id'] if event else None,
                    evidence_id=evidence['evidence_id'] if evidence else None,
                    claim_id=claim['claim_id'] if claim else None, facility_id=facility)
        if self._exists(bid, ftype, **refs):
            return None
        row = dict(batch_id=bid, **refs, finding_type=ftype, severity=sev,
                   expected_value=None if exp is None else round(exp, 3),
                   recorded_value=None if recv is None else round(recv, 3),
                   difference_value=None if exp is None or recv is None else round(recv - exp, 3),
                   description=desc[:500], detected_by='SYSTEM', detected_by_user_id=None,
                   detected_at=self.now, status='OPEN')
        fid = self.db.insert('RECONCILIATION_FINDING', row)
        row['finding_id'] = fid
        self.s.findings[bid].append(row)
        rtype, text = REC_FOR[ftype]
        self.db.insert('RECOMMENDATION', dict(
            batch_id=bid, finding_id=fid, recommendation_type=rtype, priority=PRIO[sev],
            description=text.format(b=bid, stage=stage.lower() or 'relevant'),
            suggested_facility_id=self._alt_facility(bid) if rtype == 'REALLOCATE_FACILITY' else None,
            source='SYSTEM', created_by=None, created_at=self.now, status='PENDING', actioned_by=None, actioned_at=None))
        log(self.db, None, 'CREATE_FINDING', 'RECONCILIATION_FINDING', fid, None,
            {'finding_type': ftype, 'severity': sev, 'batch_id': bid})
        self.new.append(row)
        return row

    def _alt_facility(self, bid):
        b = self.s.batches[bid]
        month = self.now.strftime('%Y-%m')
        load = defaultdict(float)
        for evs in self.s.events.values():
            for e in evs:
                if e['event_type'] == 'RECEIVING' and e['facility_id'] and e['event_timestamp'].strftime('%Y-%m') == month:
                    load[e['facility_id']] += e['quantity']
        cands = [f for f in self.s.fac.values() if f['status'] == 'ACTIVE' and f['facility_type'] in ('RECYCLING', 'DISMANTLING')
                 and f['authorized_material_category'] == b['material_category']
                 and f['authorization_valid_until'] >= self.now.date()]
        cands.sort(key=lambda f: load[f['facility_id']] / f['capacity_kg_per_month'])
        return cands[0]['facility_id'] if cands else None

    # ------------------------------------------------------------------ batch rules
    def stage_view(self, bid):
        b = self.s.batches[bid]
        evs = [e for e in self.s.events[bid] if e['event_timestamp'] <= self.now + dt.timedelta(minutes=10)]
        same = [e for e in evs if e['unit'] == b['unit']]
        col = [e for e in same if e['event_type'] == 'COLLECTION']
        recs = [e for e in same if e['event_type'] == 'RECEIVING']
        rec_fac = recs[0]['facility_id'] if recs else None
        trs = [e for e in same if e['event_type'] == 'TRANSPORTATION']
        if rec_fac and any(t['facility_id'] == rec_fac for t in trs):
            trs = [t for t in trs if t['facility_id'] == rec_fac]
        recs = [r for r in recs if r['facility_id'] == rec_fac]
        return b, evs, col, trs, recs

    def rule_quantities(self, bid):
        b, evs, col, trs, recs = self.stage_view(bid)
        tol = config.QTY_TOLERANCE_PCT
        pairs = []
        if col and trs:
            pairs.append(('COLLECTION', col, 'TRANSPORTATION', trs))
        if trs and recs:
            pairs.append(('TRANSPORTATION', trs, 'RECEIVING', recs))
        if col and recs and not trs:
            pairs.append(('COLLECTION', col, 'RECEIVING', recs))
            self.emit(bid, 'MISSING_EVENT', 'MEDIUM', 'RECEIVING recorded without any TRANSPORTATION event for this batch.',
                      event=recs[0], stage='TRANSPORTATION')
        for a, ea, c, ec in pairs:
            qa, qc = sum(e['quantity'] for e in ea), sum(e['quantity'] for e in ec)
            if qa <= 0:
                continue
            pct = abs(qc - qa) / qa * 100
            if pct > tol:
                word = 'exceeds' if qc > qa else 'is short of'
                self.emit(bid, 'QUANTITY_MISMATCH', qty_severity(pct),
                          f'{c.title()} quantity {qc:.3f} {word} {a.lower()} quantity {qa:.3f} by {pct:.2f}% (tolerance {tol}%).',
                          exp=qa, recv=qc, event=ec[-1], stage=c)
        for e in evs:
            if e['event_type'] in ('COLLECTION', 'TRANSPORTATION', 'RECEIVING', 'PROCESSING') and e['unit'] != b['unit']:
                self.emit(bid, 'UNIT_INCONSISTENCY', 'MEDIUM',
                          f"Batch is tracked in {b['unit']} but the {e['event_type']} event is recorded in {e['unit']}.", event=e)

    def rule_timestamps(self, bid):
        b = self.s.batches[bid]
        evs = self.s.events[bid]
        for e in evs:
            if e['event_timestamp'] > e['recorded_at'] + dt.timedelta(minutes=10):
                self.emit(bid, 'TIMESTAMP_INCONSISTENCY', 'LOW',
                          f"{e['event_type']} event_timestamp {e['event_timestamp']:%d-%m-%Y %H:%M} is later than when it was recorded.", event=e)
        for r in [e for e in evs if e['event_type'] == 'RECEIVING']:
            to_here = [t for t in evs if t['event_type'] == 'TRANSPORTATION' and t['facility_id'] == r['facility_id']]
            if to_here and min(t['event_timestamp'] for t in to_here) > r['event_timestamp']:
                t0 = min(to_here, key=lambda t: t['event_timestamp'])
                self.emit(bid, 'TIMESTAMP_INCONSISTENCY', 'MEDIUM',
                          f"RECEIVING ({r['event_timestamp']:%d-%m-%Y %H:%M}) is earlier than TRANSPORTATION departure "
                          f"({t0['event_timestamp']:%d-%m-%Y %H:%M}).", event=r)
        col = [e for e in evs if e['event_type'] == 'COLLECTION']
        if col and col[0]['event_timestamp'] < b['created_at'] - dt.timedelta(hours=12):
            self.emit(bid, 'TIMESTAMP_INCONSISTENCY', 'LOW',
                      f"COLLECTION event ({col[0]['event_timestamp']:%d-%m-%Y}) predates batch creation ({b['created_at']:%d-%m-%Y}).",
                      event=col[0])

    def rule_overdue(self, bid):
        b = self.s.batches[bid]
        if b['status'] in ('SPLIT', 'MERGED', 'REJECTED', 'CLOSED', 'ON_HOLD'):
            return
        evs = [e for e in self.s.events[bid] if e['event_timestamp'] <= self.now]
        if not evs:
            return
        types = [e['event_type'] for e in evs]
        last = evs[-1]
        if last['event_type'] == 'TRANSPORTATION' and 'RECEIVING' not in types[types.index('TRANSPORTATION'):]:
            days = (self.now - last['event_timestamp']).total_seconds() / 86400
            if days > 3:
                self.emit(bid, 'OVERDUE_STAGE', 'MEDIUM', f'In transit for {days:.0f} days with no RECEIVING event.',
                          event=last, stage='RECEIVING')
        recs = [e for e in evs if e['event_type'] == 'RECEIVING' and e['quantity'] > 0]
        if recs and 'PROCESSING' not in types:
            days = (self.now - recs[0]['event_timestamp']).total_seconds() / 86400
            if days > b['expected_processing_days']:
                self.emit(bid, 'OVERDUE_STAGE', 'MEDIUM',
                          f"Received {days:.0f} days ago and not yet processed (expected lifecycle {b['expected_processing_days']} days).",
                          event=recs[0], stage='PROCESSING')

    def rule_mass_balance(self, bid):
        evs = self.s.events[bid]
        proc = sum(e['quantity'] for e in evs if e['event_type'] == 'PROCESSING' and e['unit'] == 'KG')
        recov = [e for e in evs if e['event_type'] == 'RECOVERY']
        out = sum(e['quantity'] for e in recov)
        if proc <= 0 or not recov:
            return
        pct = (proc - out) / proc * 100
        tol = config.MASS_BALANCE_TOLERANCE_PCT
        # a shortfall is only judged once recovery is complete (batch certified, or no new fraction for 24 h);
        # otherwise the first fraction entered would look like a huge gap. Outputs above input are flagged at once.
        complete = any(e['event_type'] == 'CERTIFICATION' for e in evs) or \
            (self.now - max(e['recorded_at'] for e in recov)) > dt.timedelta(hours=24)
        if pct > tol and not complete:
            return
        if abs(pct) > tol:
            sev = 'CRITICAL' if pct < -tol else ('MEDIUM' if pct <= 5 else 'HIGH')
            msg = (f'Recovered outputs {out:.3f} kg EXCEED processed input {proc:.3f} kg.' if pct < 0 else
                   f'Recovered + residue = {out:.3f} kg vs processed input {proc:.3f} kg; {pct:.2f}% unexplained (tolerance {tol}%).')
            self.emit(bid, 'MASS_BALANCE', sev, msg, exp=proc, recv=out, event=recov[-1], stage='RECOVERY')

    def rule_facility(self, bid):
        b = self.s.batches[bid]
        for r in self.s.events[bid]:
            if r['event_type'] != 'RECEIVING' or not r['facility_id'] or r['quantity'] <= 0:
                continue
            f = self.s.fac[r['facility_id']]
            if f['authorized_material_category'] != b['material_category']:
                self.emit(bid, 'UNAUTHORIZED_MATERIAL', 'HIGH',
                          f"{b['material_category']} batch received at {f['facility_name']}, authorized only for {f['authorized_material_category']}.",
                          event=r, facility=f['facility_id'])
            if r['event_timestamp'].date() > f['authorization_valid_until']:
                self.emit(bid, 'EXPIRED_AUTHORIZATION', 'HIGH',
                          f"{f['facility_name']} authorization expired on {f['authorization_valid_until']:%d-%m-%Y}; batch received after expiry.",
                          event=r, facility=f['facility_id'])
        src = b['source_organization_id']
        if src in self.s.suspended_at and b['created_at'] > self.s.suspended_at[src]:
            self.emit(bid, 'SUSPENDED_STAKEHOLDER', 'HIGH',
                      f"Batch created by {self.s.org[src]['org_name']}, suspended since {self.s.suspended_at[src]:%d-%m-%Y}.")

    def rule_evidence(self, bid):
        for e in self.s.events[bid]:
            if e['event_type'] not in QTY_STAGES:
                continue
            if e['event_type'] == 'TRANSPORTATION' and not e['vehicle_number'] and \
                    self.s.org[e['organization_id']]['org_type'] == 'TRANSPORTER':
                self.emit(bid, 'INCOMPLETE_RECORD', 'LOW', 'TRANSPORTATION event has no vehicle number.', event=e)
            if not self.s.ev_by_event.get(e['event_id']) and self.now - e['recorded_at'] > dt.timedelta(hours=48):
                self.emit(bid, 'MISSING_EVIDENCE', 'MEDIUM' if e['event_type'] == 'RECEIVING' else 'LOW',
                          f"No supporting document uploaded within 48 h of the {e['event_type'].lower()} event.",
                          event=e, stage=e['event_type'])

    # ------------------------------------------------------------------ global rules
    def rule_lineage(self, targets):
        avail = {}
        for bid, b in self.s.batches.items():
            rec = sum(e['quantity'] for e in self.s.events[bid] if e['event_type'] == 'RECEIVING' and e['unit'] == b['unit'])
            avail[bid] = rec if rec > 0 else b['initial_quantity']
        by_parent = defaultdict(list)
        for r in self.s.rels:
            by_parent[r['parent_batch_id']].append(r)
        for p, rs in by_parent.items():
            splits = [r for r in rs if r['relationship_type'] == 'SPLIT']
            merges = [r for r in rs if r['relationship_type'] == 'MERGE']
            if splits and p in targets:
                tot = sum(r['transferred_quantity'] for r in splits)
                if abs(tot - avail[p]) / avail[p] * 100 > config.QTY_TOLERANCE_PCT:
                    self.emit(p, 'INVALID_LINEAGE', 'HIGH',
                              f'Children of split total {tot:.3f}; parent holds {avail[p]:.3f} ({avail[p] - tot:.3f} unaccounted).',
                              exp=avail[p], recv=tot)
            tot_m = sum(r['transferred_quantity'] for r in merges)
            if merges and tot_m > avail[p] * (1 + config.QTY_TOLERANCE_PCT / 100):
                child = merges[-1]['child_batch_id']
                if child in targets:
                    self.emit(child, 'INVALID_LINEAGE', 'CRITICAL',
                              f'Parent {p} transferred {tot_m:.3f} but only {avail[p]:.3f} was available.', exp=avail[p], recv=tot_m)
        graph = defaultdict(set)
        for r in self.s.rels:
            graph[r['parent_batch_id']].add(r['child_batch_id'])
        seen_cycles = set()
        for start in list(graph):
            stack = [(start, [start])]
            while stack:
                node, path = stack.pop()
                for nxt in graph[node]:
                    if nxt == start:
                        cyc = tuple(sorted(path))
                        if cyc not in seen_cycles:
                            seen_cycles.add(cyc)
                            if cyc[0] in targets:
                                self.emit(cyc[0], 'INVALID_LINEAGE', 'HIGH', 'Cycle detected: ' + ' -> '.join(path + [start]) + '.')
                    elif nxt not in path and len(path) < 20:
                        stack.append((nxt, path + [nxt]))

    def rule_capacity(self, targets):
        recs = sorted((e for evs in self.s.events.values() for e in evs
                       if e['event_type'] == 'RECEIVING' and e['facility_id'] and e['unit'] == 'KG'),
                      key=lambda e: e['event_timestamp'])
        cum = defaultdict(float)
        flagged = set()
        for e in recs:
            key = (e['facility_id'], e['event_timestamp'].strftime('%Y-%m'))
            cum[key] += e['quantity']
            cap = self.s.fac[e['facility_id']]['capacity_kg_per_month']
            if cum[key] > cap and key not in flagged:
                flagged.add(key)
                if e['batch_id'] in targets:
                    f = self.s.fac[e['facility_id']]
                    self.emit(e['batch_id'], 'CAPACITY_VIOLATION', 'HIGH',
                              f"{f['facility_name']} received {cum[key]:.3f} kg in {key[1]} against {cap:.2f} kg/month registered capacity.",
                              exp=cap, recv=cum[key], event=e, facility=f['facility_id'])

    def rule_certificates(self, targets):
        by_cert = defaultdict(list)
        for c in self.s.claims:
            by_cert[c['certificate_id']].append(c)
        for cid, cls in by_cert.items():
            cert = self.s.certs[cid]
            cum, batches = 0.0, set()
            crossed = False
            for c in cls:
                if c['claim_status'] == 'REJECTED':
                    continue
                cum += c['claimed_quantity']
                batches.add(c['batch_id'])
                if not crossed and cum > cert['certified_quantity'] + 1e-6:
                    crossed = True
                    if c['batch_id'] in targets:
                        self.emit(c['batch_id'], 'CERTIFICATE_OVERCLAIM', 'HIGH',
                                  f"Claims total {cum:.3f} kg against {cert['certified_quantity']:.3f} kg certified on {cert['certificate_number']}.",
                                  exp=cert['certified_quantity'], recv=cum, claim=c)
                        if len(batches) > 1:
                            self.emit(c['batch_id'], 'DUPLICATE_CERTIFICATE_CLAIM', 'HIGH',
                                      f"Certificate {cert['certificate_number']} already claimed for another batch.", claim=c)
            for i, c in enumerate(cls):
                for d in cls[:i]:
                    if d['batch_id'] == c['batch_id'] and abs(d['claimed_quantity'] - c['claimed_quantity']) < 1e-6 \
                            and (c['claim_date'] - d['claim_date']) <= dt.timedelta(hours=1) and c['batch_id'] in targets:
                        self.emit(c['batch_id'], 'DUPLICATE_CERTIFICATE_CLAIM', 'LOW', 'Identical claim submitted twice within an hour.', claim=c)
                if c['batch_id'] in targets and (cert['status'] in ('EXPIRED', 'REVOKED') or c['claim_date'].date() > cert['expiry_date']):
                    word = 'REVOKED' if cert['status'] == 'REVOKED' else 'expired'
                    self.emit(c['batch_id'], 'INVALID_CERTIFICATE', 'HIGH' if word == 'REVOKED' else 'MEDIUM',
                              f"Claim against {word} certificate {cert['certificate_number']}.", claim=c)
        by_num = defaultdict(list)
        for c in self.s.certs.values():
            by_num[c['certificate_number']].append(c)
        for num, cs in by_num.items():
            if len({c['issuing_organization_id'] for c in cs}) < 2:
                continue
            later = sorted(cs, key=lambda c: c['issue_date'])[1:]
            for c in later:
                cl = next((x for x in by_cert.get(c['certificate_id'], [])), None)
                if cl and cl['batch_id'] in targets:
                    self.emit(cl['batch_id'], 'DUPLICATE_CERTIFICATE_NUMBER', 'MEDIUM',
                              f'Certificate number {num} has been issued by more than one recycler.', claim=cl)

    def rule_duplicate_evidence(self, targets):
        by_hash = defaultdict(list)
        for x in self.s.evidence:
            by_hash[x['sha256_hash']].append(x)
        for h, xs in by_hash.items():
            if len({x['batch_id'] for x in xs}) < 2:
                continue
            first = xs[0]
            for x in xs[1:]:
                if x['batch_id'] != first['batch_id'] and x['batch_id'] in targets:
                    self.emit(x['batch_id'], 'DUPLICATE_EVIDENCE', 'HIGH',
                              f"Document hash identical to evidence #{first['evidence_id']} on {first['batch_id']}.", evidence=x)

    def rule_vehicles(self, targets):
        trips = []
        for bid, evs in self.s.events.items():
            for t in evs:
                if t['event_type'] != 'TRANSPORTATION' or not t['vehicle_number']:
                    continue
                arr = next((r['event_timestamp'] for r in evs if r['event_type'] == 'RECEIVING'
                            and r['event_timestamp'] >= t['event_timestamp'] and r['facility_id'] == t['facility_id']),
                           t['event_timestamp'] + dt.timedelta(hours=12))
                trips.append((t['vehicle_number'], t['event_timestamp'], arr, t))
        trips.sort(key=lambda x: (x[0], x[1]))
        for i, (v, s, e, t) in enumerate(trips):
            for v2, s2, e2, t2 in trips[i + 1:]:
                if v2 != v or s2 >= e:
                    break
                if t2['batch_id'] != t['batch_id'] and t2['batch_id'] in targets:
                    self.emit(t2['batch_id'], 'VEHICLE_CONFLICT', 'HIGH',
                              f"Vehicle {v} departed at {s2:%d-%m %H:%M} while still on the trip for {t['batch_id']} (arrived {e:%d-%m %H:%M}).",
                              event=t2)

    def rule_documents(self, targets, integrity):
        """Needs the document store: OCR-reviewed value vs recorded event, and SHA-256 integrity."""
        if self.store is None:
            return
        events = {e['event_id']: e for evs in self.s.events.values() for e in evs}
        for x in self.s.evidence:
            if x['batch_id'] not in targets:
                continue
            doc = self.store.get(x['mongo_document_id'])
            if doc is None:
                continue
            if integrity:
                ok = compute_hash(doc) == x['sha256_hash']
                status = 'MATCH' if ok else 'MISMATCH'
                self.db.update('EVIDENCE', 'evidence_id', x['evidence_id'], {'integrity_status': status, 'last_verified_at': self.now})
                if not ok:
                    self.emit(x['batch_id'], 'EVIDENCE_HASH_MISMATCH', 'CRITICAL',
                              f"Re-computed SHA-256 of evidence #{x['evidence_id']} does not match the hash stored at upload.", evidence=x)
            ev = events.get(x['event_id'])
            rev = ((doc.get('ocr') or {}).get('reviewed_fields') or {})
            if ev and x['document_type'] in DOC_QTY_TYPES and rev.get('quantity'):
                try:
                    q = float(str(rev['quantity']).replace(',', ''))
                except ValueError:
                    continue
                if ev['quantity'] > 0 and abs(q - ev['quantity']) / ev['quantity'] * 100 > config.QTY_TOLERANCE_PCT:
                    self.emit(x['batch_id'], 'EVIDENCE_VALUE_MISMATCH', 'MEDIUM',
                              f"{x['document_type'].replace('_', ' ').title()} shows {q:g}; {ev['event_type']} event records {ev['quantity']:g}.",
                              exp=q, recv=ev['quantity'], evidence=x, event=ev)

    # ------------------------------------------------------------------ entry point
    def run(self, batch_ids=None, integrity=False):
        targets = set(batch_ids) if batch_ids else set(self.s.batches)
        for bid in sorted(targets):
            if bid not in self.s.batches:
                continue
            self.rule_quantities(bid)
            self.rule_timestamps(bid)
            self.rule_overdue(bid)
            self.rule_mass_balance(bid)
            self.rule_facility(bid)
            self.rule_evidence(bid)
        self.rule_lineage(targets)
        self.rule_capacity(targets)
        self.rule_certificates(targets)
        self.rule_duplicate_evidence(targets)
        self.rule_vehicles(targets)
        self.rule_documents(targets, integrity)
        for bid in {f['batch_id'] for f in self.new}:
            b = self.s.batches[bid]
            if b['status'] not in ('CERTIFIED', 'SPLIT', 'MERGED', 'REJECTED', 'ON_HOLD', 'CLOSED') and \
                    any(f['severity'] in ('HIGH', 'CRITICAL') for f in self.new if f['batch_id'] == bid):
                self.db.update('BATCH', 'batch_id', bid, {'status': 'UNDER_INVESTIGATION'})
        log(self.db, self.user_id, 'RUN_VERIFICATION', 'SYSTEM', None, None,
            {'batches_checked': len(targets), 'new_findings': len(self.new), 'integrity_check': integrity}, self.ip)
        by_type = defaultdict(int)
        for f in self.new:
            by_type[f['finding_type']] += 1
        return {'batches_checked': len(targets), 'new_findings': self.new, 'by_type': dict(by_type)}


def compute_hash(doc):
    """SHA-256 over the stored file bytes (uploaded files) or the synthetic file body (seed data)."""
    if doc.get('file_data') is not None:
        return hashlib.sha256(doc['file_data']).hexdigest()
    return hashlib.sha256((doc.get('file_body') or '').encode()).hexdigest()


def run(db, store=None, batch_ids=None, integrity=False, user_id=None, ip=None, at=None):
    return Engine(db, store, user_id, ip, at).run(batch_ids, integrity)
