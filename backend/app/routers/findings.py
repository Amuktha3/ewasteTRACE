"""INVESTIGATE + RECOMMEND: findings, investigations and recommendations."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from ..audit import log, now
from ..db import get_db
from ..schemas import InvestigationIn, InvestigationUpdate, RecommendationUpdate
from ..security import STAFF, get_current_user, require_roles
from .batches import refresh_status, scope_sql

router = APIRouter(prefix='/api', tags=['findings'])
OUTCOME_STATUS = {'NO_ISSUE': 'DISMISSED', 'LATE_REGISTRATION': 'DISMISSED',
                  'MATERIAL_DIVERSION_SUSPECTED': 'ESCALATED', 'DOCUMENT_TAMPERING_SUSPECTED': 'ESCALATED',
                  'REFERRED_TO_REGULATOR': 'ESCALATED'}


@router.get('/findings')
def list_findings(status: Optional[str] = Query(None, max_length=30), severity: Optional[str] = Query(None, max_length=10),
                  finding_type: Optional[str] = Query(None, max_length=40), batch_id: Optional[str] = Query(None, max_length=20),
                  page: int = Query(1, ge=1), size: int = Query(25, ge=5, le=100), user=Depends(get_current_user), db=Depends(get_db)):
    where, params = scope_sql(user)
    clauses = [where]
    for col, val in (('f.severity', severity), ('f.finding_type', finding_type), ('f.batch_id', batch_id)):
        if val:
            clauses.append(f'{col} = %s')
            params.append(val)
    if status == 'ACTIVE':
        clauses.append("f.status IN ('OPEN','UNDER_INVESTIGATION','ESCALATED')")
    elif status:
        clauses.append('f.status = %s')
        params.append(status)
    base = f'FROM RECONCILIATION_FINDING f JOIN BATCH b ON b.batch_id = f.batch_id WHERE {" AND ".join(clauses)}'
    total = db.scalar(f'SELECT COUNT(*) {base}', params)
    rows = db.all(f"SELECT f.*, b.material_category, b.status AS batch_status, "
                  f"(SELECT COUNT(*) FROM INVESTIGATION i WHERE i.finding_id = f.finding_id) AS investigations {base} "
                  f"ORDER BY CASE f.status WHEN 'OPEN' THEN 0 WHEN 'UNDER_INVESTIGATION' THEN 1 WHEN 'ESCALATED' THEN 2 ELSE 3 END, "
                  f"CASE f.severity WHEN 'CRITICAL' THEN 0 WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 ELSE 3 END, f.detected_at DESC "
                  f"LIMIT %s OFFSET %s", params + [size, (page - 1) * size])
    return {'total': total, 'page': page, 'size': size, 'items': rows}


@router.get('/findings/{fid}')
def get_finding(fid: int, user=Depends(get_current_user), db=Depends(get_db)):
    where, params = scope_sql(user)
    f = db.one(f'SELECT f.* FROM RECONCILIATION_FINDING f JOIN BATCH b ON b.batch_id = f.batch_id WHERE f.finding_id = %s AND {where}',
               [fid, *params])
    if not f:
        raise HTTPException(404, 'Finding not found')
    f['investigations'] = db.all('SELECT i.*, u.full_name AS assigned_to_name FROM INVESTIGATION i JOIN `USER` u ON u.user_id = i.assigned_to '
                                 'WHERE i.finding_id = %s ORDER BY i.opened_at', (fid,))
    f['recommendations'] = db.all('SELECT * FROM RECOMMENDATION WHERE finding_id = %s', (fid,))
    return f


@router.get('/investigations')
def list_investigations(mine: bool = False, active: bool = True, user=Depends(require_roles(*STAFF)), db=Depends(get_db)):
    clauses, params = ['1 = 1'], []
    if mine:
        clauses.append('i.assigned_to = %s')
        params.append(user['user_id'])
    if active:
        clauses.append("i.status IN ('ASSIGNED','IN_PROGRESS','AWAITING_EVIDENCE')")
    return db.all('SELECT i.*, u.full_name AS assigned_to_name, f.batch_id, f.finding_type, f.severity, f.description '
                  'FROM INVESTIGATION i JOIN `USER` u ON u.user_id = i.assigned_to JOIN RECONCILIATION_FINDING f ON f.finding_id = i.finding_id '
                  f'WHERE {" AND ".join(clauses)} ORDER BY i.opened_at DESC LIMIT 200', params)


@router.post('/investigations', status_code=201)
def open_investigation(body: InvestigationIn, user=Depends(require_roles(*STAFF)), db=Depends(get_db)):
    f = db.one('SELECT * FROM RECONCILIATION_FINDING WHERE finding_id = %s', (body.finding_id,))
    if not f:
        raise HTTPException(404, 'Finding not found')
    if f['status'] in ('RESOLVED', 'DISMISSED'):
        raise HTTPException(409, 'Finding is already closed')
    a = db.one("SELECT * FROM `USER` WHERE user_id = %s AND role = 'AUDITOR' AND is_active = 1", (body.assigned_to,))
    if not a:
        raise HTTPException(422, 'Investigations can only be assigned to an active auditor')
    for old in db.all("SELECT investigation_id FROM INVESTIGATION WHERE finding_id = %s AND status IN ('ASSIGNED','IN_PROGRESS','AWAITING_EVIDENCE')",
                      (body.finding_id,)):
        db.update('INVESTIGATION', 'investigation_id', old['investigation_id'], {'status': 'REASSIGNED', 'closed_at': now()})
    row = dict(finding_id=body.finding_id, assigned_to=body.assigned_to, assigned_by=user['user_id'], status='ASSIGNED',
               opened_at=now(), closed_at=None, outcome=None, root_cause_stage=None, notes=body.notes)
    row['investigation_id'] = db.insert('INVESTIGATION', row)
    db.update('RECONCILIATION_FINDING', 'finding_id', body.finding_id, {'status': 'UNDER_INVESTIGATION'})
    log(db, user['user_id'], 'ASSIGN_INVESTIGATION', 'INVESTIGATION', row['investigation_id'], None,
        {'finding_id': body.finding_id, 'assigned_to': body.assigned_to}, user['ip'])
    return row


@router.put('/investigations/{iid}')
def update_investigation(iid: int, body: InvestigationUpdate, user=Depends(require_roles(*STAFF)), db=Depends(get_db)):
    i = db.one('SELECT * FROM INVESTIGATION WHERE investigation_id = %s', (iid,))
    if not i:
        raise HTTPException(404, 'Investigation not found')
    if i['status'] in ('CLOSED', 'REASSIGNED'):
        raise HTTPException(409, 'Investigation is no longer active')
    if user['role'] == 'AUDITOR' and i['assigned_to'] != user['user_id']:
        raise HTTPException(403, 'Only the assigned auditor (or an admin) can update this investigation')
    changes = {'status': body.status, 'notes': body.notes if body.notes is not None else i['notes']}
    if body.root_cause_stage:
        changes['root_cause_stage'] = body.root_cause_stage
    f = db.one('SELECT * FROM RECONCILIATION_FINDING WHERE finding_id = %s', (i['finding_id'],))
    if body.status == 'CLOSED':
        changes.update(outcome=body.outcome, closed_at=now())
        fstatus = OUTCOME_STATUS.get(body.outcome, 'RESOLVED')
        db.update('RECONCILIATION_FINDING', 'finding_id', f['finding_id'], {'status': fstatus})
        rec_status = {'RESOLVED': 'IMPLEMENTED', 'DISMISSED': 'REJECTED', 'ESCALATED': 'ACCEPTED'}[fstatus]
        for r in db.all("SELECT recommendation_id FROM RECOMMENDATION WHERE finding_id = %s AND status IN ('PENDING','ACCEPTED')", (f['finding_id'],)):
            db.update('RECOMMENDATION', 'recommendation_id', r['recommendation_id'],
                      {'status': rec_status, 'actioned_by': user['user_id'], 'actioned_at': now()})
        if fstatus == 'ESCALATED':
            b = db.one('SELECT status FROM BATCH WHERE batch_id = %s', (f['batch_id'],))
            if b['status'] not in ('CERTIFIED', 'SPLIT', 'MERGED', 'REJECTED', 'CLOSED'):
                db.update('BATCH', 'batch_id', f['batch_id'], {'status': 'ON_HOLD'})
        else:
            refresh_status(db, f['batch_id'])
    db.update('INVESTIGATION', 'investigation_id', iid, changes)
    log(db, user['user_id'], 'UPDATE_INVESTIGATION', 'INVESTIGATION', iid, {'status': i['status']},
        {k: v for k, v in changes.items() if k != 'closed_at'}, user['ip'])
    return {**i, **changes}


@router.get('/recommendations')
def list_recommendations(status: Optional[str] = Query('PENDING', max_length=20), page: int = Query(1, ge=1),
                         size: int = Query(25, ge=5, le=100), user=Depends(get_current_user), db=Depends(get_db)):
    where, params = scope_sql(user)
    clauses = [where]
    if status and status != 'ALL':
        clauses.append('r.status = %s')
        params.append(status)
    base = (f'FROM RECOMMENDATION r JOIN BATCH b ON b.batch_id = r.batch_id LEFT JOIN FACILITY fa ON fa.facility_id = r.suggested_facility_id '
            f'LEFT JOIN RECONCILIATION_FINDING f ON f.finding_id = r.finding_id WHERE {" AND ".join(clauses)}')
    total = db.scalar(f'SELECT COUNT(*) {base}', params)
    rows = db.all(f"SELECT r.*, fa.facility_name AS suggested_facility, f.finding_type {base} "
                  f"ORDER BY CASE r.priority WHEN 'URGENT' THEN 0 WHEN 'HIGH' THEN 1 WHEN 'MEDIUM' THEN 2 ELSE 3 END, r.created_at DESC "
                  f"LIMIT %s OFFSET %s", params + [size, (page - 1) * size])
    return {'total': total, 'page': page, 'size': size, 'items': rows}


@router.put('/recommendations/{rid}')
def update_recommendation(rid: int, body: RecommendationUpdate, user=Depends(require_roles(*STAFF)), db=Depends(get_db)):
    r = db.one('SELECT * FROM RECOMMENDATION WHERE recommendation_id = %s', (rid,))
    if not r:
        raise HTTPException(404, 'Recommendation not found')
    allowed = {'PENDING': ('ACCEPTED', 'REJECTED'), 'ACCEPTED': ('IMPLEMENTED', 'REJECTED')}.get(r['status'], ())
    if body.status not in allowed:
        raise HTTPException(409, f"Cannot move a {r['status'].lower()} recommendation to {body.status.lower()}")
    db.update('RECOMMENDATION', 'recommendation_id', rid, {'status': body.status, 'actioned_by': user['user_id'], 'actioned_at': now()})
    log(db, user['user_id'], 'UPDATE_RECOMMENDATION', 'RECOMMENDATION', rid, {'status': r['status']}, {'status': body.status}, user['ip'])
    return {**r, 'status': body.status}
