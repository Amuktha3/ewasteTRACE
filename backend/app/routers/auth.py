import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import config
from ..audit import log, now
from ..db import get_db
from ..schemas import LoginIn
from ..security import client_ip, create_token, get_current_user, verify_password

router = APIRouter(prefix='/api/auth', tags=['auth'])


def _recent_failures(db, user_id):
    since = now() - dt.timedelta(minutes=config.LOCKOUT_MINUTES)
    last_ok = db.scalar("SELECT MAX(logged_at) FROM AUDIT_LOG WHERE action = 'LOGIN' AND user_id = %s", (user_id,))
    if last_ok and last_ok > since:
        since = last_ok
    return db.scalar("SELECT COUNT(*) FROM AUDIT_LOG WHERE action = 'LOGIN_FAILED' AND entity_type = 'USER' "
                     "AND entity_id = %s AND logged_at > %s", (str(user_id), since)) or 0


@router.post('/login')
def login(body: LoginIn, request: Request, db=Depends(get_db)):
    ip = client_ip(request)
    user = db.one('SELECT u.*, o.status AS org_status, o.org_name FROM `USER` u '
                  'LEFT JOIN ORGANIZATION o ON o.organization_id = u.organization_id WHERE LOWER(u.email) = LOWER(%s)', (body.email,))
    generic = HTTPException(401, 'Incorrect email or password')  # same message whether or not the email exists
    if not user:
        log(db, None, 'LOGIN_FAILED', 'USER', None, None, {'email': body.email[:120], 'reason': 'unknown_email'}, ip)
        db.commit()
        raise generic
    if _recent_failures(db, user['user_id']) >= config.LOCKOUT_ATTEMPTS:
        log(db, None, 'ACCOUNT_LOCKED', 'USER', user['user_id'], None, {'lock_minutes': config.LOCKOUT_MINUTES}, ip)
        db.commit()
        raise HTTPException(423, f'Too many failed attempts. Try again in {config.LOCKOUT_MINUTES} minutes.')
    if not verify_password(body.password, user['password_hash']):
        log(db, None, 'LOGIN_FAILED', 'USER', user['user_id'], None, {'email': user['email'], 'reason': 'bad_password'}, ip)
        db.commit()
        raise generic
    if not user['is_active']:
        raise HTTPException(403, 'This account has been deactivated')
    if user['organization_id'] and user['org_status'] != 'ACTIVE':
        log(db, user['user_id'], 'LOGIN_BLOCKED', 'USER', user['user_id'], None, {'reason': f"organization {user['org_status']}"}, ip)
        db.commit()
        raise HTTPException(403, f"{user['org_name']} is {user['org_status'].lower()}; access is blocked")
    db.update('USER', 'user_id', user['user_id'], {'last_login_at': now()})
    log(db, user['user_id'], 'LOGIN', 'USER', user['user_id'], None, None, ip)
    return {'access_token': create_token(user), 'token_type': 'bearer',
            'user': {k: user[k] for k in ('user_id', 'full_name', 'email', 'role', 'organization_id', 'org_name')}}


@router.get('/me')
def me(user=Depends(get_current_user)):
    return {k: v for k, v in user.items() if k != 'ip'}
