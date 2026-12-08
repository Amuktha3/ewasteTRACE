"""Certificates & claims, ML, dashboard, reports, administration, lookups and health."""
import csv
import io
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from ..audit import log, now
from ..db import get_db
from ..nosql import get_store
from ..schemas import ClaimIn, ScoreIn, UserIn, UserPatch, VerificationIn
from ..security import STAFF, get_current_user, hash_password, password_is_strong, require_roles
from ..services import analytics, ml, verification
from .batches import get_batch_for, get_store_safe, refresh_status

router = APIRouter(prefix='/api', tags=['other'])


# ---------------------------------------------------------------- certificates
@router.get('/certificates')
def list_certificates(status: Optional[str] = Query(None, max_length=20), q: Optional[str] = Query(None, max_length=40),
                      page: int = Query(1, ge=1), size: int = Query(25, ge=5, le=100), user=Depends(get_current_user), db=Depends(get_db)):
    clauses, params = ['1 = 1'], []
    if user['role'] not in STAFF:
        clauses.append('(c.issuing_organization_id = %s OR c.producer_organization_id = %s)')
        params += [user['organization_id']] * 2
    if status:
        clauses.append('c.status = %s')
        params.append(status)
    if q:
        clauses.append('c.certificate_number LIKE %s')
        params.append(f'%{q}%')
    base = (f'FROM EPR_CERTIFICATE c JOIN ORGANIZATION i ON i.organization_id = c.issuing_organization_id '
            f'LEFT JOIN ORGANIZATION p ON p.organization_id = c.producer_organization_id WHERE {" AND ".join(clauses)}')
    total = db.scalar(f'SELECT COUNT(*) {base}', params)
    rows = db.all(f"SELECT c.*, i.org_name AS issuer, p.org_name AS producer, "
                  f"(SELECT COALESCE(SUM(cl.claimed_quantity), 0) FROM CERTIFICATE_CLAIM cl WHERE cl.certificate_id = c.certificate_id "
                  f"AND cl.claim_status <> 'REJECTED') AS claimed_quantity, "
                  f"(SELECT COUNT(*) FROM CERTIFICATE_CLAIM cl WHERE cl.certificate_id = c.certificate_id) AS claims "
                  f"{base} ORDER BY c.issue_date DESC, c.certificate_id DESC LIMIT %s OFFSET %s", params + [size, (page - 1) * size])
    return {'total': total, 'page': page, 'size': size, 'items': rows}


@router.get('/certificates/{cid}')
def get_certificate(cid: int, user=Depends(get_current_user), db=Depends(get_db)):
    c = db.one('SELECT c.*, i.org_name AS issuer, p.org_name AS producer FROM EPR_CERTIFICATE c JOIN ORGANIZATION i '
               'ON i.organization_id = c.issuing_organization_id LEFT JOIN ORGANIZATION p ON p.organization_id = c.producer_organization_id '
               'WHERE c.certificate_id = %s', (cid,))
    if not c:
        raise HTTPException(404, 'Certificate not found')
    c['claims'] = db.all('SELECT * FROM CERTIFICATE_CLAIM WHERE certificate_id = %s ORDER BY claim_date', (cid,))
    return c


@router.post('/claims', status_code=201)
def submit_claim(body: ClaimIn, user=Depends(require_roles(*STAFF)), db=Depends(get_db)):
    c = db.one('SELECT * FROM EPR_CERTIFICATE WHERE certificate_id = %s', (body.certificate_id,))
    if not c:
        raise HTTPException(404, 'Certificate not found')
    b = get_batch_for(db, user, body.batch_id)
    if b['material_category'] != c['material_category']:
        raise HTTPException(422, f"Certificate covers {c['material_category']}, batch is {b['material_category']}")
    claimed = db.scalar("SELECT COALESCE(SUM(claimed_quantity), 0) FROM CERTIFICATE_CLAIM WHERE certificate_id = %s "
                        "AND claim_status <> 'REJECTED'", (c['certificate_id'],))
    status, reason = 'ACCEPTED', None
    if c['status'] in ('EXPIRED', 'REVOKED') or now().date() > c['expiry_date']:
        status, reason = 'REJECTED', f"certificate is {c['status'].lower() if c['status'] != 'ACTIVE' else 'past its expiry date'}"
    elif claimed + body.claimed_quantity > c['certified_quantity'] + 1e-6:
        status, reason = 'FLAGGED', f"total claims would reach {claimed + body.claimed_quantity:g} of {c['certified_quantity']:g} certified"
    elif db.one("SELECT 1 AS x FROM CERTIFICATE_CLAIM WHERE certificate_id = %s AND batch_id <> %s AND claim_status <> 'REJECTED'",
                (c['certificate_id'], b['batch_id'])):
        status, reason = 'ACCEPTED', 'certificate already partly claimed for another batch (within certified quantity)'
    row = dict(certificate_id=c['certificate_id'], batch_id=b['batch_id'], claimed_by_organization_id=c['producer_organization_id'] or c['issuing_organization_id'],
               claimed_quantity=round(body.claimed_quantity, 3), claim_date=now(), claim_status=status,
               remarks=(body.remarks or reason))
    row['claim_id'] = db.insert('CERTIFICATE_CLAIM', row)
    if status == 'ACCEPTED' and abs(claimed + body.claimed_quantity - c['certified_quantity']) < 1e-6:
        db.update('EPR_CERTIFICATE', 'certificate_id', c['certificate_id'], {'status': 'FULLY_CLAIMED'})
    log(db, user['user_id'], 'SUBMIT_CLAIM', 'CERTIFICATE_CLAIM', row['claim_id'], None,
        {'certificate_id': c['certificate_id'], 'batch_id': b['batch_id'], 'claimed_quantity': row['claimed_quantity'], 'status': status},
        user['ip'])
    res = verification.run(db, None, [b['batch_id']], user_id=user['user_id'], ip=user['ip'])
    return {'claim': row, 'reason': reason, 'new_findings': res['new_findings']}


# ---------------------------------------------------------------- verification + ML
@router.post('/verification/run')
def run_verification(body: VerificationIn, user=Depends(require_roles(*STAFF)), db=Depends(get_db)):
    res = verification.run(db, get_store_safe(), body.batch_ids, integrity=body.integrity, user_id=user['user_id'], ip=user['ip'])
    for bid in {f['batch_id'] for f in res['new_findings']}:
        refresh_status(db, bid)
    return res


@router.get('/ml/model')
def model_info(user=Depends(get_current_user)):
    b = ml.load()
    if b is None:
        raise HTTPException(404, 'No model trained yet')
    return ml.summary(b)


@router.post('/ml/train')
def train_model(user=Depends(require_roles(*STAFF)), db=Depends(get_db)):
    try:
        return ml.train(db, user['user_id'], user['ip'])
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@router.post('/ml/score')
def score(body: ScoreIn, user=Depends(require_roles(*STAFF)), db=Depends(get_db)):
    rows = ml.score(db, body.batch_ids, user['user_id'], user['ip'])
    rows.sort(key=lambda r: -r['risk_score'])
    return {'scored': len(rows), 'top': rows[:15]}


# ---------------------------------------------------------------- analytics
@router.get('/dashboard')
def dashboard(user=Depends(get_current_user), db=Depends(get_db)):
    return analytics.dashboard(db)


@router.get('/reports')
def list_reports(user=Depends(get_current_user)):
    return [{'key': k, 'title': t, 'module': m} for k, (t, m, _) in analytics.REPORTS.items()]


@router.get('/reports/{key}')
def report(key: str, format: str = Query('json', pattern='^(json|csv)$'), user=Depends(require_roles(*STAFF)), db=Depends(get_db)):
    if key not in analytics.REPORTS:
        raise HTTPException(404, 'Unknown report')
    r = analytics.run_report(db, key, limit=100_000 if format == 'csv' else 500)
    if format == 'csv':
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(r['columns'])
        for row in r['rows']:
            w.writerow([row[c] for c in r['columns']])
        return Response(buf.getvalue(), media_type='text/csv',
                        headers={'Content-Disposition': f'attachment; filename="{key}_{now():%Y%m%d}.csv"'})
    return r


# ---------------------------------------------------------------- lookups
@router.get('/meta')
def meta(user=Depends(get_current_user), db=Depends(get_db)):
    return {
        'organizations': db.all('SELECT organization_id, org_name, org_type, status, city FROM ORGANIZATION ORDER BY org_name'),
        'facilities': db.all('SELECT f.facility_id, f.facility_name, f.facility_type, f.authorized_material_category, f.organization_id, '
                             'f.capacity_kg_per_month, f.status, f.city, f.authorization_valid_until FROM FACILITY f ORDER BY f.facility_name'),
        'auditors': db.all("SELECT user_id, full_name FROM `USER` WHERE role = 'AUDITOR' AND is_active = 1 ORDER BY full_name"),
        'producers': db.all("SELECT organization_id, org_name FROM ORGANIZATION WHERE org_type = 'PRODUCER' ORDER BY org_name"),
    }


@router.get('/health')
def health():
    from .. import db as dbm
    from ..errors import explain
    out = {'ok': True}
    try:
        d = dbm.connect()
        try:
            out.update(relational=d.kind, batches=d.scalar('SELECT COUNT(*) FROM BATCH'))
        finally:
            d.close()
    except Exception as exc:
        return {'ok': False, 'message': explain(exc)}
    try:
        s = get_store()
        s.ping()
        out.update(documents=s.count())
    except Exception as exc:
        return {'ok': False, 'message': explain(exc), **out}
    from .. import nosql
    mode = 'MySQL' if out['relational'] == 'mysql' else 'offline copy (SQLite)'
    out['message'] = f"Server ready · {mode} · {out['batches']} batches · {out['documents']} documents"
    if dbm.STATE.get('reason'):
        out['message'] += f" · MySQL skipped: {dbm.STATE['reason']}"
    return out


# ---------------------------------------------------------------- administration
@router.get('/admin/users')
def users(user=Depends(require_roles('ADMIN')), db=Depends(get_db)):
    return db.all('SELECT u.user_id, u.full_name, u.email, u.phone, u.role, u.organization_id, o.org_name, o.status AS org_status, '
                  'u.is_active, u.created_at, u.last_login_at FROM `USER` u LEFT JOIN ORGANIZATION o ON o.organization_id = u.organization_id '
                  'ORDER BY u.user_id')


ROLE_ORG = {'COLLECTION_AGENCY': 'COLLECTION_AGENCY', 'TRANSPORTER': 'TRANSPORTER', 'RECYCLER': 'RECYCLER', 'AUDITOR': 'AUDIT_FIRM'}


@router.post('/admin/users', status_code=201)
def create_user(body: UserIn, user=Depends(require_roles('ADMIN')), db=Depends(get_db)):
    if not password_is_strong(body.password):
        raise HTTPException(422, 'Password needs 8+ characters with upper and lower case letters, a digit and a symbol')
    if db.one('SELECT 1 AS x FROM `USER` WHERE LOWER(email) = LOWER(%s)', (body.email,)):
        raise HTTPException(409, 'A user with this email already exists')
    if body.role in ('COLLECTION_AGENCY', 'TRANSPORTER', 'RECYCLER') and not body.organization_id:
        raise HTTPException(422, f'{body.role} users must belong to an organization')
    if body.organization_id:
        org = db.one('SELECT * FROM ORGANIZATION WHERE organization_id = %s', (body.organization_id,))
        if not org:
            raise HTTPException(422, 'Unknown organization')
        if body.role == 'ADMIN' or org['org_type'] != ROLE_ORG.get(body.role):
            raise HTTPException(422, f"Role {body.role} does not match organization type {org['org_type']}")
    row = dict(organization_id=body.organization_id, full_name=body.full_name.strip(), email=body.email.lower(), phone=body.phone,
               role=body.role, password_hash=hash_password(body.password), is_active=True, created_at=now(), last_login_at=None)
    row['user_id'] = db.insert('USER', row)
    log(db, user['user_id'], 'CREATE', 'USER', row['user_id'], None, {'role': body.role, 'organization_id': body.organization_id}, user['ip'])
    row.pop('password_hash')
    return row


@router.patch('/admin/users/{uid}')
def patch_user(uid: int, body: UserPatch, user=Depends(require_roles('ADMIN')), db=Depends(get_db)):
    if uid == user['user_id'] and not body.is_active:
        raise HTTPException(409, 'You cannot deactivate your own account')
    u = db.one('SELECT * FROM `USER` WHERE user_id = %s', (uid,))
    if not u:
        raise HTTPException(404, 'User not found')
    db.update('USER', 'user_id', uid, {'is_active': body.is_active})
    log(db, user['user_id'], 'ACTIVATE_USER' if body.is_active else 'DEACTIVATE_USER', 'USER', uid,
        {'is_active': bool(u['is_active'])}, {'is_active': body.is_active}, user['ip'])
    return {'user_id': uid, 'is_active': body.is_active}


@router.get('/admin/audit')
def audit_log(action: Optional[str] = Query(None, max_length=50), user_id: Optional[int] = None,
              entity_type: Optional[str] = Query(None, max_length=40), page: int = Query(1, ge=1),
              size: int = Query(50, ge=10, le=200), user=Depends(require_roles('ADMIN', 'AUDITOR')), db=Depends(get_db)):
    clauses, params = ['1 = 1'], []
    for col, val in (('a.action', action), ('a.user_id', user_id), ('a.entity_type', entity_type)):
        if val:
            clauses.append(f'{col} = %s')
            params.append(val)
    base = f'FROM AUDIT_LOG a LEFT JOIN `USER` u ON u.user_id = a.user_id WHERE {" AND ".join(clauses)}'
    total = db.scalar(f'SELECT COUNT(*) {base}', params)
    rows = db.all(f'SELECT a.*, u.full_name {base} ORDER BY a.log_id DESC LIMIT %s OFFSET %s', params + [size, (page - 1) * size])
    actions = [r['action'] for r in db.all('SELECT DISTINCT action FROM AUDIT_LOG ORDER BY action')]
    return {'total': total, 'page': page, 'size': size, 'items': rows, 'actions': actions}
