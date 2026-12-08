"""TRACK module: batches, lifecycle events, splits and merges, plus the investigation trace."""
import datetime as dt
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from ..audit import log, now
from ..db import get_db
from ..nosql import get_store
from ..schemas import BatchIn, EventIn, MergeIn, SplitIn
from ..security import STAFF, get_current_user, require_roles
from ..services import ml, trace, verification
from ..services.analytics import risk_history

router = APIRouter(prefix='/api/batches', tags=['batches'])
CLOSED_STATES = ('CLOSED', 'REJECTED', 'SPLIT', 'MERGED')
NO_LINEAGE = {'CERTIFIED': 'is already certified', 'UNDER_INVESTIGATION': 'has open findings under investigation',
              'ON_HOLD': 'is on hold'}  # states that block split/merge
ORDER = ['COLLECTION', 'TRANSPORTATION', 'RECEIVING', 'PROCESSING', 'RECOVERY', 'CERTIFICATION']
STATUS_FOR = {'COLLECTION': 'COLLECTED', 'TRANSPORTATION': 'IN_TRANSIT', 'RECEIVING': 'RECEIVED',
              'PROCESSING': 'PROCESSING', 'RECOVERY': 'PROCESSED', 'CERTIFICATION': 'CERTIFIED'}


def scope_sql(user, alias='b'):
    """Stakeholders only see batches they are involved in (plus collected batches waiting for pickup)."""
    if user['role'] in STAFF:
        return '1 = 1', []
    o = user['organization_id']
    return (f"({alias}.source_organization_id = %s OR {alias}.status = 'COLLECTED' "
            f"OR EXISTS (SELECT 1 FROM LIFECYCLE_EVENT e1 WHERE e1.batch_id = {alias}.batch_id AND e1.organization_id = %s) "
            f"OR EXISTS (SELECT 1 FROM LIFECYCLE_EVENT e2 JOIN FACILITY f2 ON f2.facility_id = e2.facility_id "
            f"WHERE e2.batch_id = {alias}.batch_id AND f2.organization_id = %s) "
            f"OR EXISTS (SELECT 1 FROM `USER` u3 WHERE u3.user_id = {alias}.created_by AND u3.organization_id = %s))"), [o, o, o, o]


def get_batch_for(db, user, bid):
    where, params = scope_sql(user)
    b = db.one(f'SELECT b.* FROM BATCH b WHERE b.batch_id = %s AND {where}', [bid, *params])
    if not b:
        raise HTTPException(404, f'Batch {bid} not found')
    return b


def next_batch_id(db, at=None):
    yy = (at or now()).strftime('%y')
    rows = db.all('SELECT batch_id FROM BATCH WHERE batch_id LIKE %s', (f'EWB-{yy}-%',))
    n = max((int(r['batch_id'][-4:]) for r in rows), default=0) + 1
    return f'EWB-{yy}-{n:04d}'


def refresh_status(db, bid):
    b = db.one('SELECT status FROM BATCH WHERE batch_id = %s', (bid,))
    if b['status'] in CLOSED_STATES + ('ON_HOLD',):
        return b['status']
    types = {r['event_type'] for r in db.all('SELECT event_type FROM LIFECYCLE_EVENT WHERE batch_id = %s AND event_timestamp <= %s',
                                             (bid, now() + dt.timedelta(minutes=10)))}
    st = 'CREATED'
    for t in ORDER:
        if t in types:
            st = STATUS_FOR[t]
    if st != 'CERTIFIED' and db.one("SELECT 1 AS x FROM RECONCILIATION_FINDING WHERE batch_id = %s AND severity IN ('HIGH','CRITICAL') "
                                    "AND status IN ('OPEN','UNDER_INVESTIGATION','ESCALATED')", (bid,)):
        st = 'UNDER_INVESTIGATION'
    db.update('BATCH', 'batch_id', bid, {'status': st})
    return st


@router.get('')
def list_batches(q: Optional[str] = Query(None, max_length=60), status: Optional[str] = Query(None, max_length=30),
                 category: Optional[str] = Query(None, max_length=10), risk: Optional[str] = Query(None, max_length=10),
                 page: int = Query(1, ge=1), size: int = Query(25, ge=5, le=100),
                 user=Depends(get_current_user), db=Depends(get_db)):
    where, params = scope_sql(user)
    clauses = [where]
    if q:
        clauses.append('(b.batch_id LIKE %s OR b.description LIKE %s OR o.org_name LIKE %s)')
        params += [f'%{q}%'] * 3
    if status:
        clauses.append('b.status = %s')
        params.append(status)
    if category:
        clauses.append('b.material_category = %s')
        params.append(category)
    risk_join = ('LEFT JOIN (SELECT r.batch_id, r.risk_score FROM RISK_ASSESSMENT r JOIN (SELECT batch_id, MAX(assessment_id) AS mid '
                 'FROM RISK_ASSESSMENT GROUP BY batch_id) x ON x.mid = r.assessment_id) rk ON rk.batch_id = b.batch_id ')
    if risk in ('LOW', 'MEDIUM', 'HIGH', 'CRITICAL'):
        lo, hi = {'LOW': (0, 0.35), 'MEDIUM': (0.35, 0.65), 'HIGH': (0.65, 0.85), 'CRITICAL': (0.85, 1.01)}[risk]
        clauses.append('rk.risk_score >= %s AND rk.risk_score < %s')
        params += [lo, hi]
    base = (f'FROM BATCH b JOIN ORGANIZATION o ON o.organization_id = b.source_organization_id {risk_join}'
            f'WHERE {" AND ".join(clauses)}')
    total = db.scalar(f'SELECT COUNT(*) {base}', params)
    rows = db.all(f'SELECT b.*, o.org_name AS source_org, rk.risk_score, '
                  f'(SELECT COUNT(*) FROM RECONCILIATION_FINDING f WHERE f.batch_id = b.batch_id '
                  f"AND f.status IN ('OPEN','UNDER_INVESTIGATION','ESCALATED')) AS open_findings, "
                  f'(SELECT MAX(e.event_timestamp) FROM LIFECYCLE_EVENT e WHERE e.batch_id = b.batch_id) AS last_event_at '
                  f'{base} ORDER BY b.created_at DESC, b.batch_id DESC LIMIT %s OFFSET %s', params + [size, (page - 1) * size])
    return {'total': total, 'page': page, 'size': size, 'items': rows}


@router.post('', status_code=201)
def create_batch(body: BatchIn, user=Depends(require_roles('ADMIN', 'COLLECTION_AGENCY')), db=Depends(get_db)):
    org_id = body.source_organization_id if user['role'] == 'ADMIN' and body.source_organization_id else user['organization_id']
    org = db.one('SELECT * FROM ORGANIZATION WHERE organization_id = %s', (org_id,))
    if not org or org['org_type'] != 'COLLECTION_AGENCY':
        raise HTTPException(422, 'Batches are created by a collection agency')
    if org['status'] != 'ACTIVE':
        raise HTTPException(403, f"{org['org_name']} is {org['status'].lower()} and cannot create batches")
    bid = next_batch_id(db)
    row = dict(batch_id=bid, material_category=body.material_category, description=body.description,
               source_organization_id=org_id, initial_quantity=body.initial_quantity, unit=body.unit, status='CREATED',
               expected_processing_days=body.expected_processing_days, created_by=user['user_id'], created_at=now())
    db.insert('BATCH', row)
    log(db, user['user_id'], 'CREATE', 'BATCH', bid, None, body.model_dump(), user['ip'])
    return row


@router.get('/{bid}')
def batch_detail(bid: str, user=Depends(get_current_user), db=Depends(get_db)):
    b = get_batch_for(db, user, bid)
    b['source_org'] = db.scalar('SELECT org_name FROM ORGANIZATION WHERE organization_id = %s', (b['source_organization_id'],))
    events = db.all('SELECT e.*, o.org_name, f.facility_name, u.full_name AS recorded_by_name FROM LIFECYCLE_EVENT e '
                    'JOIN ORGANIZATION o ON o.organization_id = e.organization_id LEFT JOIN FACILITY f ON f.facility_id = e.facility_id '
                    'JOIN `USER` u ON u.user_id = e.recorded_by WHERE e.batch_id = %s ORDER BY e.event_timestamp, e.event_id', (bid,))
    evidence = db.all('SELECT v.*, u.full_name AS uploaded_by_name FROM EVIDENCE v JOIN `USER` u ON u.user_id = v.uploaded_by '
                      'WHERE v.batch_id = %s ORDER BY v.uploaded_at', (bid,))
    findings = db.all('SELECT * FROM RECONCILIATION_FINDING WHERE batch_id = %s ORDER BY detected_at DESC', (bid,))
    for f in findings:
        f['investigations'] = db.all('SELECT i.*, u.full_name AS assigned_to_name FROM INVESTIGATION i JOIN `USER` u '
                                     'ON u.user_id = i.assigned_to WHERE i.finding_id = %s ORDER BY i.opened_at', (f['finding_id'],))
    claims = db.all('SELECT cl.*, c.certificate_number, c.certified_quantity, c.status AS certificate_status, o.org_name AS claimed_by '
                    'FROM CERTIFICATE_CLAIM cl JOIN EPR_CERTIFICATE c ON c.certificate_id = cl.certificate_id '
                    'JOIN ORGANIZATION o ON o.organization_id = cl.claimed_by_organization_id WHERE cl.batch_id = %s '
                    'ORDER BY cl.claim_date', (bid,))
    recs = db.all('SELECT r.*, f.facility_name AS suggested_facility FROM RECOMMENDATION r LEFT JOIN FACILITY f '
                  'ON f.facility_id = r.suggested_facility_id WHERE r.batch_id = %s ORDER BY r.created_at DESC', (bid,))
    return {'batch': b, 'events': events, 'evidence': evidence, 'findings': findings, 'claims': claims,
            'recommendations': recs, 'risk_history': risk_history(db, bid), 'lineage': trace.lineage(db, bid)}


def _check_event(db, user, b, body: EventIn):
    """Business-rule validation for a new lifecycle event. Returns (organization_id, facility, unit)."""
    if b['status'] in CLOSED_STATES:
        raise HTTPException(409, f"Batch is {b['status'].lower()}; no further events can be recorded")
    if b['status'] == 'ON_HOLD':
        raise HTTPException(409, 'Batch is on hold pending investigation')
    if body.event_timestamp > now() + dt.timedelta(minutes=10):
        raise HTTPException(422, 'Event time cannot be in the future')
    if body.event_timestamp < b['created_at'] - dt.timedelta(days=7):
        raise HTTPException(422, 'Event time is more than 7 days before the batch was registered')
    org_id = body.organization_id if user['role'] == 'ADMIN' and body.organization_id else user['organization_id']
    org = db.one('SELECT * FROM ORGANIZATION WHERE organization_id = %s', (org_id,))
    if not org:
        raise HTTPException(422, 'An organization is required for the event')
    if org['status'] != 'ACTIVE':
        raise HTTPException(403, f"{org['org_name']} is {org['status'].lower()}")
    fac = db.one('SELECT * FROM FACILITY WHERE facility_id = %s', (body.facility_id,)) if body.facility_id else None
    if body.facility_id and not fac:
        raise HTTPException(422, 'Unknown facility')
    if fac and fac['status'] != 'ACTIVE':
        raise HTTPException(422, f"{fac['facility_name']} is {fac['status'].lower()}")
    et = body.event_type
    need = {'COLLECTION': 'COLLECTION_AGENCY', 'TRANSPORTATION': ('TRANSPORTER', 'RECYCLER')}.get(et, 'RECYCLER')
    if org['org_type'] not in (need if isinstance(need, tuple) else (need,)):
        raise HTTPException(403, f'{et} events are recorded by a {need if isinstance(need, str) else " or ".join(need)} organization')
    if et == 'COLLECTION' and org_id != b['source_organization_id']:
        raise HTTPException(403, 'Only the collecting agency can record the collection')
    if et == 'TRANSPORTATION':
        if not fac:
            raise HTTPException(422, 'Transportation needs the destination facility')
        if org['org_type'] == 'TRANSPORTER' and not body.vehicle_number:
            raise HTTPException(422, 'Vehicle number is required for transportation')
        if org['org_type'] == 'RECYCLER' and fac['organization_id'] != org_id:
            raise HTTPException(403, 'A recycler can only record internal transfers between its own facilities')
    if et in ('RECEIVING', 'PROCESSING', 'RECOVERY', 'CERTIFICATION'):
        if not fac:
            raise HTTPException(422, f'{et} needs the facility where it happened')
        if fac['organization_id'] != org_id:
            raise HTTPException(403, 'The facility does not belong to your organization')
    existing = {r['event_type'] for r in db.all('SELECT event_type FROM LIFECYCLE_EVENT WHERE batch_id = %s', (b['batch_id'],))}
    from_lineage = db.one('SELECT 1 AS x FROM BATCH_RELATIONSHIP WHERE child_batch_id = %s', (b['batch_id'],))
    prereq = {'TRANSPORTATION': 'COLLECTION', 'PROCESSING': 'RECEIVING', 'RECOVERY': 'PROCESSING', 'CERTIFICATION': 'RECOVERY'}.get(et)
    if prereq and prereq not in existing and not (from_lineage and prereq in ('COLLECTION', 'RECEIVING')):
        raise HTTPException(422, f'{et} cannot be recorded before {prereq}')
    unit = body.unit or (b['unit'] if et not in ('RECOVERY', 'CERTIFICATION') else 'KG')
    if et in ('COLLECTION', 'TRANSPORTATION', 'RECEIVING', 'PROCESSING') and unit == b['unit'] and \
            body.quantity > b['initial_quantity'] * 1.5:
        raise HTTPException(422, f"Quantity {body.quantity:g} is implausible for a batch registered at {b['initial_quantity']:g} {b['unit']}")
    return org_id, fac, unit


@router.post('/{bid}/events', status_code=201)
def record_event(bid: str, body: EventIn, user=Depends(require_roles('ADMIN', 'COLLECTION_AGENCY', 'TRANSPORTER', 'RECYCLER')),
                 db=Depends(get_db)):
    b = get_batch_for(db, user, bid)
    org_id, fac, unit = _check_event(db, user, b, body)
    row = dict(batch_id=bid, organization_id=org_id, facility_id=fac['facility_id'] if fac else None, event_type=body.event_type,
               quantity=round(body.quantity, 3), unit=unit, output_fraction=body.output_fraction, event_timestamp=body.event_timestamp,
               location=(f"{fac['facility_name']}, {fac['city']}" if fac else None), vehicle_number=body.vehicle_number,
               recorded_by=user['user_id'], recorded_at=now(), remarks=body.remarks)
    if body.event_type == 'TRANSPORTATION' and fac:
        src = db.one('SELECT f.city FROM LIFECYCLE_EVENT e JOIN FACILITY f ON f.facility_id = e.facility_id WHERE e.batch_id = %s '
                     "AND e.event_type = 'COLLECTION'", (bid,))
        row['location'] = f"{src['city'] if src else '?'} → {fac['city']}"
    row['event_id'] = db.insert('LIFECYCLE_EVENT', row)
    log(db, user['user_id'], 'RECORD_EVENT', 'LIFECYCLE_EVENT', row['event_id'], None,
        {'batch_id': bid, 'event_type': body.event_type, 'quantity': row['quantity'], 'unit': unit}, user['ip'])
    certificate = None
    if body.event_type == 'CERTIFICATION' and body.producer_organization_id:
        prod = db.one("SELECT * FROM ORGANIZATION WHERE organization_id = %s AND org_type = 'PRODUCER'", (body.producer_organization_id,))
        if not prod:
            raise HTTPException(422, 'producer_organization_id must be a producer')
        seq = db.scalar('SELECT COUNT(*) FROM EPR_CERTIFICATE WHERE issuing_organization_id = %s', (org_id,)) + 1
        certificate = dict(certificate_number=f"EPR-EW-{now():%y%m}-{org_id:02d}{seq:03d}", issuing_organization_id=org_id,
                           producer_organization_id=prod['organization_id'], material_category=b['material_category'],
                           certified_quantity=row['quantity'], issue_date=now().date(),
                           expiry_date=(now() + dt.timedelta(days=365)).date(), status='ACTIVE')
        certificate['certificate_id'] = db.insert('EPR_CERTIFICATE', certificate)
        log(db, user['user_id'], 'ISSUE_CERTIFICATE', 'EPR_CERTIFICATE', certificate['certificate_id'], None,
            {'certificate_number': certificate['certificate_number']}, user['ip'])
    refresh_status(db, bid)
    result = verification.run(db, get_store_safe(), [bid], user_id=user['user_id'], ip=user['ip'])
    status = refresh_status(db, bid)
    return {'event': row, 'batch_status': status, 'certificate': certificate, 'new_findings': result['new_findings']}


def get_store_safe():
    try:
        return get_store()
    except Exception:
        return None


@router.post('/{bid}/split', status_code=201)
def split_batch(bid: str, body: SplitIn, user=Depends(require_roles('ADMIN', 'RECYCLER')), db=Depends(get_db)):
    p = get_batch_for(db, user, bid)
    if p['status'] in CLOSED_STATES:
        raise HTTPException(409, f"Batch is {p['status'].lower()} and cannot be split")
    if p['status'] in NO_LINEAGE:
        raise HTTPException(409, f"Batch {NO_LINEAGE[p['status']]} and cannot be split")
    rec = db.all("SELECT e.*, f.organization_id AS fac_org FROM LIFECYCLE_EVENT e JOIN FACILITY f ON f.facility_id = e.facility_id "
                 "WHERE e.batch_id = %s AND e.event_type = 'RECEIVING' AND e.unit = %s", (bid, p['unit']))
    if not rec:
        raise HTTPException(422, 'A batch can be split only after it has been received')
    if user['role'] != 'ADMIN' and rec[0]['fac_org'] != user['organization_id']:
        raise HTTPException(403, 'Only the receiving recycler can split this batch')
    available = sum(e['quantity'] for e in rec)
    total = sum(c.quantity for c in body.children)
    if total > available * 1.01:
        raise HTTPException(422, f'Children total {total:g} exceeds the {available:g} {p["unit"]} received')
    children = []
    for c in body.children:
        cid = next_batch_id(db)
        row = dict(batch_id=cid, material_category=c.material_category or p['material_category'], description=c.description,
                   source_organization_id=p['source_organization_id'], initial_quantity=round(c.quantity, 3), unit=p['unit'],
                   status='CREATED', expected_processing_days=p['expected_processing_days'], created_by=user['user_id'], created_at=now())
        db.insert('BATCH', row)
        db.insert('BATCH_RELATIONSHIP', dict(parent_batch_id=bid, child_batch_id=cid, relationship_type='SPLIT',
                                             transferred_quantity=row['initial_quantity'], relationship_date=now(),
                                             recorded_by=user['user_id'], remarks=body.remarks))
        children.append(row)
    db.update('BATCH', 'batch_id', bid, {'status': 'SPLIT'})
    log(db, user['user_id'], 'SPLIT_BATCH', 'BATCH', bid, None, {'children': [c['batch_id'] for c in children], 'total': total}, user['ip'])
    res = verification.run(db, None, [bid] + [c['batch_id'] for c in children], user_id=user['user_id'], ip=user['ip'])
    return {'parent': bid, 'children': children, 'new_findings': res['new_findings']}


@router.post('/merge', status_code=201)
def merge_batches(body: MergeIn, user=Depends(require_roles('ADMIN', 'RECYCLER')), db=Depends(get_db)):
    parents = [get_batch_for(db, user, p.batch_id) for p in body.parents]
    if len({p['material_category'] for p in parents}) > 1:
        raise HTTPException(422, 'Only batches of the same material category can be merged')
    if len({p['unit'] for p in parents}) > 1:
        raise HTTPException(422, 'Batches with different units cannot be merged')
    for p, part in zip(parents, body.parents):
        if p['status'] in CLOSED_STATES:
            raise HTTPException(409, f"{p['batch_id']} is {p['status'].lower()}")
        if p['status'] in NO_LINEAGE:
            raise HTTPException(409, f"{p['batch_id']} {NO_LINEAGE[p['status']]} and cannot be merged")
        recv = db.scalar("SELECT SUM(quantity) FROM LIFECYCLE_EVENT WHERE batch_id = %s AND event_type = 'RECEIVING' AND unit = %s",
                         (p['batch_id'], p['unit']))
        if not recv:
            raise HTTPException(422, f"{p['batch_id']} has not been received yet")
        if part.quantity > recv * 1.01:
            raise HTTPException(422, f"{p['batch_id']}: transfer {part.quantity:g} exceeds the {recv:g} received")
    org = user['organization_id'] if user['role'] != 'ADMIN' else db.scalar(
        "SELECT f.organization_id FROM LIFECYCLE_EVENT e JOIN FACILITY f ON f.facility_id = e.facility_id "
        "WHERE e.batch_id = %s AND e.event_type = 'RECEIVING'", (parents[0]['batch_id'],))
    cid = next_batch_id(db)
    total = round(sum(p.quantity for p in body.parents), 3)
    child = dict(batch_id=cid, material_category=parents[0]['material_category'], description=body.description,
                 source_organization_id=org, initial_quantity=total, unit=parents[0]['unit'], status='CREATED',
                 expected_processing_days=max(p['expected_processing_days'] for p in parents), created_by=user['user_id'], created_at=now())
    db.insert('BATCH', child)
    for p, part in zip(parents, body.parents):
        db.insert('BATCH_RELATIONSHIP', dict(parent_batch_id=p['batch_id'], child_batch_id=cid, relationship_type='MERGE',
                                             transferred_quantity=round(part.quantity, 3), relationship_date=now(),
                                             recorded_by=user['user_id'], remarks=body.remarks))
        db.update('BATCH', 'batch_id', p['batch_id'], {'status': 'MERGED'})
    log(db, user['user_id'], 'MERGE_BATCHES', 'BATCH', cid, None, {'parents': [p.batch_id for p in body.parents], 'total': total}, user['ip'])
    return {'child': child}


@router.get('/{bid}/trace')
def where_did_it_go(bid: str, user=Depends(get_current_user), db=Depends(get_db)):
    get_batch_for(db, user, bid)
    return trace.where_did_it_go(db, get_store_safe(), bid)


@router.get('/{bid}/lineage')
def lineage(bid: str, user=Depends(get_current_user), db=Depends(get_db)):
    get_batch_for(db, user, bid)
    return trace.lineage(db, bid)


@router.post('/{bid}/verify')
def verify_batch(bid: str, user=Depends(require_roles(*STAFF)), db=Depends(get_db)):
    get_batch_for(db, user, bid)
    res = verification.run(db, get_store_safe(), [bid], integrity=True, user_id=user['user_id'], ip=user['ip'])
    refresh_status(db, bid)
    return res


@router.post('/{bid}/score')
def score_batch(bid: str, user=Depends(require_roles(*STAFF)), db=Depends(get_db)):
    get_batch_for(db, user, bid)
    rows = ml.score(db, [bid], user['user_id'], user['ip'])
    if not rows:
        raise HTTPException(422, 'Batch has no lifecycle events to score yet')
    return rows[0]
